# A Clean Merge-Tree Does Not Prove a Moved Range Is Independent

**Origin:** splitting feat/autopilot-overnight-runs by moving 16 commits to fix/vendored-only-skill-paths | 2026-12-03
**Tags:** git merge-tree, moved commit range, split branch, cherry-pick, cross-branch test, backup ref, reset --hard, textual conflict, independent commits

> Read this first: `git merge-tree` reports textual conflicts only. A test inside the moved range can still assert a line that a commit left on the source branch introduced.

---

## What it is
Splitting a branch means moving a range of commits to a new branch and dropping them from the source. A clean merge-tree shows the range applies, not that its tests still hold without the commits that stayed behind.

## How it works
1. Cherry-pick the range onto the new base. `git merge-tree` and the cherry-pick report no conflict.
2. Run the moved range's own tests on the new base. Do this before the range is dropped from the source.
3. If a test fails, find the commit that introduced the asserted line. If it stayed on the source branch, move the test to the branch that owns that line.
4. Keep a backup ref of the source tip before any `git reset --hard`.

## Gotchas
- A test in the moved range checked a routing loop line in `checks-list.md`. That line came from commits that stayed on the source branch, so the moved test failed on the new base with no textual conflict to warn of.
- Textual cleanness says nothing about test dependencies. Only running the tests answers that.
- Create the backup ref first (`git branch backup/<name> <tip>`). A reset without one has no easy recovery path.

## References
- `docs/wiki/git/adr-numbers-collide-across-concurrent-branches.md` (renumbering an ADR during a split)
