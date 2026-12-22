#!/usr/bin/env python3
"""Runtime equivalence contract tests.

Default mode (no model, a few seconds): runs the same scenarios for Claude and Codex
with a fake runner, checks each expected outcome, then checks that the two runtimes'
observations are identical after replacing the runtime name. Covers the work order,
the sandbox wrapper, state transitions, coordinator judgments, stop and resume,
refusals, the concurrency limit, generated manifests, and global setup drift.

--live: also runs one real read-only task on each allowed runtime (tmux, real sandbox,
~/yt-work) and compares result.md and the final state. Uses model calls.

Usage: tests/contract/run.py [--live]      exit 0 when every case passes
"""
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import types
import uuid
from unittest.mock import patch

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
BIN = os.path.join(REPO, "yt-core", "bin")
RUNTIMES = ("claude", "codex")
FIXED_DEADLINE = "2099-01-01T00:00:00+00:00"

ROOT = os.path.realpath(tempfile.mkdtemp(prefix="ytcontract"))
REAL_ENV = dict(os.environ)
os.environ.update(YT_LOCAL=os.path.join(ROOT, "local"), YT_WORK=os.path.join(ROOT, "work"), YT_REPO=REPO)
os.environ.pop("CODEX_HOME", None)
# Pretend to run inside a coordinator session: none of this may reach a sub-session.
os.environ.update(CLAUDECODE="1", CLAUDE_CODE_CHILD_SESSION="1", CLAUDE_CODE_MESSAGING_TOKEN="t",
                  ORCA_AGENT_HOOK_TOKEN="t", AI_AGENT="x", TMUX="/tmp/x,1,0", SSH_AUTH_SOCK="/tmp/s")
sys.path.insert(0, os.path.join(REPO, "yt-core", "lib"))
from ytlib import core, launch, parity, runners  # noqa: E402
from ytlib import platform as ytplatform  # noqa: E402

PLATFORM = ytplatform.load().NAME
WRAPPER = {"macos": "sandbox-exec", "linux": "bwrap"}.get(PLATFORM)

results = {"pass": 0, "fail": 0}


def check(name, ok, detail=""):
    results["pass" if ok else "fail"] += 1
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  ({detail})"))


# ---------- fakes ----------

fake = types.ModuleType("ytlib.runners.fake")
fake.sessions = {}


def _spawn(name, cwd, argv, env):
    handle = f"fake-{name}-{len(fake.sessions)}"
    fake.sessions[handle] = {"name": name, "cwd": cwd, "argv": argv, "env": env, "alive": True}
    return handle


fake.spawn = _spawn
fake.alive = lambda h: fake.sessions.get(h, {}).get("alive", False)
fake.stop = lambda h: fake.sessions.get(h, {}).update(alive=False) or 0
fake.sent = []
fake.attach = lambda h: 0
fake.send = lambda h, text: fake.sent.append((h, text)) or 0
sys.modules[fake.__name__] = fake
runners.fake = fake
launch.STARTUP_GRACE = 0
launch.find_codex_session = lambda *a, **k: "codex-session-1"
launch.codex_plugin_problem = lambda *a, **k: None
parity.problems = lambda *a, **k: []   # global drift is tested separately below


def load_script(name):
    loader = importlib.machinery.SourceFileLoader(name.replace("-", "_"), os.path.join(BIN, name))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(mod)
    return mod


spawn_mod, yt_mod = load_script("yt-spawn"), load_script("yt")
spawn_mod.shutil = types.SimpleNamespace(which=lambda n: f"/usr/bin/{n}")


