# ADR-0043: Hook launcher refuses hooks from a nested checkout outside the project repository

**Date:** 2026-10-20  
**Status:** Accepted  
**Deciders:** dev-team-agents maintainers  
**Applies to:** `scripts/lib/devteam/hooks.py`, `scripts/install.sh`, `scripts/lib/codex_hooks_merge.py`, `opencode/plugin/dev-team-agents.ts`  
**Relates to:** [ADR-0026](0026-on-windows-shell-scripts-run-only-under-an-absolute-git-bash-with-a-resolved-python.md) (how hook commands are shaped on Windows)

## Context

A provider runs a hook command in the session's current directory, and a Claude Code session keeps the directory a Bash call `cd`-ed into. To keep hooks working there, the registered command walks up from that directory to the nearest `.dev-team-agents/scripts/hooks` (or `core-dir` pointer) and runs the dispatcher it finds. That walk deliberately accepts a match below the opened project: a monorepo sub-project with its own install, or a worktree with its own hooks.

The same walk also accepts a cloned repository or an installed package that ships its own `.dev-team-agents/`. After an agent `cd`s into one, the next tool call runs that checkout's hooks — code nobody reviewed, with the user's rights, outside the permission system — in place of the project's own hooks, the credential guard included. A planted `core-dir` pointer can send the same `exec bash` to any path. Found by the task-board audit of 2026-10-20 (S2).

## Decision

1. **A match must be the opened project, one of its ancestors, or a work tree the project's own `.git` vouches for.** Below `$CLAUDE_PROJECT_DIR` the nested directory's git dir must be the project's (and then its toplevel must be the project's toplevel), or one of the project's `worktrees/<name>` admin dirs whose `gitdir` back-link names that very work tree. Asking the nested directory alone is not enough: a planted `.git` gitfile (`gitdir: ../../.git`) makes the nested git report the project's repository. Inside the vouched work tree, a git-ignored directory other than its root (`node_modules/<pkg>`) is refused. A match outside the project (a directory added with `/add-dir`, or a symlink inside the project pointing out of it) is refused too. Anything else — another repository, no repository, git failing — is refused. The git calls run in one subshell with `GIT_DIR`, `GIT_COMMON_DIR`, `GIT_WORK_TREE` and `GIT_INDEX_FILE` unset, so an inherited override cannot vouch for a clone.
2. **A refused match falls back to the opened project** and prints one line to stderr. The project's own hooks keep running; the nested ones never do.
3. **The check runs only in the nested case**, inside the registered command itself, because the dispatcher it would otherwise call is the untrusted code. The common path (a match at or above the opened project) costs nothing extra.
4. **Strict on workspaces.** A folder that is not a git work tree, opened above several repositories that each have an install, no longer runs those nested installs' hooks. Open the project itself, or install at the workspace.
5. **Per provider.** Claude carries the guard (`hooks.py` `NESTED_GUARD`, mirrored byte for byte by `scripts/install.sh` `_HOOK_TEMPLATE`). Codex does not: each `exec_command` is its own process, so the hook directory never follows a `cd`. opencode does not walk: its plugin spawns hooks with the project directory as `cwd`. `tests/test_hook_project_root.py` `NESTED_GUARD` keeps this decision per provider in `ALL_PROVIDERS`.

## Consequences

