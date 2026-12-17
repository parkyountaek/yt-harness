# Installation and migration

[Home](../README.md) · [All guides](README.md)

## Platform support

| Platform | Packages | Sub-sessions |
|---|---|---|
| macOS | Homebrew | Yes: `sandbox-exec` |
| Linux, WSL2 | apt or dnf | Yes: bubblewrap (sandbox cases verified in a container; Claude and Codex not yet run on Linux) |
| Windows | winget or Scoop | No: setup and commits work. Run sub-sessions inside WSL2 |

Linux and Windows have not been verified on real machines yet. On Linux the
sandbox builds the filesystem view instead of denying paths: `/` read-only, `$HOME`,
`/home`, `/tmp`, `/run` as empty tmpfs, and only the task folder, yt-core, the
harness, and the runtime dirs mounted back; escape programs are covered with
`/dev/null`, and the PID namespace and terminal session are separate. Abstract
unix sockets are not isolated (that would need a network namespace).

## Install

Follow the [quick start](../README.md#quick-start) to clone the project,
check dependencies and install the plugins.

## What setup changes

`yt-setup` is safe to rerun. It:

1. Installs missing tools from `yt-core/deps.json` with the OS package manager.
   Each tool has a minimum version. Required: python3, git, gh, tmux, gitleaks,
   and the sandbox backend. Claude and Codex use their official installers.
2. Enables the repo git hooks (`core.hooksPath = .githooks`).
3. Creates `~/yt-local/` and records the checkout path.
4. Links yt-core for Claude (`CLAUDE_CODE_PLUGIN_DIRS`). For Codex it adds the
   marketplace, installs yt-core enabled, and installs every harness disabled.
5. Links the commands into `~/.local/bin`.
6. Checks that the Claude and Codex global setup match (see [runtime parity](architecture.md#global-setup-on-each-runtime)).

The local layer defaults to `~/yt-local/`; set `YT_LOCAL` to move it
(`YT_WORK` moves `~/yt-work/` the same way).

It warns when tools have not been upgraded for 7 days. `--upgrade` reruns the
repo guard tests afterwards, so a gitleaks update that changes behaviour is
caught before the next commit.

## Verify the installation

Run the [quick start](../README.md#quick-start) from the checkout. If your shell
cannot find `yt` after setup, add `~/.local/bin` to `PATH` or use `yt-core/bin/yt`.
Restart your interactive runtime to load the new plugin settings. Run
`yt-doctor` and [check for drift](updating.md#troubleshooting) before starting a task.

## Moving to another machine

The repository carries the skeleton; the local layer moves by hand, never through
GitHub.

```sh
yt-export [~/yt-local-export.tar.gz] [--data]   # on the old machine
yt-import <archive> --dry-run                   # on the new machine: show the merge
yt-import <archive>                             # merge, backing up what changes
yt-core/bin/yt-setup && yt-doctor
```

The archive holds `config.json` (without `repo`), `routes.json`, `active.json`, the mods
theme, and the blocked lists; `--data` adds `metrics`, `evals`, and `events`. The session list,
runner state, and task folders stay behind. Home paths are written as `~/...`.
Import merges: routes by task kind and vaults by name take the archive's value,
local entries stay, and list and record lines are added once. The whole archive is
refused if it holds an unexpected file or fails its checksums. It holds your blocked
terms, so it is written with mode 600, never inside the repository; delete it after
the import.