def quiet(fn, *args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = fn(*args)
    return rc, out.getvalue() + err.getvalue()


def spawn(task_id, runtime, deadline=FIXED_DEADLINE):
    return quiet(spawn_mod.main, [task_id, "yt-ops", "--runtime", runtime, "--runner", "fake",
                                  "--deadline", deadline, "--brief", os.path.join(ROOT, "brief.md")])[0]


def yt(*args):
    return quiet(yt_mod.main, list(args))[0]


def yt_status(task_id, *args):
    env = dict(os.environ, YT_TASK_DIR=core.task_dir(task_id))
    return subprocess.run([sys.executable, os.path.join(BIN, "yt-status"), *args], env=env,
                          capture_output=True, text=True).returncode


def state(task_id):
    return (core.read_status(core.task_dir(task_id)) or {}).get("state")


def entry(task_id):
    return core.load_sessions()["sessions"].get(task_id, {})


def isolated(argv, rt):
    """Only the harness plugin and its hooks: Claude skips user settings (hooks, plugins,
    mods); Codex keeps hooks on, turns user hooks and every other plugin off."""
    if rt == "claude":
        i = argv.index("--settings") if "--settings" in argv else -1
        return ("--setting-sources" in argv and argv[argv.index("--setting-sources") + 1] == "project,local"
                and i >= 0 and not {"hooks", "enabledPlugins", "disableAllHooks"} & set(json.loads(argv[i + 1]))
                and argv[argv.index("--plugin-dir") + 1] == core.harness_dir("yt-ops"))
    plugins = [a for a in argv if a.startswith("plugins={")]
    return ("--dangerously-bypass-hook-trust" in argv and "features.hooks=false" not in argv and len(plugins) == 1
            and plugins[0].count("enabled=true") == 1 and '"yt-ops@yt-harness"={enabled=true}' in plugins[0])


def last_session(task_id):
    return [s for s in fake.sessions.values() if s["name"] == task_id][-1]


def stop_all():
    for s in fake.sessions.values():
        s["alive"] = False


def write_result(task_id):
    with open(core.result_path(core.task_dir(task_id)), "w", encoding="utf-8") as f:
        f.write("answer\n")


# ---------- scenarios (same for every runtime) ----------

def scenario(rt):
    obs = {}
    stop_all()
    a, b, c, d, e, f = (f"{x}-{rt}" for x in ("life", "fail", "stale", "tamper", "invalid", "dirty"))
    # spawn and the work order
    obs["spawn"] = spawn(a, rt)
    task = core.task_dir(a)
    with open(os.path.join(task, "TASK.md"), encoding="utf-8") as fh:
        obs["TASK.md"] = fh.read()
    s = last_session(a)
    obs["wrapper"] = s["argv"][0]
    obs["MCP and connectors off"] = (("--strict-mcp-config" in s["argv"]) if rt == "claude"
                                     else ("features.apps=false" in s["argv"])) \
        and s["env"].get("ENABLE_CLAUDEAI_MCP_SERVERS") == "false"
    # Web search and fetch must stay available in sub-sessions (subagents use them).
    obs["web tools on"] = not any("WebSearch" in a or "WebFetch" in a or "web_search" in a for a in s["argv"])
    obs["only harness plugin and hooks"] = isolated(s["argv"], rt)
    obs["prompt"] = s["argv"][-1]
    obs["env"] = sorted(s["env"])
    obs["env leaks nothing"] = sorted(k for k in s["env"] if k.startswith(("CLAUDE", "CODEX_SESSION", "ORCA_", "TMUX"))
                                      or k in ("AI_AGENT", "SSH_AUTH_SOCK")) == ["CLAUDE_CODE_TMPDIR"]
    obs["env.YT_TASK_DIR"] = s["env"]["YT_TASK_DIR"]
    obs["env.TMPDIR"] = s["env"]["TMPDIR"]
    obs["cwd"] = s["cwd"]
    if PLATFORM == "linux":
        with open(os.path.join(task, f"sandbox-{rt}.bwrap.generated"), encoding="utf-8") as fh:
            profile = fh.read()
        obs["profile writes out/"] = f"--bind\n{task}/out\n{task}/out\n" in profile
        obs["profile reads task"] = f"--ro-bind-try\n{task}\n{task}\n" in profile
        obs["profile denies escapes"] = "--new-session" in profile and "--tmpfs\n/tmp\n" in profile
    else:
        with open(os.path.join(task, f"sandbox-{rt}.sb.generated"), encoding="utf-8") as fh:
            profile = fh.read()
        obs["profile writes out/"] = f'(subpath "{task}/out")' in profile
        obs["profile reads task"] = f'(subpath "{task}")' in profile
        obs["profile denies escapes"] = "(deny process-exec" in profile and "(deny appleevent-send)" in profile
    obs["initial state"] = state(a)
    obs["has session id"] = bool(entry(a).get("runtimeSessionId"))
    obs["duplicate spawn"] = spawn(a, rt)
    # session-side transitions
    obs["waiting without question"] = yt_status(a, "waiting-human")
    obs["collect not finished"] = yt("collect", a)
    obs["waiting"] = (yt_status(a, "waiting-human", "--question", "Which file?"), state(a))
    before = len(fake.sent)
    obs["answer"] = (yt("answer", a, "the second one"), fake.sent[before:] == [(entry(a)["runnerHandle"],
                                                                              "the second one")])
    obs["question kept"] = (core.read_status(task) or {}).get("question")
    obs["back to running"] = (yt_status(a, "running"), state(a), "question" in core.read_status(task))
    obs["done without result"] = (yt_status(a, "done"), state(a))
    open(core.result_path(task), "w").close()   # e.g. `cat > result.md <<EOF` whose here-doc failed
    obs["done with an empty result"] = (yt_status(a, "done"), state(a))
    write_result(a)
    obs["done"] = (yt_status(a, "done"), state(a))
    obs["change after done"] = (yt_status(a, "running"), state(a))
    obs["collect done"] = yt("collect", a)
    obs["answer when not waiting"] = yt("answer", a, "x")
    obs["bad state"] = yt_status(a, "finished")
    # failed path
    spawn(b, rt)
    obs["failed without reason"] = yt_status(b, "failed")
    obs["failed"] = (yt_status(b, "failed", "--reason", "input missing"), state(b))
    obs["change after failed"] = (yt_status(b, "done"), state(b))
    obs["collect failed"] = yt("collect", b)
    # deadline -> stale -> stop -> resume
    spawn(c, rt)
    yt_status(c, "waiting-human", "--question", "Proceed?")
    with core.locked(core.REGISTRY_LOCK):
        reg = core.load_sessions()
        reg["sessions"][c]["deadline"] = "2000-01-01T00:00:00+00:00"
        core.save_sessions(reg)
    yt("status")
    st = core.read_status(core.task_dir(c))
    obs["stale"] = (st.get("state"), st.get("staleFrom"))
    obs["resume while alive"] = yt("resume", c)
    obs["stop"] = (yt("stop", c), fake.alive(entry(c)["runnerHandle"]))
    obs["resume"] = yt("resume", c, "--deadline", "1h")
    st = core.read_status(core.task_dir(c))
    obs["state after resume"] = (st.get("state"), "staleSince" in st, "staleFrom" in st)
    obs["deadline extended"] = core.parse_time(entry(c)["deadline"]) > core.now()
    r = last_session(c)
    sid = entry(c)["runtimeSessionId"]
    obs["resume prompt"] = r["argv"][-1]
    obs["resume keeps isolation"] = isolated(r["argv"], rt)
    obs["resume uses same session"] = sid in r["argv"] and (
        "--resume" in r["argv"] if rt == "claude" else "resume" in r["argv"])
    obs["forget while alive"] = yt("forget", c)
    # coordinator judgments on what the session wrote
    yt("stop", a), yt("stop", b), yt("stop", c)
    spawn(d, rt)
    st = core.read_status(core.task_dir(d))
    st["state"] = "done"
    core.write_status(core.task_dir(d), st)
    yt("status")
    obs["done without result.md"] = state(d)
    spawn(e, rt)
    with open(core.status_path(core.task_dir(e)), "w", encoding="utf-8") as fh:
        fh.write("{not json")
    yt("status")
    obs["unreadable status"] = state(e)
    obs["route"] = (yt("route", "read-check"), yt("route", "no-such-kind"))
    stop_all()
    yt("harness", "off", "yt-ops")
    obs["spawn refused when harness off"] = (spawn(f"off-{rt}", rt), bool(entry(f"off-{rt}")))
    yt("harness", "on", "yt-ops")
    # refusals and limits
    os.makedirs(os.path.join(core.task_dir(f), "out"), exist_ok=True)
    with open(os.path.join(core.task_dir(f), "out", "old.md"), "w", encoding="utf-8") as fh:
        fh.write("old\n")
    obs["dirty out/"] = (spawn(f, rt), bool(entry(f)))
    stop_all()
    obs["concurrency"] = [spawn(f"slot{i}-{rt}", rt) for i in range(4)]
    stop_all()
    obs["forget stopped"] = (yt("forget", a), bool(entry(a)))
    # headless runner: print/exec mode for start and resume, same session id
    out = os.path.join(core.task_dir(a), "out")
    start = launch.runtime_argv(rt, "yt-ops", out, "sid-1", "go", resume=False, interactive=False)
    again = launch.runtime_argv(rt, "yt-ops", out, "sid-1", "go on", resume=True, interactive=False)
    mode = (lambda argv: "-p" in argv) if rt == "claude" else (lambda argv: argv[:2] == ["codex", "exec"])
    obs["headless argv"] = (mode(start), mode(again), "sid-1" in again, start[-1], again[-1])
    # model and effort: the harness default, a flag overrides it, resume keeps it
    launch.save_model("yt-ops", rt, "m-1", "low")
    model, effort = launch.pick_model("yt-ops", rt)
    elsewhere = tempfile.mkdtemp(dir=ROOT)
    obs["choice is per workspace"] = launch.saved_models(launch.workspace(elsewhere)) == {}
    launch.save_model("yt-ops", rt, "m-2")
    changed = launch.pick_model("yt-ops", rt)[0]
    launch.save_model("yt-ops", rt, None)
    obs["choice can change and reset"] = (changed, launch.pick_model("yt-ops", rt)[0])
    launch.save_model("yt-ops", rt, "m-1", "low")
    picked = launch.runtime_argv(rt, "yt-ops", out, "sid-1", "go", interactive=False, model=model, effort=effort)
    shown = (["--model", model, "--effort", effort] if rt == "claude"
             else ["-c", f'model="{model}"', "-c", f'model_reasoning_effort="{effort}"'])
    obs["harness model and effort"] = (bool(model), effort, all(x in picked for x in shown))
    obs["flag overrides effort"] = launch.pick_model("yt-ops", rt, effort="high")[1]
    try:
        launch.pick_model("yt-ops", rt, effort="huge")
        obs["bad effort refused"] = False
    except ValueError:
        obs["bad effort refused"] = True
    return obs


EXPECTED = {
    "spawn": 0, "env leaks nothing": True, "only harness plugin and hooks": True, "wrapper": WRAPPER, "web tools on": True, "MCP and connectors off": True, "initial state": "running", "has session id": True,
    "duplicate spawn": 1, "waiting without question": 1, "waiting": (0, "waiting-human"),
    "question kept": "Which file?", "back to running": (0, "running", False),
    "done without result": (1, "running"), "done with an empty result": (1, "running"), "done": (0, "done"), "change after done": (1, "done"),
    "bad state": 1, "failed without reason": 1, "failed": (0, "failed"), "change after failed": (1, "failed"),
    "stale": ("stale", "waiting-human"), "resume while alive": 1, "stop": (0, False), "resume": 0,
    "state after resume": ("waiting-human", False, False), "deadline extended": True,
    "resume uses same session": True, "resume keeps isolation": True, "forget while alive": 1, "done without result.md": "failed",
    "unreadable status": "failed", "dirty out/": (1, False), "concurrency": [0, 0, 0, 2],
    "forget stopped": (0, False), "collect done": 0, "collect not finished": 3, "collect failed": 4,
    "answer when not waiting": 1, "answer": (0, True), "route": (0, 1), "spawn refused when harness off": (1, False),
    "headless argv": (True, True, True, "go", "go on"),
    "harness model and effort": (True, "low", True), "choice is per workspace": True,
    "choice can change and reset": ("m-2", None), "flag overrides effort": "high", "bad effort refused": True, "profile writes out/": True, "profile reads task": True,
    "profile denies escapes": True,
}


def normalize(value, rt):
    text = json.dumps(value, sort_keys=True)
    return json.loads(text.replace(rt, "<runtime>"))


def test_scenarios():
    os.makedirs(core.LOCAL, exist_ok=True)
    with open(os.path.join(core.LOCAL, "routes.json"), "w", encoding="utf-8") as fh:
        json.dump({"schema": 1, "routes": [{"taskKind": "read-check", "harness": "yt-ops"}]}, fh)
    with open(os.path.join(ROOT, "brief.md"), "w", encoding="utf-8") as fh:
        fh.write("Count the lines of in/sample.txt.\n")
    observed = {rt: scenario(rt) for rt in RUNTIMES}
    for rt, obs in observed.items():
        for key, want in EXPECTED.items():
            got = obs[key]
            check(f"{rt}: {key}", normalize(got, rt) == normalize(want, rt), f"want {want!r}, got {got!r}")
    a, b = (normalize(observed[rt], rt) for rt in RUNTIMES)
    for key in sorted(a):
        check(f"equivalent: {key}", a[key] == b[key], f"claude {a[key]!r} vs codex {b[key]!r}")


# ---------- generated manifests ----------

def test_vault():
    """folderKind: vault — the vault comes from the local config and reaches the sandbox."""
    vault = os.path.join(core.HOME, f"yt-contract-vault-{os.getpid()}")
    os.makedirs(vault, exist_ok=True)
    try:
        core.write_json_atomic(core.CONFIG, {"vaults": {"v": vault}})
        brief = os.path.join(ROOT, "brief.md")
        for rt in RUNTIMES:
            stop_all()
            run = lambda tid, *extra: quiet(spawn_mod.main, [tid, "yt-wiki", "--runtime", rt, "--runner", "fake",  # noqa: E731
                                                             "--deadline", FIXED_DEADLINE, "--brief", brief, *extra])[0]
            check(f"{rt}: vault harness refuses to start without --vault", run(f"nv-{rt}", "--experimental") == 1)
            real_load = core.load_harness
            try:
                core.load_harness = lambda n: {**real_load(n), "experimental": True}
                check(f"{rt}: experimental harness refuses without --experimental", run(f"ne-{rt}", "--vault", "v") == 1)
                other = "codex" if rt == "claude" else "claude"
                core.load_harness = lambda n: {**real_load(n), "runtimes": [other]}
                check(f"{rt}: a runtime not in runtimes: refuses without --experimental",
                      run(f"nr-{rt}", "--vault", "v") == 1)
            finally:
                core.load_harness = real_load
            check(f"{rt}: unknown vault refused", run(f"uv-{rt}", "--experimental", "--vault", "nope") == 1)
            check(f"{rt}: vault harness starts", run(f"va-{rt}", "--experimental", "--vault", "v") == 0)
            e = entry(f"va-{rt}")
            check(f"{rt}: vault path kept in the session list", e.get("vaultPath") == os.path.realpath(vault))
            argv = last_session(f"va-{rt}")["argv"]
            gen = os.path.join(core.task_dir(f"va-{rt}"), f"sandbox-{rt}." + ("bwrap" if PLATFORM == "linux" else "sb")
                               + ".generated")
            text = open(gen, encoding="utf-8").read()
            check(f"{rt}: sandbox writes the vault", os.path.realpath(vault) in text, gen)
            with open(os.path.join(core.task_dir(f"va-{rt}"), "TASK.md"), encoding="utf-8") as fh:
                check(f"{rt}: work order names the vault", f"Vault (read and write): {os.path.realpath(vault)}" in fh.read())
            stop_all()
            check(f"{rt}: resume keeps the vault", yt("resume", f"va-{rt}") == 0
                  and os.path.realpath(vault) in open(gen, encoding="utf-8").read())
            check(f"{rt}: no saved model: the runtime default (no model flag)",
                  not any(x in json.dumps(last_session(f"va-{rt}")["argv"]) for x in ("--model", "model=")))
            del argv
        # A git vault is never written directly: a private clone on branch yt/<task id>.
        for args in (["init", "-q", "-b", "main"], ["-c", "user.name=T", "-c", "user.email=t@example.invalid",
                                                     "commit", "-q", "--allow-empty", "-m", "first"]):
            subprocess.run(["git", *args], cwd=vault, check=True, capture_output=True)
        # The Obsidian settings are git-ignored, as in many vaults: the clone gets a copy.
        os.makedirs(os.path.join(vault, ".obsidian"))
        with open(os.path.join(vault, ".obsidian", "app.json"), "w", encoding="utf-8") as fh:
            fh.write('{"newFileLocation": "folder", "newFileFolderPath": "Zettel"}')
        with open(os.path.join(vault, ".gitignore"), "w", encoding="utf-8") as fh:
            fh.write(".obsidian/\n")
        subprocess.run(["git", "add", ".gitignore"], cwd=vault, check=True)
        subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "ignore"],
                       cwd=vault, check=True)
        spawn = lambda tid, rt: quiet(spawn_mod.main, [tid, "yt-wiki", "--runtime", rt, "--runner", "fake",  # noqa: E731
                                                       "--deadline", FIXED_DEADLINE, "--brief", brief, "--vault", "v"])[0]
        with open(os.path.join(vault, "draft.md"), "w", encoding="utf-8") as fh:
            fh.write("# not committed\n")
        check("git vault: uncommitted notes refuse the start (the clone would miss them)", spawn("gd-claude", "claude") == 1)
        os.remove(os.path.join(vault, "draft.md"))
        os.makedirs(os.path.join(vault, "docs"))
        core.write_json_atomic(core.CONFIG, {"vaults": {"v": os.path.join(vault, "docs")}})
        check("a vault inside a git repository is refused (it would be written in place)", spawn("gs-claude", "claude") == 1)
        core.write_json_atomic(core.CONFIG, {"vaults": {"v": vault}})
        orders = {}
        for rt in RUNTIMES:
            stop_all()
            tid = f"gv-{rt}"
            check(f"{rt}: git vault starts", quiet(spawn_mod.main, [tid, "yt-wiki", "--runtime", rt, "--runner", "fake",
                                                                   "--deadline", FIXED_DEADLINE, "--brief", brief,
                                                                   "--vault", "v"])[0] == 0)
            e = entry(tid)
            clone = os.path.join(core.task_dir(tid), "repo")
            check(f"{rt}: git vault: the session gets a clone on its own branch",
                  e.get("vaultPath") == clone == e.get("repoClone") and e.get("repoBranch") == f"yt/{tid}"
                  and e.get("repoSource") == os.path.realpath(vault))
            gen = os.path.join(core.task_dir(tid), f"sandbox-{rt}." + ("bwrap" if PLATFORM == "linux" else "sb")
                               + ".generated")
            text = open(gen, encoding="utf-8").read()
            check(f"{rt}: git vault: sandbox writes the clone and reads only the vault's objects",
                  clone in text and os.path.join(os.path.realpath(vault), ".git", "objects") in text
                  and text.count(os.path.realpath(vault)) == text.count(os.path.join(os.path.realpath(vault), ".git", "objects")))
            with open(os.path.join(core.task_dir(tid), "TASK.md"), encoding="utf-8") as fh:
                order = fh.read()
            orders[rt] = order.replace(rt, "<rt>")
            check(f"{rt}: git vault: ignored tool settings are copied into the clone",
                  os.path.isfile(os.path.join(clone, ".obsidian", "app.json")))
            check(f"{rt}: git vault: work order names the clone and the branch",
                  f"Vault (your private clone of {os.path.realpath(vault)}, branch yt/{tid}" in order, order)
            stop_all()
            check(f"{rt}: git vault: bring fetches the branch into the vault", yt("bring", tid) == 0
                  and subprocess.run(["git", "rev-parse", "--verify", f"refs/heads/yt/{tid}"], cwd=vault,
                                     capture_output=True).returncode == 0)
        check("equivalent: same work order for a git vault", orders.get("claude") == orders.get("codex"))
    finally:
        shutil.rmtree(vault, ignore_errors=True)


