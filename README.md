# yt-harness

yt-harness is an open-source toolkit for running AI coding tasks in isolated
sessions with Claude Code or Codex CLI. It gives both runtimes the same work
order, sandbox rules and result checks. You can use either runtime on its own.

Choose a harness to investigate files, change code in a private Git clone,
work with a knowledge vault or propose a skill improvement. Follow the task
from your terminal, answer questions and review the result before merging.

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

Created and maintained by [@parkyountaek](https://github.com/parkyountaek)
with development assistance from [OpenAI Codex](https://github.com/codex)
and Claude Code (Anthropic).

See [contributor roles and credits](docs/contributors.md) or
[learn how to contribute](docs/contributing.md).

## License

[MIT](LICENSE)
