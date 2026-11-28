# Auto-update ran the v2 installer over a bind

**Origin:** six bound projects lost `project.json` and gained a vendored v2 tree between 2026-11-24 and 2026-11-27 | 2026-11-27
**Tags:** auto-update, auto_update, install.sh, session-start, update-check, project.json deleted, bound project, v2 install over bind, devteam upgrade, docs_layout

> The hook on a user's machine is the installed core's, but the `install.sh` it runs is the latest release's, so a fix for this path has to live in `install.sh`.

---

## What it is

`session-start.sh` checks for a newer release once per interval. With `auto_update` on it called
`uc_perform_auto_update`, which downloads the release's `install.sh` and runs it. In a v3-bound
project that replaced `.dev-team-agents/` with a vendored tree: `project.json` deleted, store
pointers gone, a v2 `user-data/` created. The same hook serves Claude Code, opencode and Codex.

## How it works

1. The check is skipped while the core is at least as new as the latest release, so the fault
   stayed hidden until v2.50.0 moved ahead of a core at 2.49.1.
2. A freshly bound project has no `last_update_check`, so its first new session runs the check.
3. Two guards now stop it (ADR-0071): `install.sh` exits 2 when `.dev-team-agents/project.json`
   exists, before any download; `uc_perform_auto_update` returns 1 before sourcing the fetch library.

## Gotchas

- **How to recognise a hit project:** `git status` shows ` D .dev-team-agents/project.json`, the
  machine-local `notifications.jsonl` in the store has an `update.applied` record, and
  `.dev-team-agents/` holds real `agents/`, `skills/` and `scripts/` directories whose mtime is the
  release tag's commit time (tar keeps it).
- A hit project has no `project.json`, so both guards read it as v2. Recovery is two commands
  (ADR-0072). `devteam migrate --apply` restores the committed `project.json` (`docs_layout` and
  `context_paths` included) when its id is the registered one, sends the v2 tree and the archive's
  stray dot entries to quarantine and redoes the bind. The project is then on layout 1.
- Sessions after the hit wrote their session summary to the v2 `user-data/`, not to the store, so
  both sides hold memory. `devteam upgrade --apply` merges them and returns the project to layout
  2; `project.json` then equals the committed file again.
- A project recovered before ADR-0072 has `layout: 1` and no `docs_layout` in the working tree
  while `git show HEAD:.dev-team-agents/project.json` still has both. `migrate` will not run a
  second time there (no v2 tree left), so restore the key by hand and quarantine the dot entries.
- A guard only in the hook protects nobody who has not updated yet. Cores in the field keep their
  old hook and fetch whatever `install.sh` the latest tag has.
- A downloaded `install.sh` runs as `bash "$(mktemp)"`, so "the directory this script is in" is the
  shared temp directory. It sources a sibling `lib/*.sh` only when the directory, `lib/` and the file
  are owned by the user and not group- or world-writable.
- `"$dir"/*` does not match dot entries. The installer's root allowlist skipped them for that reason;
  it now also iterates `.[!.]*` and `..?*`.
- `git check-attr export-ignore` answers `set` for a directory pattern only when the path is given
  with its trailing slash (`.dev-team-agents/`); files below it report `unspecified` even though
  `git archive` skips them.

## References

- `docs/development/adrs/0071-the-v2-installer-never-runs-in-a-bound-project-and-hook-auto-update-is-notify-only-there.md`
- `scripts/install.sh` (first block), `scripts/hooks/lib/update-check.sh` (`uc_perform_auto_update`)
- `tests/test_bound_project_update_guard.py`
- `docs/development/adrs/0072-upgrade-merges-a-project-s-memory-into-a-store-that-already-holds-some.md`
- `scripts/lib/devteam/upgrade.py` (`_merge_rule`), `scripts/lib/devteam/project.py` (`committed_identity`)
