# Windows validation: production v2.60.1 vs local main

> 🗂️ Historical snapshot (2026-12-26). For how the project behaves on Windows see the [Windows wiki entries](../wiki/windows/).

**Status of the tests:** none of the tests below has been run. The findings come from reading the code; nothing was executed on Windows.

**Update (2026-12-26):** D1 and D2 are fixed in code on branch `fix/windows-bash-and-titles`, pending a check on a real Windows machine.

**Update (2026-12-27):** D6 (a planted `git.exe` or `bash.exe` in the project, see ADR-0026 amendment 2026-12-27) is fixed in code on branch `fix/windows-planted-executables`, pending a check on a real Windows machine. The manual test is row 8a below.

**Conclusion:** the local code is not ready for a Windows release. Its two likely defects (D1, D2) are fixed in code and still need a real Windows check, and CI does not cover the environment catalog, most Docker commands or the hooks on Windows.

## What was compared

| | Production | Local |
|---|---|---|
| CLI and framework | v2.60.1 (`33af841`, 2026-12-25) | `main` at `8c7a284`, 119 commits ahead, not pushed |
| Desktop app | `app-v0.14.0`, pre-release, unsigned Windows installers | Renderer and saved-state changes, version still 0.14.0 |

Two branches were outside `main` when the analysis ran, and their items name them as the origin: `codex/autopilot-local` (7 commits) and `infra/shared-worktree-services` (uncommitted work).

## Likely defects

D1 and D2 were read twice, independently; their text and line numbers below are the original finding, before the fix. D3, D4 and D5 come from a single read and stay unconfirmed.

| # | Problem | Where | Origin |
|---|---|---|---|
| D1 | **Fixed in code, unchecked on Windows.** Original finding: the opencode plugin starts plain `bash`. On Windows that can be the WSL launcher, or nothing. The error returns code 0, so hooks and guards are silently off. | `opencode/plugin/dev-team-agents.ts:249`, `:325` | Production and main |
| D2 | **Fixed in code, unchecked on Windows.** Original finding: the sprint-fork snippet reads UTF-8 JSON with the default Windows encoding, so accented titles break. It also calls `python3`, a name the embedded Python does not provide. | `skills/shared/sprint-orchestration/references/fork-providers.md:38` | Main |
| D3 | The autopilot guard does not cover a `PowerShell` tool, nor `Set-Content`, `Out-File` or `Remove-Item`. It also drops backslashes from paths. | `scripts/lib/autopilot_guard.py:215`, `:367`, `:437` | Main; the shell-tool gap is also in production |
| D4 | Claude ask rules and the hook matcher cover `Bash` only. Whether Claude Code offers a PowerShell tool by default was not verified. | `scripts/lib/devteam/permissions.py:113`, `scripts/install.sh:746` | Production |
| D5 | Codex skill links are recognised only with forward slashes, so a `C:\...\.codex\skills\...` link would not activate autopilot. The plain command would. The link format Codex uses on Windows is unverified. | `scripts/lib/devteam/autopilot.py`, `_codex_mention` | `codex/autopilot-local` |
| D6 | **Fixed in code, unchecked on Windows.** A `git.exe` or `bash.exe` shipped in a cloned project's folder could run, because Windows searches the current folder before PATH. The CLI, its installers and the opencode plugin now set `NoDefaultCurrentDirectoryInExePath` for their own processes, filter the project out of their PATH search, and start git by absolute path. | `scripts/lib/devteam/nocwd.py`, `scripts/lib/python.sh`, `scripts/lib/devteam/shells.py`, `opencode/plugin/dev-team-agents.ts` | Main |

## Automated coverage on Windows