def test_repo():
    """folderKind: worktree — the clone, its sandbox, the same work order, and bring only once stopped."""
    src = os.path.join(core.HOME, f"yt-contract-src-{os.getpid()}")
    os.makedirs(src, exist_ok=True)
    try:
        for args in (["init", "-q", "-b", "main"], ["-c", "user.name=T", "-c", "user.email=t@example.invalid",
                                                     "commit", "-q", "--allow-empty", "-m", "first"]):
            subprocess.run(["git", *args], cwd=src, check=True, capture_output=True)
        core.write_json_atomic(core.CONFIG, {"repos": {"app": src}})
        Path(src, "pyproject.toml").touch()
        subprocess.run(["git", "add", "pyproject.toml"], cwd=src, check=True)
        subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.invalid",
                        "commit", "-q", "-m", "Python project"], cwd=src, check=True)
        Path(src, "Cargo.toml").touch()
        check("project: configure target repo", yt("project", "--repo", "app", "set", "modules", "auto") == 0)
        check("project: target budget", yt("project", "--repo", "app", "set", "efficiency", "economy") == 0)
        brief = os.path.join(ROOT, "brief.md")
        orders = {}
        for rt in RUNTIMES:
            stop_all()
            run = lambda tid, *extra: quiet(spawn_mod.main, [tid, "yt-code", "--runtime", rt, "--runner", "fake",  # noqa: E731
                                                             "--deadline", FIXED_DEADLINE, "--brief", brief, *extra])[0]
            check(f"{rt}: worktree harness refuses to start without --repo", run(f"nr-{rt}", "--experimental") == 1)
            check(f"{rt}: unknown repo refused", run(f"ur-{rt}", "--experimental", "--repo", "nope") == 1)
            check(f"{rt}: --vault refused for a repo harness", run(f"rv-{rt}", "--experimental", "--repo", "app",
                                                                   "--vault", "v") == 1)
            tid = f"wt-{rt}"
            check(f"{rt}: worktree harness starts", run(tid, "--experimental", "--repo", "app") == 0)
            check(f"{rt}: project checks and budget from target",
                  "documented Python tests" in Path(core.task_dir(tid), "TASK.md").read_text()
                  and entry(tid)["efficiency"] == "economy" and entry(tid)["project"] == os.path.realpath(src))
            check(f"{rt}: ignore source-only project markers",
                  "Rust tests" not in Path(core.task_dir(tid), "TASK.md").read_text())
            rc, rows = quiet(yt_mod.main, ["history", "--repo", "app", "--json"])
            check(f"{rt}: target history", rc == 0 and tid in [r["task"] for r in json.loads(rows)])
            e = entry(tid)
            clone = os.path.join(core.task_dir(tid), "repo")
            check(f"{rt}: the clone and its branch are in the session list",
                  e.get("repoClone") == clone and e.get("repoBranch") == f"yt/{tid}" and e.get("repoBase"))
            gen = os.path.join(core.task_dir(tid), f"sandbox-{rt}." + ("bwrap" if PLATFORM == "linux" else "sb")
                               + ".generated")
            text = open(gen, encoding="utf-8").read()
            check(f"{rt}: sandbox writes the clone and reads the source's objects only",
                  clone in text and os.path.join(os.path.realpath(src), ".git", "objects") in text)
            with open(os.path.join(core.task_dir(tid), "TASK.md"), encoding="utf-8") as fh:
                orders[rt] = fh.read().replace(rt, "<rt>")
            check(f"{rt}: bring refused while the session runs", yt("bring", tid) == 1)
            stop_all()
            check(f"{rt}: bring works once stopped (empty branch is fetched as is)", yt("bring", tid) == 0)
            check(f"{rt}: resume keeps the clone", yt("resume", tid) == 0 and clone in open(gen, encoding="utf-8").read())
            stop_all()
        check("equivalent: same work order for a repository task", orders.get("claude") == orders.get("codex"))
    finally:
        shutil.rmtree(src, ignore_errors=True)


