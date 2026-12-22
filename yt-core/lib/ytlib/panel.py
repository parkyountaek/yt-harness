"""The control panel: one text view of what needs the human, what runs, and harness health.

Built only from the coordinator's own data (session list, status files, events,
metrics), so it reads the same for Claude and Codex and needs no runtime UI.
"""
import datetime as _dt
import os
import subprocess
import sys

from . import core
from . import lab
from . import metrics
from . import runners

RETIRE_DAYS = 60


def _events():
    return lab._lines(core.EVENTS)


QUESTION_CHARS = 100


def tasks():
    """One record per task in the session list: what it needs from the human, if anything.

    need is one of question, deadline, collect, ended (ran out without reporting), or
    None while it runs. `command` is the yt command that deals with it. The question is
    the only free text, cut to QUESTION_CHARS; it was written for the human to read.
    """
    out = []
    collected = {d.get("taskId") for d in _events() if d.get("event") == "collect"}
    for task_id, e in sorted(core.load_sessions()["sessions"].items()):
        status = core.read_status(core.task_dir(task_id)) or {}
        state = status.get("state")
        deadline = core.safe_deadline(e.get("deadline"))
        try:
            alive = bool(e.get("runnerHandle")) and runners.load(e["runner"]).alive(e["runnerHandle"])
        except Exception:  # noqa: BLE001  a broken runner must not break the panel
            alive = False
        rec = {"taskId": task_id, "harness": e.get("harness"), "runtime": e.get("runtime"),
               "runner": e.get("runner"), "state": state, "deadline": e.get("deadline"),
               "since": status.get("updatedAt"), "need": None, "command": None}
        if state == "waiting-human":
            rec.update(need="question", question=str(status.get("question", ""))[:QUESTION_CHARS],
                       command=f'yt answer {task_id} "..."')
        elif state == "stale" or (state == "running" and deadline and core.now() > deadline):
            rec.update(need="deadline", command=f"yt attach {task_id}, yt resume or yt stop")
        elif state in core.FINAL and task_id not in collected:
            rec.update(need="collect", command=f"yt collect {task_id}")
        elif state == "running" and not alive:
            rec.update(need="ended", command=f"yt attach {task_id}, then yt resume")
        elif state != "running":
            continue    # finished and collected: nothing to show
        out.append(rec)
    return out


def need_line(t):
    what = {"question": f"question: {t.get('question', '')}", "deadline": "past its deadline",
            "collect": f"{t['state']}, not collected", "ended": "run ended without reporting"}[t["need"]]
    return f"{t['taskId']}: {what}  ->  {t['command']}"


def needs_and_running():
    all_tasks = tasks()
    needs = [need_line(t) for t in all_tasks if t["need"]]
    running = [f"{t['taskId']}: {t['harness']} on {t['runtime']} ({t['runner']}), deadline {t['deadline']}"
               for t in all_tasks if not t["need"]]
    return needs, running


def snapshot():
    """What the Claude interface mods show: tasks and counts only, no doctor run.

    The mods display this and raise alerts; every action stays a yt command.
    """
    all_tasks = tasks()
    counts = {"running": sum(not t["need"] for t in all_tasks)}
    for need in ("question", "deadline", "collect", "ended"):
        counts[need] = sum(t["need"] == need for t in all_tasks)
    return {"schema": 1, "at": core.iso(core.now()), "counts": counts, "tasks": all_tasks}


def harness_rows(days=30):
    now = core.now()
    since = now - _dt.timedelta(days=days)
    last_used, created = {}, {}
    for d in _events():
        t = core.safe_deadline(d.get("at"))
        if d.get("event") == "spawn" and d.get("ok") and t:
            last_used[d.get("harness")] = max(t, last_used.get(d.get("harness"), t))
        if d.get("event") == "harness-new" and t:
            created[d.get("harness")] = t
    recent = {}
    for d in lab._lines(metrics.METRICS):
        t = core.safe_deadline(d.get("at"))
        if t and t >= since:
            recent.setdefault(d["harness"], []).append(d["success"])
    off = core.disabled_harnesses()
    rows, retire = [], []
    for name in core.harness_names():
        h = core.load_harness(name)
        used = last_used.get(name)
        results = recent.get(name, [])
        rows.append((name, str(h.get("version")), "off" if name in off else "on",
                     "yes" if h.get("experimental") else "no", used.date().isoformat() if used else "never",
                     str(len(results)), f"{100 * sum(results) / len(results):.0f}%" if results else "-"))
        reference = used or created.get(name)
        if reference and (now - reference).days >= RETIRE_DAYS and name not in off:
            retire.append(f"{name}: not used for {(now - reference).days} days  ->  yt harness off {name}, "
                          "or delete its folder")
    return rows, retire


def doctor_problems():
    r = subprocess.run([sys.executable, os.path.join(core.CORE, "bin", "yt-doctor"), "--quiet"],
                       capture_output=True, text=True)
    lines = [line for line in r.stdout.splitlines() if line.startswith(("[problem]", "[note]"))]
    if r.returncode and not any(line.startswith("[problem]") for line in lines):
        lines.append("[problem] yt-doctor failed. Run yt-doctor for details.")
    return lines


def render(with_doctor=True):
    needs, running = needs_and_running()
    rows, retire = harness_rows()
    out = ["== Needs you"] + (needs or ["nothing"])
    out += ["", "== Running"] + (running or ["nothing"])
    head = ("HARNESS", "VERSION", "STATE", "EXPERIMENTAL", "LAST USED", "TASKS 30D", "SUCCESS 30D")
    widths = [max(len(r[i]) for r in rows + [head]) for i in range(len(head))]
    out += ["", "== Harnesses"] + ["  ".join(v.ljust(w) for v, w in zip(r, widths)).rstrip() for r in [head] + rows]
    if retire:
        out += ["", "== Retire?"] + retire
    found = lab.candidates()
    if found:
        out += ["", "== Harness candidates"] + [f"{k}: no route, came up {n} times  ->  yt harness new" for k, n in found]
    if with_doctor:
        out += ["", "== Health"] + (doctor_problems() or ["yt-doctor: ok"])
    return "\n".join(out)


def project_view(path, with_doctor=True):
    from . import history, projects
    problems = projects.problems(path)
    try:
        records = history.rows(path, days=30)
    except (OSError, ValueError) as exc:
        records = None
        problems.append(f"History unavailable: {exc}")
    out = ["== Project"]
    try:
        out.append(projects.describe(path))
    except (OSError, ValueError) as exc:
        out.append(str(exc))
    out += ["", "== Configuration"] + (problems or ["ok"])
    out += ["", "== Last 30 days"]
    for name in sorted({r["harness"] for r in records or []}):
        runs = [r for r in records if r["harness"] == name]
        measured = [r["tokens"] for r in runs if r["tokens"] is not None]
        failed = sum(r["state"] == "failed" or r.get("verdict") == "fail" for r in runs)
        average = f"{sum(measured)/len(measured):,.0f}" if measured else "-"
        out.append(f"{name}: {len(runs)} runs, {failed} failed, {len(measured)} measured, avg tokens {average}")
    out.append(history.render(records[:5]) if records is not None else "Repair local history to see runs.")
    if with_doctor:
        out += ["", "== Machine health"] + (doctor_problems() or ["yt-doctor: ok"])
    return "\n".join(out)
