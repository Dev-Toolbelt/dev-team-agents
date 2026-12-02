# A Worktree Branch Leaves After Its Worktree

**Origin:** devteam git cleanup review (ADR-0084) | 2026-12-01
**Tags:** git worktree remove, checked_out, keeps_branch, linked branch, branch deletion, git cleanup, apply order, linked worktree

> A branch checked out in a linked worktree cannot be deleted while that worktree exists. Cleanup removes the worktrees first, deletes the linked branch only when its worktree went in the same apply, and computes `keeps_branch` after both lists are built.

---

## What it is
`devteam git cleanup` offers a merged, idle, clean linked worktree together with its branch. The branch row carries `branches[].worktree`, the path of that worktree, or `null`.

## How it works
| Step | Action |
|------|--------|
| 1 | Plan the worktrees and the branches. A checked-out branch is deferred, not skipped, until both lists exist |
| 2 | Apply removes the worktrees first |
| 3 | A linked branch is deleted only when its worktree was removed in the same apply. Otherwise it is skipped with `checked_out` |
| 4 | `keeps_branch` is `branch not in plan.branches`, computed after both lists are built. It is `false` when the worktree's branch is offered |

Source: ADR-0084, third-round amendment.

## Gotchas
- Before the fix, the branch loop skipped every checked-out branch before worktrees were planned. So `keeps_branch` was always true, and a preview that said the branch stays was wrong for linked branches.
- Deleting the branch first fails. Git refuses to delete a branch that a worktree has checked out.
- A failed worktree removal keeps its branch. The branch is skipped with `checked_out`, which is not an error.
- Do not reorder the apply. Deleting the branch before its worktree reproduces the bug.

## References
- ADR-0084 `docs/development/adrs/0084-devteam-git-cleanup-removes-stale-branches-and-worktrees-after-a-preview-and-an-explicit-confirmation.md` (third-round amendment)
- `scripts/lib/devteam/git_cleanup.py`
- `docs/wiki/git/worktree-remove-deletes-ignored-files-and-runs-filters.md`
