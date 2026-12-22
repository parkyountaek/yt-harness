<h1 align="center">yt-harness</h1>

<p align="center"><strong>One harness. Two runtimes. Continuous improvement.</strong></p>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/License-MIT-16856b"></a>
  <a href="docs/commands.md#runtime-access-and-review"><img alt="Supports Claude Code" src="https://img.shields.io/badge/Claude-Code-b55332"></a>
  <a href="docs/commands.md#runtime-access-and-review"><img alt="Supports Codex CLI" src="https://img.shields.io/badge/Codex-CLI-2764ae"></a>
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="docs/README.md">Documentation</a> ·
  <a href="docs/architecture.md">Architecture</a> ·
  <a href="docs/updating.md">Updates</a> ·
  <a href="docs/contributing.md">Contributing</a>
</p>

yt-harness is an open-source agent harness for **Claude Code or Codex CLI**.
Use either runtime on its own. Give an agent a brief, follow its progress
from your terminal and review the result before bringing changes back.

| What you can do | How it works |
|---|---|
| [Coordinate tasks](docs/commands.md#manage-a-task) | Track sessions, answer questions and resume interrupted work. |
| [Isolate changes](docs/harnesses.md#code-changes) | Run code changes in a sandboxed Git clone and inspect commits before merging. |
| [Extend the harness](docs/contributing.md#adding-a-harness) | Package skills, permissions and evaluation scripts in a plugin for both runtimes. |
| [Reduce test output](docs/commands.md#output-budgets-and-verification) | Run checks locally, keep full failure logs and compare token usage by mode. |
| [Evaluate results](docs/roadmap.md#run-evaluation) | Run report checks, record human feedback and compare tokens and turns across versions. |
| [Improve skills](docs/harnesses.md#improvement-proposals) | Find failed or corrected tasks and request a proposed skill change for human review. |
| [Request a second review](docs/commands.md#request-a-separate-review) | Use a fresh session on the same runtime or opt into cross-runtime review. Reviews are off by default. |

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

Run `yt project` inside a repository to inspect its settings and recent runs.
Use [`yt project setup`](docs/projects.md) for a guided setup. No JSON editing is required.

## Run a first task

Try a read-only investigation with a synthetic file. This example uses a
real model and may consume your plan allowance. Replace `codex` with `claude`
to use Claude Code. Run the commands in the same shell.

```sh
task="read-$(date +%Y%m%d-%H%M%S)"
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