def test_sources():
    build = load_script("yt-build")
    with tempfile.TemporaryDirectory() as tmp:
        build.REPO = tmp
        for name in ("yt-core", "yt-ops"):
            shutil.copytree(os.path.join(REPO, name), Path(tmp, name))
        source = Path(tmp, "yt-ops", "harness.yaml")
        original = source.read_text()
        for before, after, error in (
            ("schema: 1", "schema: true", "unsupported schema"),
            ("sandbox:", "sandbox:\n  read: []", "duplicate key"),
            ("schema: 1", "schema: 1\nschema: 1", "duplicate key"),
            ("[claude, codex]", "[other]", "runtimes"),
            ("[claude, codex]", "[]", "experimental"),
            ("2h", "soon", "deadlineDefault"),
            ('["<task-folder>"]', '"<task-folder>"', "sandbox.read"),
            ("<task-folder>/out/", "<repo>", "sandbox.write"),
        ):
            source.write_text(original.replace(before, after))
            for label, validate in (("build", build.load_sources),
                                    ("runtime", lambda: core.load_plugin_source(source, "yt-ops"))):
                try:
                    validate()
                except ValueError as exc:
                    check(f"{label}: rejects {after!r}", error in str(exc) and str(source) in str(exc), str(exc))
                else:
                    check(f"{label}: rejects {after!r}", False)
        source.write_text(original)
        for rel in ("evals/result.py", "skills/read-only-investigation/SKILL.md"):
            file = source.parent / rel
            file.rename(file.with_suffix(".bak"))
            try:
                build.load_sources()
            except ValueError as exc:
                check(f"build: missing {rel}", rel in str(exc), str(exc))
            else:
                check(f"build: missing {rel}", False)
            file.with_suffix(".bak").rename(file)


