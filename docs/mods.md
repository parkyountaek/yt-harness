# Claude interface mods

[Home](../README.md) · [All guides](README.md)

`mods/` holds three Claude Code mods (function-hook plugins) for the human's own
sessions. They change what the human sees, not what a sub-session does.

| Mod | What it does | Commands |
|---|---|---|
| `token-usage` | One line above the input: context use, 5-hour and 7-day limits, model and effort; one row per running subagent, click to open its transcript | `/token-usage`, `/token-usage theme` |
| `work-alerts` | Popup, sound, and macOS notification when a long turn ends, a check fails, a subagent finishes, or a limit is near | `/alerts`, `/task-alert` |
| `compact-handoff` | A task-progress line, and a handoff note so work continues after compaction | `/work`, `/handoff` |

All three also show yt-harness sub-sessions, read from `yt panel --json` (every
15 seconds for the band and alerts, once at compaction for the note):

- `token-usage`: a row `🧩 yt 1 waiting · 1 to collect · 2 running`; pressing it
  lists the tasks, needs first, each with the yt command that deals with it.
- `work-alerts`: a popup and sound when a task asks a question, finishes, passes
  its deadline, or ends without reporting. Each need is told once across all open
  sessions and `yt watch` (`~/yt-local/data/alerted.json`).
- `compact-handoff`: the handoff note lists the tasks, so a compacted coordinator
  still collects and evaluates them.

Each has a "yt-harness tasks" switch in `/config`. The mods only show and alert:
starting, answering, and collecting stay `yt` commands, which Codex sessions use the
same way (the `panel` skill gives Codex the same overview as text).

For Codex, or any terminal, `yt watch` shows the same tasks live and posts a desktop
notice (`osascript` on macOS, `notify-send` on Linux) when one needs you; it shares
the told file with `work-alerts`, so running both never tells a need twice. Codex's
own status line covers context and limits. `yt-setup` sets it in
`~/.codex/config.toml` while the line is unset or still Codex's default (a line you
chose with `/statusline` is left alone; `"codexStatusLine": false` in
`~/yt-local/config.json` turns this off):

```toml
[tui]
status_line = ["model-with-reasoning", "context-used", "five-hour-limit", "weekly-limit", "task-progress"]
```

`yt-setup` adds them to `CLAUDE_CODE_PLUGIN_DIRS` next to yt-core and points
`CLAUDE_MODS_THEME_FILE` at `~/yt-local/mods-theme.json`; `"mods": false` in
`~/yt-local/config.json` leaves them out. Settings are in `/config`.

They stay out of sub-sessions: a Claude sub-session does not load
`~/.claude/settings.json` (`--setting-sources project,local`), where the plugin
dirs that load them are set. Codex has no equivalent
interface, so the parity check leaves `mods/` out. `tests/mods/run.sh` runs each
mod's tests and `claude plugin validate`.
