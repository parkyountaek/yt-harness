"""Frameworks for the roadmap: new harnesses, evaluations, improvement reports, case cards.

Every record here is metadata: ids, versions, enumerations, and counts. Free text
from a task (inputs, results, reasons, human notes) is never stored, so the data
may leave the machine after a human check (see docs/roadmap.md).
"""
import collections
import json
import os
import re
import shutil
import subprocess
import sys

from . import core
from . import efficiency
from . import gitwork
from . import metrics

EVALS = os.path.join(core.DATA, "evals.jsonl")
VERDICTS = ("pass", "fail")
JUDGES = ("human", "model", "deterministic")
NAME = re.compile(r"^[a-z][a-z0-9-]{1,40}$")


def _lines(path):
    return list(metrics._lines(path)) if os.path.exists(path) else []


# ---------- new harness ----------

SKILL_TEMPLATE = """---
name: {name}-procedure
description: How to carry out a {name} work order. Use when a work order (TASK.md) names the {name} harness. Do not use outside a yt-harness sub-session.
---

# {name}

1. Read the work order (`TASK.md`) and every file it names under `in/`.
2. <the steps this harness adds>
3. Write `out/result.md`, answer first. Overwrite, never append.
4. Run `yt-status done`, or `yt-status failed --reason "<one sentence>"`.
"""


def harness_new(name, purpose):
    """Scaffold <name>/ from templates/harness.yaml, generate manifests, allowlist it."""
    if not NAME.match(name):
        raise ValueError("harness names are lowercase letters, digits, and dashes")
    target = os.path.join(core.REPO, name)
    if os.path.exists(target):
        raise ValueError(f"{name}/ already exists")
    with open(os.path.join(core.REPO, "templates", "harness.yaml"), encoding="utf-8") as f:
        text = f.read()
    text = text.replace("<harness-id>", name).replace("<one line for the marketplace listing>", purpose)
    text = text.replace("<one line>", purpose)
    os.makedirs(os.path.join(target, "skills", f"{name}-procedure"))
    with open(os.path.join(target, "harness.yaml"), "w", encoding="utf-8") as f:
        f.write(text)
    with open(os.path.join(target, "skills", f"{name}-procedure", "SKILL.md"), "w", encoding="utf-8") as f:
        f.write(SKILL_TEMPLATE.format(name=name))
    build = subprocess.run([sys.executable, os.path.join(core.CORE, "bin", "yt-build")], capture_output=True, text=True)
    if build.returncode != 0:
        shutil.rmtree(target)
        raise ValueError("yt-build failed: " + build.stderr.strip())
    allow = os.path.join(core.REPO, "allowlist.txt")
    with open(allow, encoding="utf-8") as f:
        lines = f.read().splitlines()
    if f"{name}/" not in lines:
        with open(allow, "a", encoding="utf-8") as f:
            f.write(f"{name}/\n")
    core.log_event("harness-new", harness=name)
    return target


def route_miss(kind):
    core.log_event("route-miss", taskKind=kind)


def candidates(threshold=2):
    """Task kinds with no route that came up `threshold` times or more."""
    routes = {r.get("taskKind") for r in (core.read_json(os.path.join(core.LOCAL, "routes.json"), {}) or {})
              .get("routes", [])}
    misses = collections.Counter(d.get("taskKind") for d in _lines(core.EVENTS) if d.get("event") == "route-miss")
    return [(k, n) for k, n in misses.most_common() if n >= threshold and k not in routes]


# ---------- evaluations ----------

def eval_record(task_id, entry, status, verdict, judge="human", human_fixed=False):
    if verdict not in VERDICTS or judge not in JUDGES:
        raise ValueError(f"verdict is one of {VERDICTS}, judge one of {JUDGES}")
    line = {"at": core.iso(core.now()), "taskId": task_id, "harness": entry["harness"],
            "harnessVersion": status.get("harnessVersion"), "runtime": entry["runtime"],
            "verdict": verdict, "judge": judge, "humanFixed": bool(human_fixed)}
    if entry.get("runId"):
        line["runId"] = entry["runId"]
    os.makedirs(core.DATA, exist_ok=True)
    with open(EVALS, "a", encoding="utf-8") as f:
        f.write(json.dumps(line) + "\n")
    return line


def latest_evals():
    """The last verdict per task (a later judgement replaces an earlier one)."""
    return {d["taskId"]: d for d in _lines(EVALS)}


# ---------- improvement report ----------

def version_key(v):
    return tuple((1, int(x)) if x.isdecimal() else (0, x) for x in re.split(r"[.-]", str(v)))