def test_build():
    test_sources()
    r = subprocess.run([sys.executable, os.path.join(BIN, "yt-build"), "--check"], capture_output=True, text=True)
    check("yt-build --check: runtime manifests match neutral sources", r.returncode == 0, r.stderr.strip())
    for plugin in ["yt-core"] + core.harness_names():
        with open(os.path.join(REPO, plugin, ".claude-plugin", "plugin.json"), encoding="utf-8") as fh:
            cl = json.load(fh)
        with open(os.path.join(REPO, plugin, ".codex-plugin", "plugin.json"), encoding="utf-8") as fh:
            cx = json.load(fh)
        same = all(cl[k] == cx[k] for k in ("name", "version", "description"))
        check(f"{plugin}: same name, version, description for both runtimes", same, f"{cl} vs {cx}")


# ---------- global setup drift ----------

def fake_home(claude_md, codex_md, claude_settings=None, codex_hooks=None, codex_toml=""):
    home = tempfile.mkdtemp(dir=ROOT, prefix="home")
    os.makedirs(os.path.join(home, ".claude"))
    os.makedirs(os.path.join(home, ".codex"))
    files = {".claude/CLAUDE.md": claude_md, ".codex/AGENTS.md": codex_md,
             ".claude/settings.json": json.dumps(claude_settings or {}),
             ".codex/hooks.json": json.dumps({"hooks": codex_hooks or {}}), ".codex/config.toml": codex_toml}
    for rel, text in files.items():
        with open(os.path.join(home, rel), "w", encoding="utf-8") as fh:
            fh.write(text)
    return home


