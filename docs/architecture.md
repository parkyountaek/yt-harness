# Architecture and isolation

[Home](../README.md) · [All guides](README.md)

## How it works

```
 coordinator session (Claude or Codex, with the yt-core plugin)
   │  1. decides: do it directly / use a subagent / spawn a sub-session
   │  2. yt-spawn <task-id> <harness> --runtime claude|codex
   ▼
 ~/yt-work/<task-id>/          task folder
   in/       inputs (read-only to the session)
   out/      session cwd: result.md, status.json
   tmp/      per-task TMPDIR
   TASK.md   work order, identical for every runtime
   │
   │  3. runtime starts inside the shared sandbox, in a tmux session
   ▼
 sub-session (harness plugin enabled for this run only)
   │  4. reports state only through yt-status:
   │       running → waiting-human → running → done | failed
   ▼
 human / coordinator
      5. yt status                 see every task, its state and deadline
      6. yt attach <id>            answer a question, type directly
      7. yt stop / yt resume <id>  pause and continue, same runtime session
```

- **States.** `running`, `waiting-human`, `done`, `failed` come from the session.
  `stale` is set by `yt status` when the deadline passes. `done` and `failed`
  are final. `done` requires `out/result.md`.
- **Trust boundary.** The task folder and the deadline come from the
  coordinator's registry (`~/yt-local/data/sessions.json`), never from
  `status.json`, which the session can write.
- **Concurrency.** At most 3 sub-sessions run at once. Spawn and resume exit
  with code 2 when the limit is reached.

## Layout

| Path | Role |
|---|---|
| `yt-core/` | Shared core plugin: `bin/` commands, `lib/ytlib/`, the coordinator skill, `deps.json` |
| `yt-core/lib/ytlib/platform/` | One module per OS: package install and upgrade, sandbox backend |
| `yt-core/lib/ytlib/runners/` | Runner adapters: `tmux` (default), `headless`, `orca` |
| `yt-code/` | Code changes in a private Git clone |
| `yt-improve/` | Skill change proposals |
| `yt-ops/` | First harness: read-only investigation |
| `yt-wiki/` | Knowledge vault harness: capture notes, answer from them |
| `templates/harness.yaml` | Starting point for a new harness |
| `.githooks/` | Repo guard (pre-commit and pre-push) |
| `tests/` | Repo guard, sandbox, and instruction-length tests |
| `.claude-plugin/`, `.agents/plugins/` | Marketplaces for Claude and Codex (generated) |

The coordinator loads **yt-core**. It provides the commands and the coordinator
skill. **A harness** (such as `yt-ops`) is a plugin with a `harness.yaml`
(purpose, sandbox read/write paths, default deadline) and its own skills. It is
loaded only inside the sub-session that uses it: Claude gets `--plugin-dir`,
Codex has it installed disabled and enabled per run.

Each plugin carries both `.claude-plugin/plugin.json` and
`.codex-plugin/plugin.json` and shares one `skills/` folder.

Machine-specific data lives outside the repo, in `~/yt-local/`: `config.json`,
`routes.json`, `blocked-terms.txt`, `blocked-paths.txt`, and `data/`
(registry, events, locks).

## Sandbox (macOS)

Both runtimes run under one generated `sandbox-exec` profile
(`<task>/sandbox-<runtime>.sb.generated`). Codex's own sandbox is set to
`danger-full-access` because sandboxes cannot be nested.

- **Writes** are denied except in `out/`, `tmp/`, the runtime state dirs, and
  devices. Runtime config files (settings, hooks, skills, plugins,
  `config.toml`, `AGENTS.md`) stay read-only, so a session cannot change
  how later sessions start.
- **Reads** are denied for `$HOME`, `/Users`, `/Volumes`, and the per-user
  temp area, except for the task folder, yt-core, the harness, and what the
  runtime needs. Other sessions' transcripts and history cannot be read. User-level
  skills (`~/.claude/skills`, `~/.codex/skills`, `~/.agents/skills`) are hidden from both
  runtimes, since they differ per runtime; Codex's built-in `.system` skills stay readable.
- **Escape channels** are blocked: tmux sockets, AppleEvents, and running
  `open`, `osascript`, `launchctl`, `crontab`, `at`, `screen`, `ssh`, `tmux`.
- **Local services** are unreachable: unix-socket connections are denied except
  DNS (`mDNSResponder`), `syslog`, and the task `tmp/`. That closes Docker's API,
  ssh-agent, terminal-app daemons, and editor CLIs, each of which could act
  outside the sandbox.
- **Peer sessions** are unreachable: the Claude session registry
  (`~/.claude/sessions/`) and other sessions' messaging sockets (`cc-socks/`)
  are closed, so a sub-session cannot list or message the coordinator or any
  other local session. Its own socket lives in the task `tmp/`.

