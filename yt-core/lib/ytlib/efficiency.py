"""Output budgets and local, per-runtime measurements."""
import datetime
import os
import re
import tempfile

from . import core, metrics

LIMITS = {"economy": 1024, "balanced": 3072, "quality": 8192}
DEFAULT = "balanced"
GUIDANCE = {
    "economy": "Search first. Read only relevant ranges and avoid duplicate reads.",
    "balanced": "Read focused excerpts and expand when needed.",
    "quality": "Inspect related code and regression risks in depth.",
}


def mode(value=None):
    if value is None:
        value = core.read_json(core.CONFIG, {}).get("efficiency", DEFAULT)
    if not isinstance(value, str) or value not in LIMITS:
        raise ValueError("expected economy, balanced or quality")
    return value


def save(value):
    with core.locked(core.CONFIG + ".lock"):
        config = core.read_json(core.CONFIG, {})
        config["efficiency"] = mode(value)
        core.write_json_atomic(core.CONFIG, config)


def instruction(value):
    return (f"{value}: {GUIDANCE[value]} Run all required checks. For verbose tests use "
            "`set -o pipefail; <test command> 2>&1 | yt-summary` in bash or zsh. "
            "Check the pipeline exit status and inspect the saved log for failures.")


def summarize(stream, output, directory, value):
    """Preserve exact bytes on disk. Bound memory even for newline-free output."""
    limit = LIMITS[mode(value)]
    marker = re.compile(rb"^\s*(FAIL(?:ED|URE)?\b|ERROR\b|Traceback\b|AssertionError\b|not ok\b)", re.I)
    with tempfile.NamedTemporaryFile(dir=directory, prefix="yt-check-", suffix=".log", delete=False) as log:
        selected = bytearray()
        start = True
        pass_lines = 0
        summary = None
        pass_only = True
        while True:
            chunk = stream.readline(65536)
            if not chunk:
                break
            log.write(chunk)
            if pass_only:
                if not start or not chunk.endswith(b"\n"):
                    pass_only = False
                elif chunk.startswith(b"PASS "):
                    pass_lines += 1
                elif re.fullmatch(rb"passed=\d+ failed=0\r?\n", chunk) and summary is None:
                    summary = chunk
                else:
                    pass_only = False
            if start and len(selected) < limit // 2 and marker.match(chunk):
                selected.extend(chunk[:min(384, limit // 2 - len(selected))])
                if not selected.endswith(b"\n"):
                    selected[-1:] = b"\n"
            start = chunk.endswith(b"\n")
        size = log.tell()
        if pass_only and pass_lines and summary and size > limit:
            output.write(f"[{pass_lines} PASS lines omitted, {size} bytes, full log: {log.name}]\n".encode())
            output.write(summary)
            return
        if size <= limit:
            log.seek(0)
            output.write(log.read())
            name = log.name
        else:
            tail_size = limit - len(selected)
            log.seek(-tail_size, os.SEEK_END)
            tail = log.read()
            if b"\n" in tail[:-1]:
                tail = tail.split(b"\n", 1)[1]
            header = f"[{size} bytes, excerpt only, full log: {log.name}]\n".encode()
            output.write(header + selected + b"[tail]\n" + tail)
            return
    os.unlink(name)


def report(days=30, target=None):
    from .lab import latest_evals

    since = core.now() - datetime.timedelta(days=days)
    groups = {}
    verdicts = latest_evals()
    for row in metrics._lines(metrics.METRICS) if os.path.exists(metrics.METRICS) else ():
        if target and (row["harness"], str(row.get("harnessVersion"))) != target:
            continue
        when = core.safe_deadline(row.get("at"))
        if when and when >= since:
            key = (row["harness"], str(row.get("harnessVersion")), row["runtime"], row.get("efficiency", "legacy"))
            groups.setdefault(key, []).append(row)
    if not groups:
        return "" if target else f"No measurements in the last {days} days."
    table = ["HARNESS VERSION RUNTIME MODE RUNS PASS FIXED INPUT READ WRITE OUTPUT TOTAL/PASS BIG% REREADS TOOLS".split()]
    for key, rows in sorted(groups.items()):
        n = len(rows)
        evaluations = [verdicts.get(r["taskId"], {}) for r in rows]
        passed = sum(e["verdict"] == "pass" if e else r["success"] for r, e in zip(rows, evaluations))
        fixed = sum(bool(e.get("humanFixed")) for e in evaluations)
        totals = [sum(r["tokens"].get(k, 0) for r in rows) for k in ("input", "cacheRead", "cacheWrite", "output")]
        per_pass = f"{sum(totals) / passed:,.0f}" if passed else "-"
        big = sum(bool(r.get("bigOutputs", {}).get("count")) for r in rows)
        means = [f"{t / n:,.0f}" for t in totals]
        tools = [f"{sum(r.get(k, 0) for r in rows) / n:.1f}" for k in ("rereads", "toolCalls")]
        table.append([*key, str(n), str(passed), str(fixed), *means, per_pass, f"{big / n:.0%}", *tools])
    widths = [max(map(len, col)) for col in zip(*table)]
    lines = [" ".join(v.ljust(w) for v, w in zip(row, widths)).rstrip() for row in table]
    lines.append(f"Last {days} days. Token columns and tool counts are per-run means. READ/WRITE are cache tokens.")
    lines.append("TOTAL/PASS includes failed runs and cache traffic. BIG% is the share with large output.")
    return "\n".join(lines)
