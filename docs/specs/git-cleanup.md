---
status: approved
touches: [backend, frontend]
depends_on: []
---

## Spec — Git cleanup of worktrees and their branches

### User Story
As a developer who works in many linked worktrees, I want `devteam git cleanup` to remove a merged worktree together with its branch and to tell me what each worktree holds, so that one confirmed pass leaves nothing behind and I can see why a worktree stays.

### Context
Retroactive spec for the third round of ADR-0084 (2026-12-01). The earlier rules (what counts as merged, the 7-day idle window, open pull request bases, the digest, the allowlisted runner) are recorded in the ADR and are not restated; the scenarios below cover only the behavior that round changed or added. Approved by the user in this session: the plan approval on 2026-12-01 and the answer "pode limpar tudo o que tiver na worktree" for ignored files.

### Links
- **PRD rules**: none — no PRD (development layout)
- **Contract**: none — the preview and apply JSON additions are listed in ADR-0084, third round
- **Flow**: none — the desktop app consumes the same JSON fields

### Acceptance Criteria

**Scenario S1: a merged idle worktree is offered with its branch**
- Given a linked worktree that is clean, idle for 7 days and whose branch is merged into the default branch
- When the preview is built
- Then the worktree and its branch are both offered, the branch names the worktree path, and the worktree is not marked as keeping its branch

**Scenario S2: apply removes the worktree first, then the branch**
- Given the worktree and branch of S1 are both selected
- When the cleanup is applied
- Then the worktree is removed, then the branch is deleted, in that order

**Scenario S3: a branch is kept while its worktree stays**
- Given a branch offered with a worktree
- When the apply selects the branch but not the worktree, or the worktree removal fails
- Then the branch is reported skipped as `checked_out` and stays

**Scenario S4: other checkouts keep a branch checked out**
- Given a branch checked out in the main checkout, or in a worktree that is not offered
- When the preview is built
- Then the branch is skipped as `checked_out`

**Scenario S5: ignored files do not block a worktree**
- Given an idle clean worktree holding git-ignored files such as `.env`, logs or keys
- When the preview is built and applied
- Then the worktree is offered, up to 10 ignored paths and their count are listed, and the apply removes the worktree with them

**Scenario S6: uncommitted changes still block**
- Given a worktree with staged, unstaged, untracked or conflicted changes, whether or not it also holds ignored files
- When the preview is built
- Then it is skipped as `dirty`

**Scenario S7: every linked worktree has a status**
- Given a repository with linked worktrees in any state
- When the preview is built
- Then each linked worktree appears in `worktree_status` with its branch, whether it is `merged`, `pr_merged` or neither, whether it is eligible, and, when it is not, the reason and detail it was skipped with

**Scenario S8: a changed branch-to-worktree link or ignored-file state makes a preview stale**
- Given a preview taken before the link between a branch and its worktree changed, or before an ignored file appeared in an offered worktree
- When its digest is applied
- Then the apply is refused as `preview_stale`

**Scenario S9: the teardown rules change which candidates S1 to S8 apply to**
- Given the candidate rules of [teardown.md](teardown.md) § A (ADR-0125): no idle wait after a merged pull request at the same SHA, protected branches and the worktrees that have one checked out, worktrees in use, and `after_stack`
- When a preview is built
- Then those rules apply on top of the scenarios above, and a branch in S1 to S4 is one whose name is not protected

Their acceptance criteria are T1 to T8 and T18 in that spec and are not restated here.

### Out of Scope
- Removing a worktree with uncommitted changes, or with `--force`
- Deleting a branch that has unmerged work

### Dependencies
- **Depends on**: none
- **Blocks**: none

### Amendment Log
- 2026-12-25 | S9 | added, pointing at `teardown.md` § A (ADR-0125) | teardown changes which branches and worktrees cleanup may offer