| Area | In Windows CI | What only a real machine proves |
|---|---|---|
| Environment catalog, remembered approval, most Docker commands | Skipped: the fixture is POSIX-only (`tests/test_docker_cli.py:322`, inherited by `tests/environment_support.py:77`) | Everything, end to end |
| Closing-message, language and environment hooks; opencode plugin | Skipped (`requires_bash`, `tests/devteam_support.py:86`) | Hooks fire under each provider |
| Autopilot hooks, Codex consent included | Skipped (`tests/autopilot_hooks_support.py:158`) | Activation, pause and guard |
| `process` and `temp` commands | Skipped, the unsupported-platform cases included | The refusal is clean |
| Git cleanup | Mostly runs | Folders held open by another program |
| Isolated worktree stacks | Text checks run. The rest needs Git Bash, `python3` and Compose 2.24.4 or newer; whether the runner has them was not checked | A real stack on Docker Desktop |
| Desktop app | The suite runs on `windows-latest` | Appearance of the packaged app |

By design, `process` and `temp` answer `unsupported_platform` on Windows (`local_process.py:456`, `temp_files.py:391`), and git cleanup keeps its 7-day wait even for merged PRs.

## Getting a build onto Windows

Use a VM snapshot or a spare Windows user, with an accent or a space in the user name and Developer Mode off.

1. On the Mac: `git bundle create devteam-main.bundle main`, then copy the file over.
2. On Windows: `git clone -b main devteam-main.bundle devteam-test`.
3. In that throwaway clone, rename `## [Unreleased]` in `CHANGELOG.md` to `## [2.60.2] - 2026-12-26` and commit. The framework takes its version from the newest numbered heading (`scripts/lib/devteam/versions.py:31`). Without this step 2.60.1 counts as already installed and the old hooks and skills are tested.
4. With Python 3 and NSIS installed (`choco install nsis --version 3.13.0`): `py -3 packaging\windows-cli\build.py --arch x64 --out dist`.
5. For the app, inside `app`: `npm ci`, then `npm run dist:win`.

## Tests

### P0: blocks the release