Outside the profile, every sub-session also starts:

- from a clean environment (an allowlist in `launch.session_env`, plus
  `envPassthrough` in `~/yt-local/config.json`), so no coordinator token,
  socket, or terminal-app variable leaks in;
- with only its harness plugin and that plugin's hooks (see "Harness hooks"), and
  with no MCP servers or connectors (Claude:
  `--strict-mcp-config`, `ENABLE_CLAUDEAI_MCP_SERVERS=false`; Codex:
  `features.apps=false` and every configured server disabled).

Network egress is open on purpose. Sub-sessions (and their subagents) must be
able to search and fetch the web, and the runtimes' web search runs on the
model provider's side, so a host allowlist proxy would add upkeep without
closing that path. What stays closed is everything that acts outside the
sandbox: local service sockets, peer sessions, escape programs, MCP connectors.

## Global setup on each runtime

Each runtime also loads its own user-level setup into every sub-session:
`~/.claude/CLAUDE.md` (and `~/.claude/rules/`) for Claude, and
`~/.codex/AGENTS.md` (or `AGENTS.override.md`) for Codex. Harness sessions isolate user hooks and plugins as described below. If the two sides
differ, the runtimes stop behaving the same, so yt-harness checks them
(`ytlib/parity.py`) and never edits them:

- the instruction text must be identical on both sides;
- the same plugins must be enabled globally (normally only `yt-core`);
- no runtime-only instruction settings (Codex `developer_instructions`, Claude `outputStyle`).

User-level hooks are not compared: no sub-session runs them (see "Harness hooks"),
so hooks that other tools install (e.g. a terminal app) never run there.

## Harness hooks and skills (sub-sessions)

A sub-session loads exactly one plugin, its harness: the procedure skills in
`skills/` and the hooks in `hooks/hooks.json`. `yt-build` generates the same hooks
for every harness, and Claude and Codex read the same file:

| Event | Command | What it does |
|---|---|---|
| SessionStart (startup, resume, clear, compact) | `yt-hook session-start` | Puts the work order path, the current state, and the harness skill names in context; after a reset it says to re-read `TASK.md` and `out/status.json`. |
| PreToolUse | `yt-guard` | The same guard as the human's sessions. |
| Stop | `yt-hook stop` | Refuses to end while the task is still `running` (exit 2 with the next step). After two refusals without a status change it lets go, and the panel shows the run as ended. |

The hooks run inside the sandbox and do nothing outside a sub-session (`$YT_CORE`
unset). The human's own hooks and plugins stay out: Claude skips
`~/.claude/settings.json` (`--setting-sources project,local`; `model`, `apiKeyHelper`,
and `env` without the plugin dirs are carried over through `--settings`); Codex runs
with `--dangerously-bypass-hook-trust`, every user hook turned off by its
`hooks.state` key, and every plugin but the harness turned off. Cases are in
`tests/hooks/run.py`.

In the human's own sessions, `yt-core` adds a UserPromptSubmit hook (`yt-hook
prompt`): when a task newly needs the human (a question, a result to collect, a
late or ended run), the next prompt gets one line about it, so Codex hears what the
Claude mods show. Each need is told once across this hook, `yt watch`, and the
work-alerts mod. `"hookHints": false` in `~/yt-local/config.json` turns it off.

`yt-setup --check` reports drift. `yt-spawn` and `yt resume` refuse to start
until it is fixed. The check is skipped when only one runtime is installed.

Inside a task, the work order says how the two layers combine. User-level
instructions still apply. Where they conflict with the work order, the work
order wins. `result.md` is written in the language of the brief.

## yt-guard (all sessions)

`yt-core` carries a PreToolUse hook (`hooks/hooks.json` → `bin/yt-guard`) that both
runtimes run before every tool call in normal and coordinator sessions. It blocks
infra writes, interactive database clients, reading secret files, and irreversible
remote git; rules are in `ytlib/guard.py`, cases in `tests/guard/run.py`.

- It only blocks (exit 2 with a reason). It never answers "allow", so existing
  user-level hooks and permission prompts behave exactly as before; if any hook
  blocks, the call is blocked.
- It never edits `~/.claude/settings.json` or `~/.codex/hooks.json`.
- The human lifts a category for one session with `YT_GUARD_ALLOW=infra,secrets`
  set before starting it. No file can turn the guard off, so an agent cannot either.
  Blocks are logged as metadata only (category, tool).
- Unreadable hook input or an internal error blocks (secrets fail closed); other
  parse failures let the command through.
- It is a best-effort guard on visible commands, not a sandbox: computed file
  names, shell aliases and functions, and arbitrary programs are out of its reach.
- Codex asks once to trust the plugin hook; `yt-doctor` notes it until then.
- Sub-sessions use the harness hooks and shared sandbox. User hooks stay off.