def test_parity():
    real = importlib.reload(parity)   # undo the stub used by the scenarios
    md = "# Global\n- Respond in Korean.\n"
    linked = {"env": {"CLAUDE_CODE_PLUGIN_DIRS": "/x/yt-core"}}
    toml = '[plugins."yt-core@yt-harness"]\nenabled = true\n'
    cases = [
        ("same instructions and plugins", fake_home(md, md + "\n", linked, None, toml), 0),
        ("instructions differ", fake_home(md, "# Global\n- Respond in English.\n", linked, None, toml), 1),
        ("hooks are not drift (disabled per run)", fake_home(md, md, dict(linked, hooks={"Stop": []}),
                                                             {"Stop": []}, toml), 0),
        ("plugin enabled in Codex only", fake_home(md, md, linked, None,
                                                   toml + '[plugins."extra@m"]\nenabled = true\n'), 1),
        ("Codex instruction key", fake_home(md, md, linked, None, 'developer_instructions = "x"\n' + toml), 1),
        ("global instructions at 200 lines or more", fake_home(md * 100, md * 100, linked, None, toml), 2),
        ("200 lines without a final newline still count", fake_home((md * 100).rstrip("\n"), md * 100,
                                                                     linked, None, toml), 2),
    ]
    for name, home, want in cases:
        got = real.problems(home, require_both=False)
        check(f"parity: {name}", len(got) == want, f"want {want} problems, got {got}")
    override = fake_home(md, "# old\n", linked, None, toml)
    with open(os.path.join(override, ".codex", "AGENTS.override.md"), "w", encoding="utf-8") as fh:
        fh.write(md)
    check("parity: AGENTS.override.md wins over AGENTS.md", real.problems(override, require_both=False) == [])

    # Interface mods (mods/) are Claude-only display; sub-sessions drop them, parity skips them.
    mod = os.path.join(core.MODS, "token-usage")
    with_mod = {"env": {"CLAUDE_CODE_PLUGIN_DIRS": os.pathsep.join(["/x/yt-core", mod])}}
    home = fake_home(md, md, with_mod, None, toml)
    check("parity: interface mods are not drift", real.problems(home, require_both=False) == [],
          real.problems(home, require_both=False))
    stray = {"env": {"CLAUDE_CODE_PLUGIN_DIRS": "/x/yt-core:/elsewhere/token-usage"}}
    check("parity: a plugin dir outside mods/ still counts",
          len(real.problems(fake_home(md, md, stray, None, toml), require_both=False)) == 1)
    argv = launch.claude_isolation(home)
    settings = json.loads(argv[argv.index("--settings") + 1])
    check("sub-session: no plugin dirs (mods, yt-core) and no user settings",
          "env" not in settings and argv[:2] == ["--setting-sources", "project,local"], argv)


