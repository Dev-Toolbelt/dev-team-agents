# An enclosing repository claims a machine-local run folder

**Origin:** standalone tool runs (ADR-0092) | 2026-12-05
**Tags:** GIT_CEILING_DIRECTORIES, git_ceiling, child_env, enclosing repository, run folder, machine-local, versioned home, nested repo, headless, ADR-0092

> A run folder inside a versioned home folder is found by that home's repository. Set `GIT_CEILING_DIRECTORIES` for the engine's git calls and separately for the provider child process, because `child_env` filters the environment.

---

## What it is

Standalone tool runs keep their run folders under the machine-local store. That store can sit inside a folder that is itself a git repository, for example a home directory under version control. Any git command run inside a run folder walks up and finds the enclosing repository.

## How it works

1. `git_ceiling(root)` in `scripts/lib/devteam/workflow.py` returns the run folder's parent as the ceiling, for a workspace run only.
2. The engine's own git calls get the ceiling through `_ceiling`, which sets the process-wide variable for the duration of a workspace run.
3. `scripts/lib/devteam/headless.py` sets `GIT_CEILING_DIRECTORIES` on the provider child process after `child_env(entry)` builds its environment.

## Gotchas

- Set the ceiling for both the engine's git calls and the provider child process. Setting it for one leaves the other able to find the enclosing repository.
- `child_env` keeps only allowlisted variables. A ceiling set in the parent environment never reaches the child, so it must be added to the child's env explicitly.
- The ceiling is process-global. Two workspace runs in one process would see each other's value, so one run per process is the rule.
- The ceiling is the run folder's parent, not the run folder itself. A git repository created inside the run folder still works.

## References

- ADR-0092 (standalone tool runs)
- `scripts/lib/devteam/workflow.py` § `git_ceiling`, `_ceiling`
- `scripts/lib/devteam/headless.py` § `_git_ceiling`, `child_env`
- `docs/wiki/store/run-folder-identity-is-rewritable.md`
