# Plan — CLI installers activate a newer bundled framework

**Status:** In progress. Approved 2026-12-18 by the user; runs in a worktree cut from `main`.
ADR: [ADR-0121](adrs/0121-cli-installers-activate-a-newer-bundled-framework-and-sync-reports-every-remedy.md).

## Context

A Windows user upgraded the desktop app and the CLI installer to 2.58.0, yet `devteam version`
still reported `current: 2.56.0` with 2.57.0 and 2.58.0 installed. This is designed behavior
(ADR-0028 §1), not an install failure:

- `scripts/lib/devteam/versions.py` `install_from_tree` activates only when `make_current` is truthy
  or nothing is active yet.
- `packaging/windows-cli/postinstall.py` `store_install` calls `store install --from payload` without
  `--activate`; its `hint_current` message lands in the collapsed NSIS log.
- `scripts/install-cli.sh` follows the same never-move policy on macOS and Linux.
- Plain-text `devteam version` does not print the CLI version, so the gap is invisible.

Workaround on an affected machine: `devteam store use <version>`, then `devteam sync --all`.

## Decisions

| # | Decision |
|---|---|
| D1 | An installer that brings a version newer than the active one activates it and re-syncs projects. It never downgrades |
| D2 | D1 applies to silent installs too (winget, `/S`) |
| D3 | The `devteam store use` hint stays only for the case where the active version is newer than the bundled one |
| D4 | `devteam doctor` does not change |
| D5 | `devteam sync --all` keeps each failing project's remedy hint and prints it (scope addition, approved 2026-12-18). Real case: a v2 copy of `.claude/skills/sprint-orchestration` raised `bind._v2_copy_error`, and its "Run `devteam migrate`" hint was dropped |

## Steps

| # | Step | Agent | Files | Par. | Depends on |
|---|---|---|---|---|---|
| 1 | ADR-0121, superseding the "current is never moved" clause of ADR-0028 §1, plus a pointer note in ADR-0028 | software-architect | `docs/development/adrs/` | — | — |
| 2 | `store install --activate-if-newer`; `cli:` line and hint in plain-text `devteam version`; `bind.sync_all` adds `hint` (the refusal's hint or `null`) to every `problems` entry and to the emitter warning, and plain-text `sync --all` and `update` list each failing project with its error and hint | backend-developer | `scripts/lib/devteam/versions.py`, `scripts/lib/devteam/cli.py`, `scripts/lib/devteam/bind.py` | A | 1 |
| 3 | Both installers pass the flag and run `sync --all` only after an activation; a failed sync warns and does not fail the install | devops-specialist | `packaging/windows-cli/postinstall.py`, `scripts/install-cli.sh` | B | 2 |
| 4 | Tests: activates a newer version, including an already installed one; keeps a newer or pre-release active version; syncs only after activation; re-points binds for every provider in `ALL_PROVIDERS`; `sync --all` problem entries carry `hint` (set and `null`) and the plain text prints it; the `--json` contract pin for `sync --all` includes `hint` | backend-test-specialist | `tests/` | B | 2 |
| 5 | CHANGELOG, `CLAUDE-md/user-data.md`, and both READMEs where they describe the post-install state | technical-writer | docs | B | 2 |
| 6 | Scoped review: `code-reviewer`, `security-specialist`, `software-architect`; then lints and scoped tests | main session | diff minus baseline | — | 3, 4, 5 |

`store install --activate-if-newer` does not raise the "already installed" conflict for an installed
version, and activates it when it sorts above `current` (`versions.sort_key`). The `--json` output
only gains fields (`installed_now`, `activated`), so it is additive under ADR-0014.

## Acceptance criteria

1. With an older active version, running either installer leaves the bundled version active and
   bound, unpinned projects synced.
2. With a newer active version, the installer changes nothing about `current` and says how to switch.
3. Re-running an installer for an already installed, newer, inactive version activates it.
4. A sync failure does not fail the installation and says how to retry.
5. Pinned projects are not moved.
6. When a project fails to sync with a refusal that carries a hint (for example `bind._v2_copy_error`),
   `devteam sync --all` and `devteam update` print that project's error and hint in plain text, and
   their `--json` `problems` entry carries `hint`; an entry whose refusal has no hint carries
   `hint: null`.

## Provider parity

The store change is shared and `sync --all` re-renders binds for claude, opencode and codex. No
provider is excluded.

## Out of scope

The desktop app's update banner and `devteam doctor`.