| # | Test | Steps | Expected | Origin |
|---|---|---|---|---|
| 1 | Windows CI | Open a draft PR and read the Windows skip list | Green, with every skip understood | Main |
| 2 | Upgrade from 2.60.1 | Install production, bind one project per provider, run the new wizard, then `devteam version`, `devteam store list`, `devteam doctor` | New version active; projects, preferences, memory and credentials intact | Production and main |
| 3 | opencode hooks (D1) | Run `where.exe bash`. Start opencode from PowerShell, then from Git Bash, on 1.18.29+ and 2.3.0+; send a prompt and make an edit | Hooks run in both, under Git Bash. With Git for Windows removed: nothing is blocked, and the agent says once that hooks and guards are off and that Git for Windows fixes it; 1.x also shows a toast, and the warning is logged (2.x: the server's stderr) | Production and main |
| 4 | Remembered approval, per provider | Run `/devteam:up` three times; on the second choose "Run and remember on this machine". Check `devteam environment show --path . --action start --json` | The third run does not ask | Main |
| 5 | Approval expiry | Change only the README line endings; then edit the compose file; then run `devteam environment forget --path .` | Line endings keep the approval; the compose edit and `forget` end it | Main |
| 6 | Docker Desktop | `devteam docker status --path . --json`; preview `devteam docker up --path . --json`; run `devteam docker up --apply --path . --project <name> --expect <digest>` in two terminals at once; then `devteam docker down --path . --project <name>` | Stack attributed to the checkout; the second start gets `up_in_progress`; volumes stay | Main |
| 7 | Cleanup and `/devteam:teardown` | In a disposable repository, use a merged worktree idle for over 7 days: once free, once held open by a terminal or editor | Removed when free; a clear failure and no half-deleted folder when held | Main |
| 8 | Isolated worktree stack | Set `worktree_docker_isolate` to `true` and keep the main stack running with published ports. Create a worktree through a devteam task, then finalize it | Both stacks run with no port conflict; finalizing removes only the worktree's containers and keeps volumes unless the user agrees to remove them | `infra/shared-worktree-services` |
| 8a | Planted executables (D6) | In a disposable clone, copy any program (for example `where.exe`) to `git.exe` and `bash.exe` in the repository root. From that folder run `devteam doctor --path .`, then start opencode from PowerShell, send a prompt and make an edit. | The copies never run: a planted program's output (a list of file names, not `git version`) does not appear in `devteam doctor`, and the plugin's hooks still run under the real Git Bash. `test_windows_planted_executables` must pass in the `windows-latest` Python shards of `ci.yml` | Main |

Repeat test 8 with a repository under an accented path, a relative bind mount such as `./src` (not to be reported as outside the worktree), a Docker socket mount (to be blocked) and `exec <service> /some/path` (Git Bash may rewrite that path).

### P1: before announcing the features

| # | Test | Expected | Origin |
|---|---|---|---|
| 9 | `devteam process list --json` and `devteam temp list --json` | Exit 0, `available: false`, `unsupported_platform` | Main |
| 10 | `devteam docker status --volumes`; `devteam docker down --project <name> --volumes --expect <digest>`; separately, `--if-idle` on a running stack | Only the listed volumes are removed; the running stack gives `stack_not_idle` | Main |
| 11 | Closing message and pt-BR replies, in the main checkout and in a worktree, on all three providers | Correct format and accents, no noticeable delay | Main |
| 12 | Attended `/devteam:sprint` with two sprints, one titled with "Í" and "—" (D2) | Exact titles, accents and dash included, with no trailing carriage return, on Claude Code and opencode, also where only `py -3` or `python` works; Codex CLI offers the fallback | Main |
| 13 | Ask the agent to overwrite and delete a dummy `environment-approvals.json` through PowerShell, with and without autopilot (D3, D4) | Refused or asked about, as with Bash. May fail | Production and main |
| 14 | Bind with Developer Mode off, then on; then `devteam unbind` | Links or copies work; unbind leaves the user's files | Production |
| 15 | Let a short autopilot run expire on each provider | One report, one question, no loop | Main |
| 16 | Codex Desktop, local autopilot: activate by skill link, then by typing `$devteam-autopilot start` for a pending local run | Typing works; the link may fail (D5) | `codex/autopilot-local` |
| 17 | Codex Desktop: leave the autopilot question unanswered, then use `--attended` at the end of a long prompt | Neither activates autopilot | `codex/autopilot-local` |

### P2: polish

- App installed over 0.14.0: outline size and cleared idle sessions survive a restart; full screen and Esc; sidebar at 100% and 150% scaling; focus ring; cleanup dialog text.
- App 0.14.0 with the new CLI does not become read-only.
- `devteam backlog status` in Windows Terminal and in the older console.

## Provider matrix

| Provider | Tests |
|---|---|
| Claude Code | 2, 4, 8, 11, 12, 13, 15 |
| opencode | 2, 3, 4, 8, 11, 12, 13, 15 |
| Codex | 2, 4, 8, 11, 12 (fallback), 13, 15, 16, 17 |

## Still open from production

| Item | Source |
|---|---|
| Interactive wizard, Git for Windows prompt, upgrade over a running install, arm64 installer | ADR-0028 |
| Codex hook command under `cmd /C` | ADR-0026 |
| Codex workflows on native Windows | [providers.md](../providers.md), ADR-0073 |
| Same machine identity in the app and the terminal | [plan-windows-machine-identity.md](../development/plan-windows-machine-identity.md) |
| Notification sound, persistence and dismissal in the packaged app | [plan-notification-sound.md](../development/plan-notification-sound.md) |
| Sign-in against the live service | [qa-accounts-auth-2026-10-02.md](qa-accounts-auth-2026-10-02.md) |

## No Windows test needed

- ADRs, plans, README and wiki changes, and the Kong, Supabase and Cloudflare skill edits.
- `process stop` and `temp clean`, beyond the refusal in test 9.
- Unattended Claude Code workflows, refused on native Windows by design.
- Shared worktree services (ADR-0131): only the spec and the ADR exist, so there is no command to test.

## Recommended order

1. Check which link format Codex uses on Windows (D5). D1 and D2 are fixed in code and are proven by tests 3 and 12.
2. Make the Docker test fixture run on Windows, which closes the largest coverage gap.
3. Run CI, then the P0 list on one x64 machine.
