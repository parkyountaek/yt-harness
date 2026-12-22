# Contributing to yt-harness

[Home](../README.md) · [All guides](README.md)

Read [AGENTS.md](../AGENTS.md) before editing. Keep project content in English.
Use a small synthetic example when reporting a problem. Include the runtime,
OS, harness version, expected result, observed result and checks you ran.
Keep task content, tokens, private paths and local configuration out of reports.

## Before opening a pull request

1. Work on a branch. Check `git config core.hooksPath` prints `.githooks`.
2. Edit the neutral sources. Run `yt-core/bin/yt-build` after changing a plugin
   source and include all generated changes. Keep each instruction file under 200 lines.
3. Run `yt-core/bin/yt-build --check`, `python3 tests/contract/run.py` and
   the suites covering your change. Use `git diff --check` before committing.
4. Explain the behavior change, tests, and any differences between runtimes.
   Update the relevant guide and link it from the [index](README.md).

## Repo guard

The repository holds the shared skeleton only. The hooks reject a commit or push when:

- a path is not in `allowlist.txt`, or is listed in `~/yt-local/blocked-paths.txt`;
- the file name is sensitive (`.env`, keys, credentials and similar);
- gitleaks finds a secret (built-in patterns are the fallback);
- the content has a personal home path or a term from `~/yt-local/blocked-terms.txt`;
- the author or committer email is not a GitHub noreply address.

Merges, file type changes, and new branches are checked too. Review the diff
yourself before every push.

## Adding a harness

`yt harness new <name> "<purpose>"` does steps 1 to 3; by hand:

1. Copy `templates/harness.yaml` into `<name>/harness.yaml` and set `id: <name>`.
   Set `purpose` and `description`.
2. Add `skills/<name>/SKILL.md`, then run `yt-core/bin/yt-build`. It generates both plugin
   manifests and both marketplace entries. Never edit those JSON files by hand;
   the pre-commit hook rejects them when they drift from the sources.
   Build and launch share checks for schema, metadata, runtime names,
   sandbox placeholders, and deadlines. The build also checks each skill file
   and verifies that evaluation scripts exist inside the harness directory.
   Keep `experimental: true` while the runtime list is empty.
3. Add the folder to `allowlist.txt`.
4. Rerun `yt-core/bin/yt-setup` so Codex installs it.

## Tests

Run `yt verify` for a concise local regression report or `yt verify --full`
to include repository guard tests. See [output budgets](commands.md#output-budgets-and-verification)
for how to keep verbose logs outside the model context.

The default contract suite uses a fake runner. The optional `--live` run
uses one model call workflow per allowed runtime in a fresh task folder.
Check [runtime access](commands.md#runtime-access-and-review) before running it.
A single-runtime run checks the expected output. With both enabled the suite
also compares results across runtimes.

```sh
tests/repo-guard/run.sh      # repo guard accept/reject cases
python3 tests/sandbox/run.py # sandbox allow/deny cases for both runtimes (macOS; Linux via linux.py)
python3 tests/hooks/run.py           # runtime hook behavior
python3 tests/wiki/run.py            # vault workflows
python3 tests/lab/run.py             # roadmap frameworks: improve, eval, candidates, cards, panel
python3 tests/transfer/run.py        # yt-export / yt-import: packing, merging, rejection
tests/mods/run.sh                    # interface mods: their own tests and plugin validate
python3 tests/setup/run.py           # yt-setup's Codex status line step: sets, leaves, refuses
python3 tests/repo/run.py            # repo and worktree: the clone, tamper checks, yt bring, its sandbox
python3 tests/metrics/run.py         # same session as Claude and Codex logs -> same metrics
python3 tests/guard/run.py           # yt-guard decisions, Claude- and Codex-shaped events
python3 tests/contract/run.py         # same scenarios on Claude and Codex, fake runner, no model
python3 tests/contract/run.py --live  # plus one real task on both runtimes (model calls)
tests/instructions/run.py    # instruction files stay under 200 lines
```
