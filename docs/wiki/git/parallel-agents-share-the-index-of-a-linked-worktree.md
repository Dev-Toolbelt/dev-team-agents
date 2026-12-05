# Parallel Agents Share the Index of a Linked Worktree

**Origin:** app/board-canvas-ux-polish sprint, parallel coding agents in one linked worktree; a canvas file deletion landed in a CLI commit (0d69134) | 2026-12-05
**Tags:** git index, linked worktree, parallel agents, shared staging area, git commit pathspec, staged files, concurrent agents, git add pathspec

> Read this first: a linked worktree has one index. When agents run in parallel there, a `git commit` without a pathspec commits whatever another agent staged. Commit with explicit pathspecs, or run the commits serially.

---

## What it is

Parallel agents that share one linked worktree also share its staging area. Each agent believes its own files are the only ones staged. The index is not per agent.

## How it works

1. Agent A runs `git add -- a.ts`. The file is now staged in the shared index.
2. Agent B runs `git add -- b.ts` and then `git commit -m "..."` with no pathspec.
3. The commit contains `a.ts` and `b.ts`. Agent A's commit then finds nothing to commit, or commits a later partial state.

The same happens to deletions. A deleted file that another agent staged lands in the wrong commit.

## Gotchas

- `git commit` without a pathspec commits everything staged, including files this agent never touched.
- Commit with `git commit -m "..." -- <path> ...`. This commits only the listed paths and ignores other staged entries.
- When agents share a worktree, either give each agent a pathspec for every add and commit, or run the commit steps one after another.
- Check each commit with `git show --stat <hash>` before moving on. A file outside the agent's plan means a sweep happened.
- The same failure occurs in a shared main checkout. See `docs/wiki/git/dirty-tree-preflight-sweeps-other-sessions.md`.

## References

- `docs/wiki/git/dirty-tree-preflight-sweeps-other-sessions.md`
- `docs/wiki/git/a-clean-merge-tree-does-not-prove-a-moved-range-is-independent.md`
