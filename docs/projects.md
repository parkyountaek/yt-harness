# Project settings and history

[Home](../README.md) · [All guides](README.md) · [Runtime access](commands.md#runtime-access-and-review)

## Start with one command

Run `yt project` in a repository. It shows the project root, settings and their
sources, detected checks, configuration issues and recent tasks. It makes no
model calls. Use `yt project setup` to change two preferences. Press Enter to
keep a setting, type `inherit` to clear one, then confirm the preview to save.

| Setting | Default | Choose when |
|---|---|---|
| Efficiency | Inherit the machine setting, initially `balanced` | `economy` for short test excerpts, `balanced` for everyday work, `quality` for more output |
| Modules | `suggest` | `suggest` to preview relevant checks, `auto` to include check guidance in repository work orders, `off` to skip suggestions |

For example, enable guidance and use short test excerpts in this project.

```sh
yt project set modules auto
yt project set efficiency economy
yt config explain
yt config check --current
```

Run `yt project set efficiency inherit` to restore only the output default.
Run `yt project reset` to clear both project preferences. For a deleted workspace, use `yt project reset --path PATH` with the
original absolute path. Model choices, history and machine permissions
stay intact.

## Which project gets the settings?

- `--repo` tasks use the source repository. Use `yt project --repo app setup`
  to configure a [registered name](harnesses.md#code-changes) from elsewhere.
- Vault tasks use the selected vault directory. Other tasks use the nearest
  Git root or the directory where you launched the task.
- `--efficiency` wins over the project preference, then the global preference,
  then `balanced`. Resume keeps the original task's mode and work order.
- `yt model` continues to use the launch workspace. Runtime access and review
  policy apply across projects. Project settings cannot change these limits.

`yt project detect` explicitly scans for known markers at the root, including
package manifests, container files, CI workflows and harness definitions.
It reads file names only. Auto mode adds built-in guidance for matching
modules based on the private clone, so uncommitted marker files in the
source do not affect the task. It never installs plugins, runs a detected
script automatically, changes permissions or enables a disabled harness.

## Diagnose and inspect

| Command | What to look for |
|---|---|
| `yt config check` | Duplicate JSON keys, repository aliases, ambiguous routes, invalid model settings and missing paths |
| `yt config check --current` | Global configuration plus this project's preferences and model choices |
| `yt panel --current` | Recent failures, measured token averages and machine health from `yt-doctor` |
| `yt history --current` | Active and archived runs for this project |
| `yt history --repo app --days 7 --failed` | Failed states or failed evaluations in the last week |
| `yt history --json` | All known runs, including local paths. Keep this output private. |

A dash means no measurement or no explicit choice. The panel uses the
last 30 days and shows the five latest runs. A successful status alone does
not guarantee a correct result. Review the evaluation column separately.

Settings live in `~/yt-local/projects.json`. The live registry holds the
project identity. On `yt forget`, a local summary moves to
`~/yt-local/data/project-history.json`. These files stay out of `yt-export`.
History keeps paths and run metadata without prompts, results or failure
messages. Entries are keyed by run ID so reusing a task ID preserves both
runs. After forgetting a task, `yt eval` addresses the latest retained run
with that task ID. Older tasks without project identity cannot be reliably backfilled.


## Clean up local history

Preview older archived entries for this workspace with
`yt history prune --days 90`. Add `--apply` to remove those summaries.
This keeps active tasks, task folders and the separate metric and evaluation
logs. There is no automatic expiration.
