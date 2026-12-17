# Which methods should yt-harness try next?

[All guides](README.md) · [Current evaluation rules](roadmap.md#run-evaluation)

Research note · 2026-12-17 · baseline `ff11672`

**Start by measuring the result of a task.** The current checks can confirm
that a report has the expected shape. A successful report can still describe
a change that never happened. Using that same signal to choose skills to
improve can hide errors.

The experiments below are proposals. They do not change the CLI, its recorded
verdicts, or the permissions of a sub-session.

## A small test you can repeat

Run this from the repository root with Python 3.9 or later. It uses temporary
files, no model calls and no production evaluation records.

```sh
python3 - <<'PY'
import os
from pathlib import Path
import subprocess
import sys
import tempfile

cases = [
    ("yt-code", "No changes made. Example only: deadbee"),
    ("yt-wiki", "Source: missing-note.md"),
    ("yt-ops", "title: Wrong answer\nlines: 999"),
    ("yt-improve", "yt improve"),
    ("yt-code", "No changes made."),
    ("yt-wiki", "No sources"),
]
with tempfile.TemporaryDirectory() as task:
    out = Path(task) / "out"
    out.mkdir()
    (out / "status.json").write_text('{"state":"done"}')
    for harness, report in cases:
        (out / "result.md").write_text(report + "\n")
        result = subprocess.check_output(
            [sys.executable, f"{harness}/evals/result.py", task],
            env=dict(os.environ, YT_LOCAL=task), text=True)
        print(harness, result.strip().splitlines()[-1])
PY
```

| Input to the evaluator | Observed | What the check leaves open |
|---|---|---|
| Example hash with no repository | pass | Does the task branch contain that commit? |
| Path with no vault | pass | Does the note exist and support the answer? |
| Arbitrary title and count without an input | pass | Does the answer match the input? |
| Only the phrase `yt improve` | pass | Is there a supported recommendation? |
| Code report without a hash | fail | A missing marker is detectable. |
| Wiki report without a path | fail | A correct answer that no source exists can fail too. |

This isolates [the shared evaluator](../yt-core/lib/ytlib/evalkit.py) and
the four harness scripts. [Collection](../yt-core/bin/yt) separately checks
task identity and status and can inspect a repository branch. These six
constructed cases establish what the scripts check. They cannot estimate
the frequency of incorrect results in real tasks.

## Priorities

Effort is relative to this checkout. Small experiments need only synthetic
fixtures. Medium experiments need new evidence or repeated runtime runs.

| Order | Method | First change to try | Effort |
|---|---|---|---|
| 1 | Outcome evaluation | Separate report validity from task correctness | Small for fixtures, medium for integration |
| 2 | Acceptance test-driven development | Turn one behavior in the brief into a check before implementation | Small |
| 3 | Paired regression trials | Compare the same tasks across revisions within each runtime | Medium |
| 4 | Stateful testing | Generate sequences of stop, resume, answer and collect | Medium |
| 5 | Agent interface design | Try a concise recovery hint for one frequent failure | Small once a recurring failure is identified |

### 1. Check evidence for each kind of work

[Anthropic's evaluation guide](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents)
distinguishes the environment's final state from the agent's account of it.
Record the outcome separately as verified, contradicted or unverified in a
trial report. Keep existing verdicts unchanged until a human compares both.

- **yt-code** — For a brief requiring a commit, resolve the reported hash
  against the coordinator's validated branch range. Include a real commit,
  an unrelated ancestor and an invented hash. Use the existing
  [quarantine workflow](../yt-core/lib/ytlib/gitwork.py). Keep any execution
  of changed project code inside an isolated test environment.
- **yt-wiki** — Following the distinction between retrieval and faithfulness
  in [Ragas](https://arxiv.org/abs/2309.15217), check source selection and
  claim support separately. Use a synthetic vault with conflicting notes,
  an unrelated note and a question with no answer. Accept a justified
  absence of evidence. Avoid granting an evaluator access to a real vault.
- **yt-ops** — For the [quick start](../README.md#run-a-first-task), derive
  the expected title and count from the fixture. Keep the check specific to
  this brief so other investigations can use different formats.
- **yt-improve** — For an old failure and a clean current version, expect a
  reasoned no-change decision and zero new commits. For a new recurring
  failure, inspect the proposed metric and change scope. A human still
  judges whether the proposed skill edit addresses the cause.

### 2. Use acceptance examples with existing skills

[Spec Kit](https://github.com/github/spec-kit/blob/main/spec-driven.md)
puts acceptance criteria in the specification. [SWE-bench's grader](https://github.com/SWE-bench/SWE-bench/blob/main/swebench/harness/grading.py)
checks both repaired behavior and previously passing behavior.

Try one example in the brief for a bug where pausing a task loses its session.
The failing check must show that resume loses the original session ID.
A second check must show that resuming an already running task remains
refused. Repeat both after the fix. Missing dependencies make a trial
inconclusive. Keep the checks after a temporary spec is removed.

Use the existing [spec](../yt-code/skills/spec/SKILL.md) or
[TDD](../yt-code/skills/tdd/SKILL.md) workflow as appropriate. Add a new
skill only if a distinct workflow remains after the pilot.

### 3. Compare like with like

The [version report](../yt-core/lib/ytlib/lab.py) groups historical tasks
by version. A different mix of tasks or runtimes can change the average.
Three tasks per version is a reporting threshold, not a reliability estimate.

Start with two synthetic cases per harness. Run the deterministic checks
first. For one promising change, select two cases, two revisions, two
runtimes and three trials per combination. That is **24 model runs**.
Keep the input, initial repository, model and effort fixed within each
runtime. Alternate revision order and reset the task folder each time.
Separate pilot data from normal metrics using dedicated local and work paths.

Report first-attempt successes, cases passing all three trials, human fixes,
median tokens and turns per runtime. List infrastructure errors separately.
[Anthropic describes the difference between occasional and consistent success](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents).
Investigate any new failure before considering savings. Treat this small
pilot as a way to find regressions. Expand the sample before claiming gains.

### 4. Exercise state transitions

[Hypothesis stateful testing](https://hypothesis.readthedocs.io/en/latest/stateful.html)
explores sequences of actions. Start with short enumerated sequences using
the [existing fake runner](../tests/contract/run.py) and the standard library.
Check that final states stay final, resume preserves the session ID and a
fourth concurrent task is refused. Compare both runtime traces. Save the
shortest failing sequence as a fixed regression test. Consider an optional
test dependency only if enumeration misses important cases.

### 5. Keep routine instructions short

[SWE-agent](https://arxiv.org/abs/2405.15793) studied how tool interfaces
affect coding agents. [OpenAI's harness engineering report](https://openai.com/index/harness-engineering/)
describes linking concise instructions to deeper documentation.
[A study of repository context files](https://arxiv.org/abs/2602.11988)
found extra cost without consistent success gains in its tested settings.
These findings motivate a local experiment. They do not predict savings here.

For one recurring failure, compare the current CLI message with a message
that identifies the failed condition and one valid next action. Measure
repeated errors and turns to recovery. Keep the existing 200-line limit.
Defer broad prompt expansion, an always-on model judge and automatic merging
until there is evidence that simpler checks miss an important class of failures.
