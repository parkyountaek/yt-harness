# Choose a harness

[Home](../README.md) · [All guides](README.md)

| Task | Harness | Input |
|---|---|---|
| Inspect supplied files | [`yt-ops`](../README.md#run-a-first-task) | Brief and files in `in/` |
| Change code in a private clone | [`yt-code`](#code-changes) | Named repository |
| Write or query notes | [`yt-wiki`](#knowledge-vault) | Named vault |
| Propose a skill change | [`yt-improve`](#improvement-proposals) | Evaluation records and a target harness |

Merge the configuration examples into your existing `~/yt-local/config.json`.
Use a fresh task ID and prepare `in/BRIEF.md` for each manual spawn.

## Code changes

A harness that works on a repository never gets the repository itself. List the
repositories in `~/yt-local/config.json`:

```json
{ "repos": { "app": "~/projects/app" } }
```

`yt-spawn <id> yt-code --repo app` clones it with `git clone --shared` into
`<task folder>/repo`. The clone has its own refs and new objects and reads the
source's objects through alternates, so the sandbox opens `<source>/.git/objects`
read-only and nothing else of the source.

- `folderKind: repo` (read-only investigation): the clone is readable; only `out/` is writable.
- `folderKind: worktree` (code changes): the clone is writable, on branch `yt/<id>` from the
  source's HEAD. The sandbox policy names it `<repo>`. The `yt-code` harness
  commits there, never pushes, and reports the commits and checks in `result.md`.
- `yt collect <id>` lists the branch's commits and diff size; `yt bring <id>` fetches the
  branch into the source as `yt/<id>`. It never merges, checks out, or overwrites a branch.

The session can write anything in the clone, its `.git` included (config, `commondir`,
replacement refs, hooks), so yt never runs git on the clone outside the sandbox. Once
the session has stopped (collect and bring refuse while it runs), yt exports the task
branch as a git bundle by running git under the task's own sandbox profile, then
fetches that bundle as plain data into a quarantine repository it creates itself
(`<task folder>/branch.git`: bare, no user or system config, replacement refs off).
Every check, summary, and bring reads only the quarantine. The version-line rule
compares the file's bytes, so a CR cannot hide a second change in that line.
Sub-sessions run git with `GIT_CONFIG_GLOBAL=/dev/null` (the sandbox hides
`~/.gitconfig`); the human's name and email are copied into the clone's config.

Verified live on both runtimes: the same one-line change, committed on the task branch,
collected, and brought back as a branch.

## Improvement proposals

Run `yt improve` to rank target harnesses by the number of affected tasks on
the version declared in each `harness.yaml`. A task with both a failure and a human
fix counts once. The latest evaluation overrides the recorded outcome, and
tasks with only an evaluation count too. The report shows the next command
for each affected harness. It never launches a proposal itself.

`yt improve <harness> --propose` starts the `yt-improve` harness on a clone
of this checkout (`--repo yt-harness` is always known). Its brief includes historical results,
recent skill changes, and case cards for the current version.
The branch may change only that harness's `skills/` and its `version:` line.
`yt collect` lists anything else and `yt bring` refuses it. See the [proposal workflow](roadmap.md#self-improvement).

## Knowledge vault

A `folderKind: vault` harness works inside a named folder. The vaults are listed
in `~/yt-local/config.json`:

```json
{ "vaults": { "work-notes": "~/notes/work" } }
```

```sh
yt-spawn cap-001 yt-wiki --vault work-notes   # brief: what to capture
yt-spawn ask-001 yt-wiki --vault work-notes   # brief: the question
```

The sandbox can read and write the vault, the task folder, and nothing else.

Vaults differ, so both skills start with `yt-vault <vault>`, which reads the vault's
own files and prints its conventions. Precedence: the vault's rule files at its root
(`AGENTS.md`, `CLAUDE.md`, `CONVENTIONS.md`, `README.md`), then what its existing
notes do, then these defaults:

| Kind (detected by) | New notes | Metadata | Links |
|---|---|---|---|
| Obsidian (`.obsidian/`) | the folder set in Obsidian, else the root | YAML properties | `[[wikilinks]]`, or Markdown if set |
| Logseq (`logseq/config.edn`) | the pages folder from its config | `key:: value` properties | `[[Page]]`, outline blocks |
| Dendron (`dendron.yml`) | `a.b.c.md` hierarchy | YAML with id and dates | `[[a.b.c]]` |
| MkDocs (`mkdocs.yml`), Docusaurus (`docusaurus.config.*`) | under `docs_dir`, next to related pages; nav if it lists pages | YAML front matter | relative Markdown |
| Plain folder | `inbox/<date>-<slug>.md` | YAML: title, source, captured, tags | relative Markdown |

It also names the folders to search and to skip (tool folders, templates, build
output). A vault that is a git repository is never written directly: like `yt-code`,
the session gets a private clone of it, commits its notes on branch `yt/<task id>`,
`yt collect` shows the commits, and `yt bring <task id>` fetches the branch into the
vault (no merge, no checkout); you review and merge it. Remote wikis (Notion, Confluence) are not vaults: sub-sessions
have no connectors, so export one to a folder first. Cases are in `tests/wiki/run.py`.

The `capture` skill writes in the vault's own way and updates an existing note
before it adds a new one. The `ask` skill answers only from the notes and lists them as
sources. Both run `yt-mask` before they finish. `yt-mask` reports or masks secrets
(the repo guard's patterns), personal data (email, phone, resident registration and
card numbers), and the local blocked terms. It never prints the matched text.
