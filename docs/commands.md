# Task and command reference

[Home](../README.md) · [All guides](README.md)

Start with the [first task](../README.md#run-a-first-task). Choose commands
below by task state. The examples are independent. Collect and evaluate a
finished task before forgetting it.

## Runtime access and review

Run `yt runtime` to inspect the machine's settings. Choose one command below.
The choice applies across projects using the same `YT_LOCAL`. It stays out
of exports. Setting a mode without `--review` turns separate reviews off.

| Command | Allowed runtime | Separate review when requested |
|---|---|---|
| `yt runtime codex` | Codex only | Off |
| `yt runtime claude --review same` | Claude only | Fresh Claude session |
| `yt runtime codex --review same` | Codex only | Fresh Codex session |
| `yt runtime both --review same` | Either | Original runtime in a new session |
| `yt runtime both --review cross` | Either | Other runtime |
| `yt runtime both` | Either, default Claude | Off (original defaults) |

Single-runtime mode sets the default for `yt-spawn` and `yt improve --propose`.
An explicit conflicting runtime is refused, including when resuming a task.
Existing sessions keep running. Runtime settings govern harness launches, not
CLI installation, global parity checks or tools invoked outside yt-harness.
The harness does not test subscription status or switch accounts on failure.
Use `yt model` for model and effort settings within a runtime.

### Request a separate review

Prepare a new task folder with `in/BRIEF.md` describing the review and only
the files you want to share. For example, while `read-001` is still registered,
prepare `review-001/in/` with the original sample and a copy of the answer.
Ask the reviewer to compare the title and line count with the sample.

```sh
yt-spawn review-001 yt-ops --review-of read-001
```

The flag looks up the original runtime in the registry. It never copies inputs,
results or diffs. Review uses the read-only investigation harness and its
configured model. Each review may consume quota. Cross review sends the
prepared material to the other runtime. Collection never starts a review.

## Manage a task

Replace `read-001` with your task ID. Use `yt status` to check the state.
The runner can stay alive after the task reaches a final state.

| Situation | Command |
|---|---|
| See active work and deadlines | `yt status` or `yt panel` |
| Watch live updates | `yt watch` |
| Answer a question | `yt answer read-001 "Include blank lines"` |
| Open the runner | `yt attach read-001` |
| Stop the runner | `yt stop read-001` |
| Continue a stopped task | `yt resume read-001 --deadline 1h` |
| Check and print a completed result | `yt collect read-001` |
| Record a pass after a human correction | `yt eval read-001 pass --fixed` |
| Inspect the task summary | `yt card read-001` |
| Remove the registry entry after the runner exits | `yt forget read-001` |

## Configure harnesses

```sh
yt route read-check
yt model yt-ops
yt harness list
```

The following commands change local settings or create files. Run only the
ones you need. See [adding a harness](contributing.md#adding-a-harness).

```sh
yt model yt-ops claude sonnet low
yt harness off yt-ops
yt harness on yt-ops
yt harness new doc-review "Review a document"
```

## Output budgets and verification

Use `yt efficiency` to see the default and recent usage. Pick a mode for new
tasks with `yt efficiency economy`, `yt efficiency balanced` or
`yt efficiency quality`. This preference lives in `YT_LOCAL/config.json`.
The default is `balanced`. Override it for one task with
`yt-spawn read-001 yt-ops --efficiency economy`. Resume keeps the original mode.

| Mode | Reading guidance | Maximum excerpt bytes |
|---|---|---:|
| economy | Search first and read relevant ranges | 1,024 |
| balanced | Start focused and expand as needed | 3,072 |
| quality | Inspect related code and regression risks | 8,192 |

The limit applies to the excerpt from `yt-summary`. The log path and headings
are extra. It is not a total model token cap. Agents receive guidance in
`TASK.md`. Commands without the filter still return their normal output.
Every mode preserves runtime access, model choices, reviews and required tests.

### Run checks without a model

Use `yt verify` to check the yt-harness checkout, including its build,
contracts and sandbox tests. It prints one line per suite and stops at the
first failed suite with the full log path. `yt verify --full` adds the slower
repository guard tests. Neither command pulls changes or runs setup.

For another project, pipe its existing test command through `yt-summary` in
Bash or Zsh. For example, from this checkout run

```sh
set -o pipefail
python3 tests/contract/run.py 2>&1 | yt-summary
```

Keep `pipefail` enabled so a failing test still fails the pipeline.
Short output passes through. For verbose output the filter saves the
complete stream in a private temporary file and shows failure markers and
the tail. For a recognized all-pass listing it keeps just the summary.
Check the exit status even if no error marker appears. Inspect the log for
specific failures and remove it when finished. Logs can contain private data.
Sub-sessions store them under the task's `tmp/` directory.

### Compare measurements

`yt efficiency report --days 30` groups collected main-session measurements
by harness, version, runtime and mode. Older measurements appear as `legacy`.
`PASS` uses the latest evaluation if present, otherwise the final state.
`FIXED` counts human corrections. `INPUT`, cache `READ` and `WRITE`, `OUTPUT`,
file rereads and tool calls are averages per run. `BIG%` counts the share of
runs with tool output above 10,000 bytes. `TOTAL/PASS` divides all recorded
tokens, including cache traffic and failed attempts, by successful runs.
A dash means no run passed. This is a usage measure, not a price estimate.

Compare the same task mix within one runtime and hold model and effort
constant. Check success and human corrections before claiming savings.
Improvement proposals include the current version's last 30 days of usage
when available.

## Review results

```sh
yt metrics --days 7
yt improve
yt improve yt-ops
```

See [evaluation and improvement](roadmap.md#self-improvement) for the data contracts.

## Coordinator and sub-session roles

Usually the coordinator skill (`yt-core/skills/coordinator/SKILL.md`) runs these
for you: it picks the harness from `~/yt-local/routes.json`, writes the brief,
relays questions word for word, and reports the collected result.

`yt-spawn` refuses an id that is already registered, and refuses an `out/`
that is not empty. The result is in `~/yt-work/<id>/out/result.md`.

Inside a sub-session the only state command is `yt-status`:

```sh
yt-status running
yt-status waiting-human --question "Which branch should I compare?"
yt-status done                     # out/result.md must exist
yt-status failed --reason "Input file is missing"
```

## Runners

A runner starts and supervises the sandboxed runtime; pick it with `yt-spawn --runner`.

| Runner | How it runs | Human in the loop |
|---|---|---|
| `tmux` (default) | interactive runtime in a detached tmux session | `yt attach` to type into it, or `yt answer` |
| `headless` | `claude -p` / `codex exec`, one background process per run, no terminal | `yt answer` starts the next run on the same session with the answer; `yt attach` shows the output log |
| `orca` | interactive runtime in an Orca terminal tab (opened in the workspace from `orca.worktree` in `~/yt-local/config.json`, default this checkout) | `yt attach` brings the tab to the front; `yt answer` types into it |

All runners use the same work order, sandbox, environment, and state contract. Headless
needs no tmux, so it also suits machines without a terminal multiplexer.

## Metrics

When a task is collected or forgotten, `yt` reads that runtime's own session log
and appends one line to `~/yt-local/data/metrics.jsonl`: tokens (input, cache read,
cache write, output), turns, tool calls, large tool outputs, file rereads,
compactions, subagents, and success. Numbers only, never content, in the same
shape for Claude and Codex (`ytlib/metrics.py`, parity in `tests/metrics/run.py`).
Main session only; subagent tokens are not counted on either side. A change is
an improvement only if success holds while tokens or turns drop.
