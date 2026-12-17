# Updates and troubleshooting

[Home](../README.md) · [All guides](README.md)

## Choose what to update

Run these commands from the checkout. Start with `git status --short`,
`yt status` and `yt-doctor`. Finish active tasks and save local changes first.

| Goal | Command | Effect |
|---|---|---|
| Check setup | `yt-core/bin/yt-setup --check` | Report missing dependencies and configuration drift |
| Update the checkout | `yt-update` | Pull fast-forward changes, run checks and refresh setup when HEAD changes |
| Include repository guard tests | `yt-update --full` | Add the slower guard suite when an update arrives |
| Refresh plugins from the current checkout | `yt-core/bin/yt-setup` | Relink Claude and reinstall Codex plugin copies |
| Upgrade managed dependencies | `yt-core/bin/yt-setup --upgrade` | Upgrade applicable installed packages from [deps.json](../yt-core/deps.json) and run post-upgrade checks |
| Verify the result | `yt-doctor` and `yt harness list` | Check health and installed harness versions |

Claude loads harnesses from the checkout. Codex uses installed copies.
After editing a harness, run `yt-core/bin/yt-build`, review the generated
diff, and rerun setup. Start a fresh session to pick up plugin changes.

Update Claude Code and Codex CLI through the installer or package manager
you used for each one. Check `claude --version` and `codex --version` before
and after. Third-party marketplace plugins follow their own update process.

## Optional scheduling

Cloning the repository and running setup do not install a scheduler.
Keep schedules, logs and machine-specific paths outside Git. A local
scheduler such as macOS `launchd` can use this example policy.

| When | Action |
|---|---|
| Daily, 05:00 local time | Check for active tasks and local edits. Defer if busy. Check CLI versions, run `yt-update`, verify plugins and run `yt-doctor`. |
| Weekly, Sunday | Run the [test suites](contributing.md#tests) even if the checkout has no new commits. |
| After a failure | Save the failed step and notify the operator before retrying. |

Use a trusted upstream and the intended branch. Set the scheduler's working
directory and `PATH` explicitly. Prevent overlapping runs. Keep model-backed
tests opt-in because they use real accounts and task directories.

## Troubleshooting

- **No tests ran after an update.** Both update modes exit early when HEAD
  is unchanged. Run `python3 tests/contract/run.py` for a standalone check.
- **Codex shows an old copy.** Run `yt-core/bin/yt-setup`, then `yt harness list`.
  A matching version alone cannot detect every local file edit.
- **Startup reports drift.** Check `yt-core/bin/yt-setup --check` and compare
  [global runtime settings](architecture.md#global-setup-on-each-runtime).
- **An update failed.** After a new commit fails checks or setup, `yt-update`
  attempts to restore the prior commit and rerun setup. Inspect `git status`,
  `git log -1` and `yt-doctor` before retrying. CLI and system package upgrades
  are outside this rollback.
