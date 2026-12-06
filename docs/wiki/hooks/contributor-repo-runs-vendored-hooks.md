# A hook edit in this repo does not run until the vendored copy is synced

**Origin:** /devteam:learn consolidation, execution trace work (ADR-0041) | 2026-10-19 (contributor launchers and worktree swap: 2026-12-05)
**Tags:** hook, vendored hooks, .dev-team-agents/scripts/hooks, scripts/hooks, settings.json, contributor launcher, worktree, trace, self-heal, sync

> In this repository, editing a hook under `scripts/hooks/` changes nothing for the wrapper entries until that code is synced into `.dev-team-agents/scripts/hooks/`, the copy those entries execute.

---

## What it is

This repository is its own installed project. `.claude/settings.json` wires each hook one of two ways, and both forms exist side by side for some events.

## How it works

| Hook event | Entry | Runs |
|------------|-------|------|
| PostToolUse, PostToolUseFailure | wrapper | `.dev-team-agents/scripts/hooks/post-tool-use.sh` (vendored) |
| PreToolUse | contributor launcher | `scripts/hooks/pre-tool-use.sh` (source tree) |
| PreToolUse | wrapper | `.dev-team-agents/scripts/hooks/pre-tool-use.sh` (vendored) |
| PreCompact | contributor launcher and wrapper | source tree, then vendored |
| SessionStart, Stop | contributor launcher | `scripts/hooks/<name>.sh` (source tree) |

- **Wrapper** (`ROOT_WALK` from `scripts/lib/devteam/hooks.py`): walks up to the nearest `.dev-team-agents/scripts/hooks` or `core-dir`. From a linked worktree it then loads the hook script from the main checkout's copy when the main checkout has one and is the same repository, and runs it with the worktree as cwd (ADR-0043 amendment of 2026-12-05). With a `core-dir` pointer and no `scripts/hooks`, it runs `self-heal.sh` against the store's current version.
- **Contributor launcher**: `env -u BASH_ENV -u ENV bash -c '…'` walks up from `$PWD`, then `pwd -P`, to the nearest directory holding both `scripts/hooks/<script>` and `scripts/lib/devteam`, falls back to `$CLAUDE_PROJECT_DIR`, and `exec`s the script there. It does no main-checkout swap. A nested guard accepts the walked directory only when it is `$CLAUDE_PROJECT_DIR` or a linked worktree sharing the project's git common dir; a clone or any other repository below the project falls back to `$CLAUDE_PROJECT_DIR`.

## Gotchas

- An edit to `scripts/hooks/post-tool-use*` has no effect on the running session. The vendored copy keeps the old code until it is synced.
- Contributor launchers pick up source-tree edits at once; wrapper entries do not. Two edits to the same hook family can therefore take effect at different times.
- Inside a worktree of this repository the two forms split: a contributor launcher runs the worktree's own `scripts/hooks/`, while a wrapper (after `devteam sync` writes the new command) runs the main checkout's vendored copy, in the worktree's directory. A hook edit tested from a worktree only reaches the launcher entries.
- Before 2026-12-05 the contributor entries were plain relative paths (`scripts/hooks/stop.sh`). After a `cd` into a subdirectory they failed with exit 127, as a non-blocking error nobody saw (`a-relative-hook-command-breaks-after-cd.md`).
- During the execution trace work, the vendored `.dev-team-agents/scripts/hooks/post-tool-use/01-task-board.sh` had no trace code. The PreToolUse entry from the source tree still recorded each span at spawn, but the vendored post-tool-use never delivered the agent's result. Stop then settled those spans as `interrupted`.

## References

- `.claude/settings.json` (the wiring), `tests/test_contributor_settings.py`
- `CLAUDE-md/hooks.md` § Hook Commands Run From the Project Root
- Check: `grep -n '"command"' .claude/settings.json`, then `diff -r scripts/hooks .dev-team-agents/scripts/hooks`