def improvement_cases():
    """Join measurements and the last evaluation once per task, including eval-only runs."""
    tasks = {d["taskId"]: d for d in _lines(metrics.METRICS)}
    for task_id, evaluation in latest_evals().items():
        task = tasks.setdefault(task_id, dict(evaluation))
        task["success"] = evaluation["verdict"] == "pass"
        task["humanFixed"] = evaluation.get("humanFixed", False)
    cases = collections.defaultdict(dict)
    for task_id, task in tasks.items():
        key = (task["harness"], str(task.get("harnessVersion")))
        cases[key][task_id] = (not task["success"], bool(task.get("humanFixed")))
    return cases


def improvement_candidates(versions):
    """Rank current versions by distinct affected tasks, breaking ties by failures."""
    cases = improvement_cases()
    rows = []
    for name, version in versions.items():
        if name == IMPROVER:
            continue
        runs = cases.get((name, version), {})
        affected = sum(any(flags) for flags in runs.values())
        failures = sum(failed for failed, _ in runs.values())
        fixes = sum(fixed for _, fixed in runs.values())
        rows.append((name, version, len(runs), affected, failures, fixes))
    return sorted(rows, key=lambda row: (-row[3], -row[4], row[0]))


def improve_report(harness):
    """Per version: tasks, success (eval verdict wins over the final state), avg tokens and turns."""
    evals = latest_evals()
    by_version = collections.defaultdict(list)
    for d in _lines(metrics.METRICS):
        if d.get("harness") == harness:
            ok = evals[d["taskId"]]["verdict"] == "pass" if d["taskId"] in evals else d.get("success")
            by_version[str(d.get("harnessVersion"))].append((ok, sum(d["tokens"].values()), d["turns"]))
    rows = []
    for v in sorted(by_version, key=version_key):
        xs = by_version[v]
        n = len(xs)
        rows.append({"version": v, "tasks": n, "success": sum(x[0] for x in xs) / n,
                     "tokens": sum(x[1] for x in xs) / n, "turns": sum(x[2] for x in xs) / n})
    verdict = None
    if len(rows) >= 2:
        old, new = rows[-2], rows[-1]
        if new["tasks"] < 3 or old["tasks"] < 3:
            verdict = "unclear: fewer than 3 tasks on a version"
        elif new["success"] < old["success"]:
            verdict = f"worse: success dropped ({old['success']:.0%} -> {new['success']:.0%})"
        elif new["tokens"] < old["tokens"] or new["turns"] < old["turns"]:
            verdict = "better: success held and tokens or turns dropped"
        else:
            verdict = "no gain: success held but tokens and turns did not drop"
    return rows, verdict


# ---------- case cards ----------

def case_card(task_id, entry, status):
    """Shape of a task without its content: what may leave the machine after a human check."""
    task = core.task_dir(task_id)
    kinds = collections.Counter()
    for root, _, files in os.walk(os.path.join(task, "in")):
        for name in files:
            if name != "BRIEF.md":
                kinds[os.path.splitext(name)[1].lower() or "(none)"] += 1
    events = [d for d in _lines(core.EVENTS) if d.get("taskId") == task_id]
    m = metrics.measure(task_id, entry, status) or {}
    evals = latest_evals().get(task_id, {})
    return {"schema": 1, "harness": entry["harness"], "harnessVersion": status.get("harnessVersion"),
            "runtime": entry["runtime"], "runner": entry.get("runner"), "finalState": status.get("state"),
            "inputKinds": dict(kinds), "humanAnswers": sum(d.get("event") == "answer" for d in events),
            "resumes": sum(d.get("event") == "resume" for d in events),
            "steps": m.get("toolCalls"), "turns": m.get("turns"), "tokens": m.get("tokens"),
            "verdict": evals.get("verdict"), "judge": evals.get("judge"), "humanFixed": evals.get("humanFixed")}


# ---------- deterministic evals ----------

EVAL_TIMEOUT = 60
EVAL_ENV = ("PATH", "HOME", "LANG", "TZ")


def _eval_argv(path):
    if path.endswith(".py"):
        return [sys.executable, path]
    if path.endswith(".sh"):
        return ["sh", path]
    return [path]


def run_evals(harness, harness_path, task_dir):
    """Run the harness's `evals:` scripts on a finished task: [(script, pass|fail|error)].

    Each entry is a path inside the harness folder. The script gets the task folder as
    its one argument, runs in out/ with a minimal environment and a time limit, and
    prints pass or fail on its last line. Anything else, a non-zero exit, or a path
    outside the harness is an error. Scripts are reviewed repo code; the task's files
    are data to them. Only the verdict is kept, never the script's output.
    """
    out = []
    root = os.path.realpath(harness_path)
    env = {k: os.environ[k] for k in EVAL_ENV if k in os.environ}
    env["YT_TASK_DIR"] = task_dir
    for rel in harness.get("evals") or []:
        path = os.path.realpath(os.path.join(root, str(rel)))
        if not path.startswith(root + os.sep) or not os.path.isfile(path):
            out.append((str(rel), "error"))
            continue
        try:
            r = subprocess.run(_eval_argv(path) + [task_dir], cwd=os.path.join(task_dir, "out"), env=env,
                               stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=EVAL_TIMEOUT)
        except (OSError, subprocess.TimeoutExpired):
            out.append((str(rel), "error"))
            continue
        lines = [line.strip() for line in r.stdout.splitlines() if line.strip()]
        last = lines[-1] if lines else ""
        out.append((str(rel), last if r.returncode == 0 and last in VERDICTS else "error"))
    return out