def test_projects():
    stop_all()
    projects = yt_mod.projects
    config = core.read_json(core.CONFIG, {})
    routes = core.read_json(projects.ROUTES, {})
    cwd = os.getcwd()
    try:
        workspace = Path(ROOT, "sample")
        (workspace / ".git").mkdir(parents=True)
        (workspace / "src").mkdir()
        (workspace / "package.json").write_text("ignore me")
        os.chdir(workspace / "src")
        core.write_json_atomic(core.CONFIG, {"efficiency": "quality", "repos": {"sample": str(workspace)}})
        check("project: default suggests without injecting", projects.resolve(str(workspace)) == ("quality", "suggest")
              and not projects.guidance(str(workspace), "suggest"))
        check("project: discover from subdirectory", projects.root() == str(workspace)
              and projects.detect(projects.root()) == {"node": "package.json"})
        with patch("builtins.input", side_effect=["economy", "auto", "n"]):
            check("project: wizard cancellation", yt("project", "setup") == 0
                  and projects.resolve(str(workspace)) == ("quality", "suggest"))
        with patch("builtins.input", side_effect=["economy", "auto", "y"]):
            check("project: save wizard", yt("project", "setup") == 0
                  and projects.resolve(str(workspace)) == ("economy", "auto"))
        check("project: current check ignores missing unrelated project", yt("config", "check", "--current") == 0)
        check("project: explicit override", projects.resolve(str(workspace), "balanced") == ("balanced", "auto"))
        check("project: no untrusted commands", "ignore me" not in projects.guidance(str(workspace), "auto"))
        check("project: invalid choice does not overwrite", yt("project", "set", "modules", "all") == 1
              and projects.resolve(str(workspace))[1] == "auto")
        check("project: runtime cannot be overridden", yt("project", "set", "runtime", "both") == 1)
        check("project: reset inherits defaults", yt("project", "reset") == 0
              and projects.resolve(str(workspace)) == ("quality", "suggest"))
        tid = "project-history"
        check("history: spawn", spawn(tid, "claude") == 0)
        stop_all()
        yt_status(tid, "failed", "--reason", "private test failure")
        archive_path = Path(yt_mod.history.ARCHIVE)
        saved = archive_path.read_bytes() if archive_path.exists() else b"{}"
        for bad in (b"{", b'{"a":1,"a":2}', b'{"run":[]}'):
            archive_path.write_bytes(bad)
            rc, report = quiet(yt_mod.main, ["panel", "--current", "--no-doctor"])
            check("history: corrupt archive keeps project settings visible",
                  rc == 0 and "History unavailable" in report and "Efficiency:" in report
                  and yt("config", "check", "--current") == 1)
            check("history: malformed archive blocks forget without data loss",
                  yt("forget", tid) == 1 and entry(tid) and archive_path.read_bytes() == bad)
        archive_path.write_bytes(saved)
        check("history: forget", yt("forget", tid) == 0)
        rc, text = quiet(yt_mod.main, ["history", "--current", "--failed", "--json"])
        check("history: failure retained without private content",
              rc == 0 and "private test failure" not in text and json.loads(text)[0]["task"] == tid)
        check("panel: per-project runs", tid in quiet(yt_mod.main, ["panel", "--current", "--no-doctor"])[1])
        check("history: invalid options return 1", yt("history", "--days", "bad") == 1)
        check("history: post-forget eval without metrics", yt("eval", tid, "fail") == 0)
        first = yt_mod.history.latest(tid)[0]["runId"]
        shutil.rmtree(core.task_dir(tid))
        check("history: reuse id", spawn(tid, "codex") == 0)
        stop_all()
        yt_status(tid, "failed", "--reason", "test")
        check("history: new run owns new verdict", yt("forget", tid) == 0 and yt("eval", tid, "pass") == 0
              and {r["runId"]: r.get("verdict") for r in yt_mod.history.rows(str(workspace))}
              == {first: "fail", yt_mod.history.latest(tid)[0]["runId"]: "pass"})
        archive = core.read_json(yt_mod.history.ARCHIVE)
        archive[first]["at"] = "2000-01-01T00:00:00+00:00"
        core.write_json_atomic(yt_mod.history.ARCHIVE, archive)
        check("history: prune preview keeps runs", yt("history", "prune", "--days", "30") == 0
              and len(yt_mod.history.rows(str(workspace))) == 2)
        check("history: only old records removed", yt("history", "prune", "--days", "30", "--apply") == 0
              and len(yt_mod.history.rows(str(workspace))) == 1)
        missing = str(workspace / "deleted")
        core.write_json_atomic(projects.PROFILES, {missing: {"modules": "auto"}})
        check("project: clear deleted workspace", yt("project", "reset", "--path", missing) == 0
              and missing not in core.read_json(projects.PROFILES))
        link = Path(ROOT, "sample-link")
        link.symlink_to(workspace, target_is_directory=True)
        core.write_json_atomic(core.CONFIG, {"repos": {"alias": str(link)}})
        check("project: symlinked repo matches canonical history", projects.root("alias") == str(workspace)
              and tid in quiet(yt_mod.main, ["history", "--repo", "alias"])[1])
        os.chdir(cwd)
        check("history: project isolation", tid not in quiet(yt_mod.main, ["history", "--current"])[1])
        core.write_json_atomic(core.CONFIG, {"repos": {"a": str(workspace), "b": str(workspace / "src" / "..")}})
        core.write_json_atomic(projects.ROUTES, {"routes": [{"taskKind": "change", "harness": "yt-code", "repo": "a"}]})
        issues = projects.problems(projects.root())
        check("config: duplicate alias does not invalidate an existing route",
              any("duplicate repository" in item for item in issues)
              and not any("unknown repository" in item for item in issues))
        route = {"taskKind": "same", "harness": "yt-ops"}
        core.write_json_atomic(projects.ROUTES, {"routes": [route, route]})
        rc, text = quiet(yt_mod.main, ["config", "check"])
        check("config: duplicate path and ambiguous route",
              rc == 1 and "duplicate repository" in text and "duplicate route" in text and yt("route", "same") == 1)
        Path(projects.ROUTES).write_text('{"routes": [], "routes": []}')
        check("config: duplicate JSON keys", "duplicate key" in quiet(yt_mod.main, ["config", "check"])[1])
    finally:
        os.chdir(cwd)
        core.write_json_atomic(core.CONFIG, config)
        core.write_json_atomic(projects.ROUTES, routes)
        stop_all()


def test_efficiency():
    stop_all()
    config = core.read_json(core.CONFIG, {})
    try:
        check("efficiency: invalid mode rejected", yt("efficiency", "invalid") == 1)
        check("efficiency: default balanced", yt_mod.efficiency.mode() == "balanced")
        check("efficiency: invalid report period rejected", yt("efficiency", "report", "--days", "0") == 1)
        check("efficiency: report available", yt("efficiency", "report") == 0)
        for rt in RUNTIMES:
            stop_all()
            name = "efficient-" + rt
            yt("efficiency", "economy")
            check(f"{rt}: start in economy", spawn(name, rt) == 0)
            order = Path(core.task_dir(name), "TASK.md").read_text()
            check(f"{rt}: budget in work order and environment",
                  "economy:" in order and "pipefail" in order and "yt-summary" in order
                  and last_session(name)["env"]["YT_EFFICIENCY"] == "economy")
            yt("stop", name)
            yt("efficiency", "quality")
            check(f"{rt}: resume preserves mode", yt("resume", name) == 0
                  and last_session(name)["env"]["YT_EFFICIENCY"] == "economy")
            args = [name + "-once", "yt-ops", "--runtime", rt, "--runner", "fake",
                    "--brief", os.path.join(ROOT, "brief.md"), "--efficiency", "balanced"]
            check(f"{rt}: one-off override leaves preference intact",
                  quiet(spawn_mod.main, args)[0] == 0 and entry(args[0])["efficiency"] == "balanced"
                  and yt_mod.efficiency.mode() == "quality")
        check("efficiency: unrelated settings unchanged",
              {k: v for k, v in core.read_json(core.CONFIG).items() if k != "efficiency"} == config)
        update = load_script("yt-update")
        with patch.object(update, "git", side_effect=AssertionError), patch.object(update, "setup", side_effect=AssertionError), \
                patch.object(update, "checks", return_value="failed") as checks:
            check("verify only: failure propagates without git or setup",
                  update.main(["--verify-only", "--full"]) == 1 and checks.call_args.args == (True,))
    finally:
        core.write_json_atomic(core.CONFIG, config)
        stop_all()


