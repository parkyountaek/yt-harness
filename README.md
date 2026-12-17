# yt-harness

Run a task in an isolated Claude Code or Codex CLI session. Give it a brief
and selected files, answer questions while it runs, then inspect the result
or review a Git branch before bringing changes back.

[Quick start](#quick-start) · [Harnesses](docs/harnesses.md) · [Updates](docs/updating.md) · [All guides](docs/README.md) · [Contributing](docs/contributing.md)

```text
Your session       →  Task folder              →  Your review
write a brief         run Claude or Codex        inspect result.md
choose a harness      pause for questions        review proposed commits
```

## Quick start

Use macOS or Linux (including WSL2) with Python 3.9+, Git and an
authenticated Claude Code or Codex CLI. See [platform support](docs/installation.md#platform-support)
for sandbox requirements and verification limits.

```sh
git clone https://github.com/parkyountaek/yt-harness.git
cd yt-harness
yt-core/bin/yt-setup --check
```

Review the report first. Setup can install dependencies, configure Git hooks,
register plugins and link commands. See [what setup changes](docs/installation.md#what-setup-changes).

```sh
yt-core/bin/yt-setup
export PATH="$HOME/.local/bin:$PATH"
yt-doctor
```

Only have access to one runtime? Run `yt runtime codex` or `yt runtime claude`
to restrict harness launches. [Separate reviews](docs/commands.md#runtime-access-and-review)
are off by default and can use a fresh session on the same runtime.

## Run a first task

Try a read-only investigation with a synthetic file. This example uses a
real model and may consume your plan allowance. Replace `codex` with `claude`
to use Claude Code. Run the commands in the same shell.

```sh
task="read-$(date +%s)"
input="${YT_WORK:-$HOME/yt-work}/$task/in"
mkdir -p "$input"
printf 'Hello world\nsecond line\n' > "$input/sample.txt"
cat > "$input/BRIEF.md" <<'EOF'
Read in/sample.txt. Write exactly two lines to out/result.md.
On line one write "title: " followed by the first line of the file.
On line two write "lines: " followed by the total line count.
EOF
yt-spawn "$task" yt-ops --runtime codex --deadline 30m
yt status
```

When the state is `done`, run `yt collect "$task"`. The expected content of
`out/result.md` is

```text
title: Hello world
lines: 2
```

If the state is `waiting-human`, run `yt attach "$task"` to answer.
See the [command reference](docs/commands.md) for other states and runners.

## Choose the next task

| Goal | Guide |
|---|---|
| Work on a private clone and review commits | [yt-code](docs/harnesses.md#code-changes) |
| Capture notes or answer from a vault | [yt-wiki](docs/harnesses.md#knowledge-vault) |
| Find failures and propose skill changes | [yt-improve](docs/harnesses.md#improvement-proposals) |

## What stays local

By default, `~/yt-work/` holds task files and `~/yt-local/` holds machine
settings, routes and records. The selected runtime can send task content to
its model provider. Use only inputs you can share with that provider.
Read [architecture and isolation](docs/architecture.md) before granting access
to repositories or vaults.

Setup leaves scheduling to the operator. See [updates and troubleshooting](docs/updating.md)
for plugin refresh, optional periodic checks and recovery.

## Contributors

- **parkyountaek**: owner. Design, decisions, and review of every change before it is pushed.
- **Claude Code** (Anthropic): implementation, tests, and documentation, as co-author of the commits.
- **Codex** (OpenAI): independent reviews, the runtime-equivalence runs, and the rule hardening in yt-guard.

## License

[MIT](LICENSE)
