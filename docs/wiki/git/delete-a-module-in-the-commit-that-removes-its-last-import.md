# Delete a Module in the Commit That Removes Its Last Import

**Origin:** app/board-canvas-ux-polish branch, a canvas positions module deleted in a commit ordered before its importers were cleaned up | 2026-12-05
**Tags:** git bisect, intermediate commit, type-check, deleted module, last import, commit order, commit split, broken history

> Read this first: a commit that deletes a module while a later commit still imports it leaves every commit in between failing the type-check. Delete the module in the same commit that removes its last import.

---

## What it is

A branch is split into ordered commits. Each commit should build and type-check on its own, so `git bisect` can land on any of them.

## How it works

1. Commit 1 deletes `canvasPositions.ts`.
2. Commit 2 removes the last import of `canvasPositions.ts`.
3. At commit 1 the importers still reference a missing module. The type-check fails.
4. `git bisect` that lands on commit 1 reports a false failure.

The fix is to move the deletion to the commit that removes the last importer.

## Gotchas

- Check the order before committing a deletion: `git grep -n "<module name>"` at the target commit must return nothing.
- Run the type-check at each commit when a split touches shared modules, for example with `git rebase -x "npm run typecheck"` in a scratch branch.
- A deletion that lands in an unrelated commit is also a sweep. Apply the explicit-pathspec rule from `docs/wiki/git/parallel-agents-share-the-index-of-a-linked-worktree.md`.

## References

- `docs/wiki/git/a-clean-merge-tree-does-not-prove-a-moved-range-is-independent.md`