def test_runtime_policy():
    stop_all()
    config = core.read_json(core.CONFIG, {})
    try:
        args = ["--brief", os.path.join(ROOT, "brief.md"), "--runner", "fake"]

        def start(task, *flags):
            return quiet(spawn_mod.main, [task, "yt-ops", *args, *flags])[0]

        check("runtime: existing config defaults to both, reviews off",
              yt_mod.runtime_policy.policy() == ("both", "off"))
        for rt, other in (("claude", "codex"), ("codex", "claude")):
            source = "source-" + rt
            stop_all()
            check(f"{rt}: single runtime is the spawn default",
                  yt("runtime", rt) == 0 and start(source) == 0 and entry(source)["runtime"] == rt)
            check(f"{rt}: explicit disallowed runtime refused",
                  start("blocked-" + rt, "--runtime", other) == 1 and not entry("blocked-" + rt))
            check(f"{rt}: review off by default", start("off-" + rt, "--review-of", source) == 1)
            check(f"{rt}: invalid cross mode leaves config unchanged",
                  yt("runtime", rt, "--review", "cross") == 1 and yt_mod.runtime_policy.policy() == (rt, "off"))
            with patch.object(yt_mod.lab, "improve_brief", return_value="test"), \
                    patch.object(subprocess, "call", return_value=0) as call:
                check(f"{rt}: proposal cannot use the other runtime",
                      yt("improve", "yt-ops", "--propose", "--runtime", other) == 1 and not call.called)
                rc = yt("improve", "yt-ops", "--propose")
                argv = call.call_args.args[0]
                check(f"{rt}: proposal respects default", rc == 0 and argv[argv.index("--runtime") + 1] == rt)
            same = "same-" + rt
            check(f"{rt}: independent review on same runtime",
                  yt("runtime", rt, "--review", "same") == 0 and start(same, "--review-of", source) == 0
                  and entry(same)["runtime"] == rt and entry(same)["reviewOf"] == source)
            check(f"{rt}: no review override", start("override-" + rt, "--review-of", source, "--runtime", rt) == 1)
            cross = "cross-" + rt
            check(f"{rt}: explicit cross review",
                  yt("runtime", "both", "--review", "cross") == 0 and start(cross, "--review-of", source) == 0
                  and entry(cross)["runtime"] == other)
            stop_all()
            check(f"{rt}: cannot resume or answer on blocked runtime",
                  yt("runtime", other) == 0 and yt("resume", source) == 1 and yt("answer", source, "ok") == 1)
        check("runtime: unrelated config preserved",
              {k: v for k, v in core.read_json(core.CONFIG).items() if k != "runtimePolicy"} == config)
        core.write_json_atomic(core.CONFIG, {"runtimePolicy": {"mode": "unknown"}})
        check("runtime: corrupt policy fails closed", start("bad-policy") == 1)
    finally:
        core.write_json_atomic(core.CONFIG, config)
        stop_all()


# ---------- live ----------

def test_live():
    work = os.path.expanduser(REAL_ENV.get("YT_WORK", "~/yt-work"))
    local = os.path.expanduser(REAL_ENV.get("YT_LOCAL", "~/yt-local"))
    mode, _ = yt_mod.runtime_policy.policy(os.path.join(local, "config.json"))
    allowed = RUNTIMES if mode == "both" else (mode,)
    env = REAL_ENV   # the machine's real environment, without the fakes set for the scenarios
    run = lambda *a: subprocess.run([os.path.join(BIN, a[0]), *a[1:]], env=env, capture_output=True, text=True)  # noqa: E731
    results_md, states = {}, {}
    for rt in allowed:
        tid = f"contract-live-{rt}-{uuid.uuid4().hex[:12]}"
        task = os.path.join(work, tid)
        os.makedirs(os.path.join(task, "in"))
        with open(os.path.join(task, "in", "sample.txt"), "w", encoding="utf-8") as fh:
            fh.write("Hello title\nsecond\nthird\n")
        with open(os.path.join(task, "in", "BRIEF.md"), "w", encoding="utf-8") as fh:
            fh.write("Read in/sample.txt. Write out/result.md with exactly two lines and nothing else:\n"
                     "`title: <first line of the file>` and `lines: <number of lines>`.\n")
        r = run("yt-spawn", tid, "yt-ops", "--runtime", rt, "--deadline", "15m")
        check(f"live {rt}: spawn", r.returncode == 0, r.stderr.strip())
        if r.returncode:
            results_md[rt] = None
            continue
        end = time.time() + 600
        while time.time() < end and (json.load(open(os.path.join(task, "out", "status.json")))
                                     .get("state") not in core.FINAL):
            time.sleep(5)
        states[rt] = json.load(open(os.path.join(task, "out", "status.json"))).get("state")
        try:
            results_md[rt] = open(os.path.join(task, "out", "result.md"), encoding="utf-8").read().strip()
        except OSError:
            results_md[rt] = None
        run("yt", "stop", tid)
        if run("yt", "forget", tid).returncode == 0:
            shutil.rmtree(task, ignore_errors=True)
        check(f"live {rt}: done", states[rt] == "done", f"state {states[rt]}")
        check(f"live {rt}: expected result", results_md[rt] == "title: Hello title\nlines: 3", repr(results_md[rt]))
    if len(allowed) == 2:
        check("live: same result.md", results_md["claude"] == results_md["codex"] is not None, repr(results_md))


def test_live_selection():
    """Exercise live routing without starting a runtime or touching user tasks."""
    with tempfile.TemporaryDirectory() as tmp:
        calls = []

        def simulate(argv, **kwargs):
            if os.path.basename(argv[0]) == "yt-spawn":
                calls.append(argv[argv.index("--runtime") + 1])
                out = Path(tmp, argv[1], "out")
                out.mkdir()
                (out / "status.json").write_text('{"state":"done"}')
                (out / "result.md").write_text("title: Hello title\nlines: 3")
            return subprocess.CompletedProcess(argv, 0, "", "")

        for rt in RUNTIMES:
            calls.clear()
            core.write_json_atomic(os.path.join(tmp, "config.json"), {"runtimePolicy": {"mode": rt}})
            with patch.dict(REAL_ENV, YT_LOCAL=tmp, YT_WORK=tmp), patch.object(subprocess, "run", simulate):
                with contextlib.redirect_stdout(io.StringIO()):
                    test_live()
            check(f"live routing simulation: only {rt}", calls == [rt])


def main(argv):
    plat = ytplatform.load()
    if plat.sandbox_problem():
        print(f"skip: {plat.sandbox_problem()}")
        return 0
    try:
        test_scenarios()
        test_vault()
        test_repo()
        test_build()
        test_parity()
        test_runtime_policy()
        test_projects()
        test_efficiency()
        test_live_selection()
        if "--live" in argv:
            test_live()
    finally:
        shutil.rmtree(ROOT, ignore_errors=True)
    print(f"passed={results['pass']} failed={results['fail']}")
    return 0 if results["fail"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