### Positive
- Entering an untrusted checkout no longer runs its hooks, nor drops the project's credential guard.
- Existing installs pick the guard up on the next `devteam sync` (`hooks.wire` rewrites our command in place) or, for a v2 install, on the next `update.sh`/`install.sh`, which now also rewrites an earlier root-walk command of ours (a user's wrapper around it is kept).

### Negative
- A git submodule carrying its own install is refused: its repository is not the project's.
- A non-git workspace with nested installs loses those installs' hooks (decision 4).
- The nested case adds about four `git` forks per hook call.

### Neutral
- Remaining exposure, by design: an untracked, non-ignored directory inside the project's work tree (an archive extracted into `dl/pkg/`) is part of the work tree and keeps its hooks; so does any match when `$CLAUDE_PROJECT_DIR` is unset.
- Codex's exemption rests on each `exec_command` running as its own process; it is not pinned by a test.
- `case` patterns in the guard open with `(`: macOS `/bin/bash` 3.2 cannot parse a bare `pat)` inside `$(…)`.
- Codex and opencode launchers are unchanged; a provider whose hook directory can follow the agent must add the guard and flip its entry in the test map.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Accept a nested match only if the store's registry lists it | The store path is platform-specific and a planted pointer names its own fake store; the trusted store would have to be resolved inside a one-line shell command |
| Stop walking below `$CLAUDE_PROJECT_DIR` entirely | Breaks monorepo sub-projects and worktrees with their own hooks, both supported and tested |
| Allow nested installs when the opened folder is not a git repository | Leaves the hole open in exactly that setup |
| Compare `--show-toplevel` instead of the common dir | A worktree of the same repository has its own toplevel and would be refused |

## Amendment (2026-12-05): a linked worktree loads the main checkout's hook scripts

### What changed

After the walk and the nested guard (decision 1) accept a directory, the launcher checks whether it is a **linked worktree** (its `.git` is a file). If so, it resolves the main checkout as the parent of `git rev-parse --git-common-dir` and loads the hook **script** from the main checkout's `.dev-team-agents`, when that checkout has `.dev-team-agents/scripts/hooks` or a `.dev-team-agents/core-dir` pointer. The hook still **runs in the walked directory** (the worktree): only the script path, and the `core-dir` self-heal, come from the main checkout. The `${CLAUDE_PROJECT_DIR}` fallback gets the same swap.

The swap holds only when the target is the same repository: `git -C <main> rev-parse --absolute-git-dir` must equal the worktree's git common dir. Both paths are compared as physical paths (`pwd -P`), so a symlinked checkout or common dir does not pass by spelling alone. Every git call runs with `GIT_DIR`, `GIT_COMMON_DIR`, `GIT_WORK_TREE` and `GIT_INDEX_FILE` unset. On any failure (git missing or failing, a `cd` that does not succeed, a repository mismatch, a main checkout without hooks) the launcher keeps the walked directory's own hooks.

| Provider | Where |
|----------|-------|
| Claude Code | `hooks.py` `ROOT_WALK`, mirrored by `scripts/install.sh` `_HOOK_TEMPLATE` |
| Codex | `codex_hooks_merge.py` `ROOT_WALK`, same text (Codex can be started inside a worktree) |
| opencode | The plugin resolves the main checkout from its `directory` (a found one and a miss are both cached for 30 s and then asked again) and uses it only for the hooks directory and the `core-dir` self-heal; the spawn keeps `cwd: directory` |

When the swap target holds only the `core-dir` pointer, the wrapper passes it to `self-heal.sh` as the second argument, so `devteam sync` binds the main checkout and the dispatcher then runs from it in the worktree as its working directory. Before, the self-heal took the worktree for the sync target and bound it.

The swap runs only after the guard, so it adds no trust: the main checkout is the one the worktree's own common git dir names, the repository check confirms it, and a directory the guard refused never reaches the swap.

### Why the cwd stays in the worktree

A first version also `cd`-ed into the main checkout. That made every hook that reads its own tree read the wrong one: the staged-secret guard scanned the main checkout's index, the ADR scope and gap checks and the reuse lint judged the main checkout's diff, and session-summary detection looked at the wrong working tree. Hook code resolves machine-local state to the main checkout on its own already, so only the script needs to come from there.

### Why

A `vendored` bind commits `.dev-team-agents/`, so every worktree carries its own copy of the hooks, frozen at the commit its branch was cut from. In a live session, after a `cd` into `.worktrees/feat/app-run-center`, that copy predated the autopilot hooks. The consent hook, typed arming and the PermissionRequest deny did nothing, and `devteam autopilot start` refused `not_armed` four times with no visible cause. Machine-local state (run records, armings, warn-once markers) already resolves to the main checkout, so the hook scripts that write it now come from the main checkout too.

### Consequences

- A hook edited inside a worktree does not run in that worktree while the main checkout has hooks. Test it from the main checkout, or call the dispatcher directly.
- A hook sees the worktree as its cwd, so `git` calls, diffs and the secret scan act on the tree the session works in.
- Existing installs get the new command on the next `devteam sync` or `devteam bind` (v2: the next `update.sh` or `install.sh`).
- A main checkout without hooks, or one that is not the same repository, leaves a worktree's own hooks in charge, as before.
- This repository's contributor entries in `.claude/settings.json` (the four `scripts/hooks/<script>.sh` launchers) are outside the swap: they walk to the nearest `scripts/hooks/<script>` beside `scripts/lib/devteam`, so a contributor's hook edit inside a worktree does run there. They carry a nested guard of their own: the walked directory is accepted only when it is `$CLAUDE_PROJECT_DIR` or a linked worktree that shares the project's git common dir; anything else falls back to `$CLAUDE_PROJECT_DIR`.
