# Merge into main when main is not checked out anywhere

**Origin:** CI release gate work on `ci/faster-release`, when `main` was not checked out in any worktree | 2026-11-30
**Tags:** git worktree add, merge --ff-only, main not checked out, worktree remove, fast-forward, default branch, linked worktree, merge into main, git fetch refspec, branch -D

> A branch cannot be merged into `main` in place when no checkout holds `main`. Add a temporary worktree on `main`, fast-forward it to the branch, then remove the worktree. Do not switch the working checkout to `main`.

---

## What it is

Git refuses to check out a branch that another worktree already holds. When the main checkout is on another branch and no worktree is on `main`, a merge needs a place to happen. A temporary worktree on `main` provides it.

## How it works

```bash
git worktree add <dir> main
git -C <dir> merge --ff-only <branch>
git worktree remove <dir>
```

- `--ff-only` makes the merge fail instead of creating a merge commit when `main` has diverged. A failure means the branch must be rebased first.
- The removal drops only the temporary worktree. The branch and `main` keep their commits.
- Run the `git -C` form from the branch's own worktree. Do not change the directory of a session that holds other work.

**Second route, with no temporary worktree:** `git fetch . <branch>:main` moves the `main` ref to the branch. It is fast-forward only, and git refuses it when `main` is checked out in any worktree. Check with `git worktree list` first. It never touches another session's working tree, index or stash.

## Gotchas

- `git worktree add <dir> main` fails if `main` is checked out anywhere, including the main checkout. Check `git worktree list` first.
- A merge done this way moves `main` without a push. Push separately, and only when the user asks.
- Use `worktree remove`, not `rm -rf`, so git drops its record of the worktree.
- `git branch -d` refuses a branch that `main` already contains, because it compares against HEAD, not `main`. Verify with `git merge-base --is-ancestor <branch> main`, then delete with `git branch -D <branch>`.

## References

- `docs/wiki/git/worktree-session-lives-in-the-main-checkout.md` — session file location in linked worktrees
- `docs/wiki/git/worktree-exclude-scope.md` — what a linked worktree reads for excludes
