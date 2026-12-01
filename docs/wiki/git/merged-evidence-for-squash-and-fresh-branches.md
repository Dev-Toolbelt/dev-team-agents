# Merged Evidence for Squash-Merged and Fresh Branches

**Origin:** devteam git cleanup review (ADR-0084) | 2026-12-01
**Tags:** squash merge, ancestry merged, merged branch, open_pr_base, open_prs_unavailable, activity_unknown, idle window, stale branch, git cleanup

> Git ancestry does not see a squash-merged branch, and it does see a branch that was just created at the default tip. Cleanup must not treat either as merged work without PR evidence and an idle window.

---

## What it is
`devteam git cleanup` decides whether a local branch is merged. Two signals exist: git ancestry (`git merge-base --is-ancestor`) and PR evidence from the GitHub integration. Neither is sufficient alone.

## How it works
PR evidence counts only when all three hold:

| Condition | Why |
|-----------|-----|
| The PR is merged | An open or closed PR is not merged work |
| Its head sha equals the branch tip | Later commits on the branch were not part of the merge |
| Its base is the default branch | A PR merged into a stacked or release branch is not merged into main |

Ancestry-merged branches then pass through guards:

| Guard | Reason | Result |
|-------|--------|--------|
| 7-day idle window, read from reflog or ref mtime | A branch created at the default tip is an ancestor of it and looks merged | Kept as `activity_unknown` when the time cannot be read, or kept as too recent |
| Branch is the base of an open PR | Deleting it breaks that PR | Kept, reason `open_pr_base` |
| Open-PR list cannot be read | Cannot prove the branch is not a base | Ancestry-merged branches kept, reason `open_prs_unavailable` |

## Gotchas
- A squash-merged branch never becomes an ancestor of main. Only the PR record shows it merged.
- A branch with no PR and no ancestry signal is kept. Absence of evidence is not evidence of merge.
- Failing to read the PR list is not a reason to fall back to ancestry alone. It is a reason to keep.

## References
- ADR-0084 `docs/development/adrs/0084-devteam-git-cleanup-removes-stale-branches-and-worktrees-after-a-preview-and-an-explicit-confirmation.md`
- `scripts/lib/devteam/git_cleanup.py`
- Related: `docs/wiki/git/merge-into-main-when-main-is-not-checked-out.md`