def eval_verdict(results):
    """One verdict for the task: fail if any script failed, pass if all passed, None otherwise."""
    states = [s for _, s in results]
    if "fail" in states:
        return "fail"
    if states and all(s == "pass" for s in states):
        return "pass"
    return None


# ---------- improvement proposals ----------

IMPROVER = "yt-improve"
CARDS_IN_BRIEF = 5
CHANGES_IN_BRIEF = 8
VERSION_LINE = re.compile(r"^version:\s*(\S+)", re.M)


def skill_history(harness):
    """Recent commits to the harness's skills, newest first: [(version, subject)].

    Commit subjects are repo content, not task content, so they may go in the brief.
    The version is the one in harness.yaml at that commit. yt-improve raises it in the
    same commit, so its rows line up with the per-version results; a commit that did
    not raise it shipped in the next version.
    """
    rows = []
    try:
        log = gitwork._git("log", f"-{CHANGES_IN_BRIEF}", "--format=%H%x09%s", "--", f"{harness}/skills/",
                           cwd=core.REPO)
        for line in log.splitlines():
            sha, _, subject = line.partition("\t")
            yaml = gitwork._git("show", f"{sha}:{harness}/harness.yaml", cwd=core.REPO, check=False)
            m = VERSION_LINE.search(yaml)
            rows.append((m.group(1) if m else "?", subject))
    except (OSError, RuntimeError, subprocess.SubprocessError):
        return []
    return rows


def improve_scope(harness):
    """What a proposal for this harness may change: its skills, and its version line."""
    return [f"{harness}/skills/", f"{harness}/harness.yaml:version"]


def improve_brief(harness):
    """The work order for a proposal: numbers, enumerations, and case cards only."""
    rows, verdict = improve_report(harness)
    evals = [d for d in latest_evals().values() if d.get("harness") == harness]
    current = core.load_harness(harness)["version"] if harness in core.harness_names() else None
    runs = improvement_cases().get((harness, current), {})
    failed = [task_id for task_id, flags in runs.items() if any(flags)]
    sessions = core.load_sessions()["sessions"]
    cards = []
    for task_id in failed[-CARDS_IN_BRIEF:]:
        entry = sessions.get(task_id)
        status = core.read_status(core.task_dir(task_id)) or {}
        if entry:
            cards.append(case_card(task_id, entry, status))
    lines = [f"Propose an improvement to the `{harness}` harness, or conclude that none is justified.", "",
             f"Current version {current or 'unknown'}: {len(failed)} of {len(runs)} recorded tasks failed or needed "
             "human fixes. Case cards cover this version only.", "",
             "## Results per version (success counts a human or deterministic eval verdict over the final state)", "",
             "| version | tasks | success | avg tokens | avg turns |", "|---|---|---|---|---|"]
    lines += [f"| {r['version']} | {r['tasks']} | {r['success']:.0%} | {r['tokens']:,.0f} | {r['turns']:.1f} |" for r in rows]
    if not rows:
        lines.append("| (no measured tasks yet) | | | | |")
    lines += ["", f"Comparison of the last two versions: {verdict or 'not enough versions to compare'}", "",
              "## Eval verdicts across all versions", ""]
    counts = collections.Counter((d.get("verdict"), d.get("judge"), bool(d.get("humanFixed"))) for d in evals)
    lines += [f"- {v} by {j}{' (human had to fix it)' if fixed else ''}: {n}" for (v, j, fixed), n in sorted(counts.items())]
    if not evals:
        lines.append("- none recorded")
    usage = efficiency.report(target=(harness, current)) if current else ""
    if usage:
        lines += ["", "## Current usage by runtime and mode", "", usage]
    lines += ["", "## Recent skill changes (newest first; the version is harness.yaml at that commit, exact only when the commit raised it)", ""]
    history = skill_history(harness)
    lines += [f"- {v}: {subject}" for v, subject in history] if history else ["- none recorded"]
    lines += ["", "## Case cards of failed or fixed tasks (shape only, no content)", ""]
    lines += ["```json", json.dumps(cards, indent=2, ensure_ascii=False), "```"] if cards else ["- none"]
    lines += ["", "## Scope", "",
              f"You may change only `{harness}/skills/` and the `version:` line of `{harness}/harness.yaml`.",
              "yt rejects a branch that changes anything else: sandbox, guards, tests, eval criteria, and other",
              "harnesses are out of reach on purpose."]
    return "\n".join(lines) + "\n"
