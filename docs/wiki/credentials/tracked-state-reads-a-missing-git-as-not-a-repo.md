# A missing git binary reads as "not a repository"

**Origin:** Credentials starter file on bind, sync, update and doctor (ADR-0077) | 2026-11-29
**Tags:** tracked_state, credentials.local.json, credentials_local, _starter_git_state, not-a-repo, git rev-parse, git not installed, fail closed, ADR-0077, starter credentials

> `tracked_state()` returns `"not-a-repo"` both for a directory outside any repository and for a machine without a git binary, so a gate that must fail closed needs its own `.git` ancestor check.

---

## What it is
`credentials_local.tracked_state(project_root)` reports whether `credentials.local.json` is tracked, untracked, or outside a repository. The starter file must never be created where git could later commit it, so creation asks this question first.

## How it works
1. `git rev-parse --is-inside-work-tree` runs in the main root.
2. Exit `128` (not a repository) and exit `-1` (git not installed, from `FileNotFoundError`) both map to `not-a-repo`.
3. Only an exit `1` from `git ls-files --error-unmatch` means `untracked`; any other failure is `unknown`.

## Gotchas
- `not-a-repo` is fail-open for creation. A machine without git, or a repository git refuses to open, looks identical to a plain folder, so the starter would be written into a tree that may commit it.
- `_starter_git_state()` closes the gap: when `tracked_state` says `not-a-repo`, any `.git` entry in the main root or its ancestors turns the answer into `unknown`, which skips creation.
- Do not "simplify" the ancestor walk into `tracked_state`. Its other callers rely on `not-a-repo` meaning "nothing to track".
- A `.git` entry is checked with `lexists`, so a `.git` file (worktrees, submodules) also counts.

## References
- `scripts/lib/devteam/credentials_local.py` — `tracked_state`, `_starter_git_state`, `ensure`
- `docs/development/adrs/0077-*.md` § 3 (fail-closed on git uncertainty)
