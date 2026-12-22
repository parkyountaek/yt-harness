"""Private per-run summaries. Never export project paths with aggregate metrics."""
import datetime
import os

from . import core, lab, metrics, projects

ARCHIVE = os.path.join(core.DATA, "project-history.json")


def load_archive():
    rows = projects.read(ARCHIVE)
    for row in rows.values():
        if not isinstance(row, dict) or not all(isinstance(row.get(k), str)
                                                for k in ("task", "state", "harness", "runtime", "project", "at")):
            raise ValueError(f"invalid history record in {ARCHIVE}")
    return rows


def evidence():
    usage = {(r.get("taskId"), r.get("sessionId")): sum(r["tokens"].values())
             for r in lab._lines(metrics.METRICS) if r.get("sessionId") and r.get("tokens")}
    return usage, {r["runId"]: r for r in lab._lines(lab.EVALS) if r.get("runId")}


def snapshot(task, entry, usage, verdicts):
    status = core.read_status(core.task_dir(task)) or {}
    state = status.get("state") or ("starting" if entry.get("starting") else "unknown")
    start = entry.get("createdAt") or entry.get("startedAt")
    row = {k: entry.get(k) for k in ("project", "repo", "harness", "runtime", "model", "effort", "efficiency")}
    if not isinstance(state, str) or state not in (*core.STATES, "starting", "unknown"):
        state = "unknown"
    row.update(task=task, state=state, at=start, version=entry.get("harnessVersion"), tokens=usage.get((task, entry.get("runtimeSessionId"))))
    verdict = verdicts.get(entry.get("runId"), {})
    if verdict and verdict.get("runId") == entry.get("runId"):
        row.update(verdict=verdict["verdict"], fixed=verdict.get("humanFixed", False))
    return row


def archive(task, entry):
    """Called under the registry lock, before dropping the live entry."""
    if not entry.get("runId"):
        return
    saved = load_archive()
    row = snapshot(task, entry, *evidence())
    row["sessionId"] = entry.get("runtimeSessionId")
    saved[entry["runId"]] = row
    core.write_json_atomic(ARCHIVE, saved)


def latest(task):
    """Archive insertion order records forget order, even for runs in the same second."""
    saved = load_archive()
    for run_id in reversed(saved):
        row = saved[run_id]
        if row["task"] == task:
            return ({"harness": row["harness"], "runtime": row["runtime"],
                     "runtimeSessionId": row.get("sessionId"), "runId": run_id},
                    {"harnessVersion": row.get("version"), "state": row["state"]})
    return None


def prune(path, days, apply=False):
    cutoff = core.now() - datetime.timedelta(days=days)
    with core.locked(core.REGISTRY_LOCK):
        saved = load_archive()
        remove = [key for key, row in saved.items() if row.get("project") == path
                  and (core.safe_deadline(row.get("at")) or cutoff) < cutoff]
        if apply and remove:
            for key in remove:
                del saved[key]
            core.write_json_atomic(ARCHIVE, saved)
    return len(remove)


def rows(path=None, days=None, failed=False):
    with core.locked(core.REGISTRY_LOCK):
        saved = load_archive()
        sessions = core.load_sessions()["sessions"]
    evidence_pair = evidence()
    for run_id, row in saved.items():
        row.pop("sessionId", None)
        verdict = evidence_pair[1].get(run_id)
        if verdict:
            row.update(verdict=verdict["verdict"], fixed=verdict.get("humanFixed", False))
    for task, entry in sessions.items():
        saved[entry.get("runId", task)] = snapshot(task, entry, *evidence_pair)
    since = core.now() - datetime.timedelta(days=days) if days else None
    result = []
    for run_id, row in saved.items():
        row["runId"] = run_id
        if path and row.get("project") != path:
            continue
        started = core.safe_deadline(row.get("at"))
        if since and (not started or started < since):
            continue
        if failed and row["state"] != "failed" and row.get("verdict") != "fail":
            continue
        result.append(row)
    epoch = core.parse_time("1970-01-01T00:00:00+00:00")
    return sorted(reversed(result), key=lambda r: core.safe_deadline(r.get("at")) or epoch, reverse=True)


def render(records):
    if not records:
        return "No matching runs. New tasks are tracked from yt-core 0.4.0."
    lines = ["STARTED  TASK  HARNESS  RUNTIME  MODEL  EFFORT  MODE  STATE  EVAL  TOKENS  PROJECT"]
    for r in records:
        fields = [r.get(k) or "-" for k in ("at", "task", "harness", "runtime", "model", "effort",
                                            "efficiency", "state", "verdict")]
        if r.get("fixed"):
            fields[-1] += "+fixed"
        fields.extend([str(r["tokens"]) if r.get("tokens") is not None else "-", r.get("project") or "unknown"])
        lines.append("  ".join(fields))
    return "\n".join(lines)
