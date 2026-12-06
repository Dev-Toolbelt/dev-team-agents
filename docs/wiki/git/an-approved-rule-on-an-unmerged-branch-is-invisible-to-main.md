# An Approved Rule on an Unmerged Branch Is Invisible to Main

**Origin:** layout preview gate left unmerged across sessions 11 to 15 | 2026-12-05
**Tags:** unmerged branch, approved rule, plan status, feature branch, merge state, autopilot branch, branch drift, no-merged, rule not live, canonical rule

> Read this first: a canonical rule reaches a session only after its branch merges into the branch that session runs on. A plan marked "Approved" with its work done can still be absent from `main`.

---

## What it is
A rule (a skill section, a gate, a command pointer) can be approved and implemented on a feature branch. Sessions on `main` load `main`, so they never see the rule until the branch lands.

## How it works
1. The plan is approved and its status line reads `Approved`.
2. The work is implemented on `feat/<name>`, often as an autopilot run.
3. Nothing merges the branch. Sessions on `main` load the old skills and commands.
4. To check whether a rule is live on the base branch:

| Check | Command | Reads as |
|-------|---------|----------|
| Section present on base | `git grep -n "<section name>" main -- skills commands` | No hit means the rule is not live on `main` |
| Unmerged branches | `git branch --no-merged main` | A branch listed here holds work `main` lacks |
| Commits waiting | `git log --oneline main..<branch>` | Empty output means the branch adds nothing |
| Live worktrees | `git worktree list` | A worktree keeps its branch alive after the run ends |

5. Merge or rebase the branch, then repeat the grep on `main` after the merge.

## Gotchas
- An `Approved` plan status says nothing about merge state. Judge the rule by the base branch, not by the plan.
- An autopilot or feature branch left unmerged after its run looks done. Its work is real, but no other session loads it.
- A long-lived branch drifts. Its rebase conflicts grow with every commit it waits on, and ADR numbers collide with branches that merged first (see [ADR numbers collide across concurrent branches](adr-numbers-collide-across-concurrent-branches.md)).
- Check the ADR number against every linked worktree before a rebase, not only against the branch tips.

## References
- `skills/shared/docs-sync/SKILL.md` § Document Lifecycle (plan Status line and its evidence)
- `docs/development/adrs/0096-layout-changes-are-previewed-before-implementation-through-a-runtime-capability.md` (ADR-0096)
- `skills/shared/worktree/SKILL.md`
