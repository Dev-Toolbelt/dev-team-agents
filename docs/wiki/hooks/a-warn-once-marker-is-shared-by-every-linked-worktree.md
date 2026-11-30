# A Warn-Once Marker Is Shared by Every Linked Worktree

**Origin:** Stop hook ADR scope warning repeating on every reply, hooks/warn-once-per-worktree | 2026-11-30
**Tags:** warn-once, devteam_warn_once, marker, worktree, linked worktree, state dir, Stop hook, signature, --shared, ADR scope warning

> A warn-once marker in the machine-local state dir is shared by every linked worktree of a repository. Two trees that reach Stop overwrite each other's signature, so the warning repeats. Key the marker per worktree; a warning that does not depend on the tree must pass `--shared`.

---

## What it is

Stop sub-scripts warn once per signature through `devteam_warn_once <marker-basename> <signature> [--shared]` in `scripts/hooks/lib/warn-once.sh`. The marker records the last signature. A matching signature stays quiet. A different one warns again.

The state dir belongs to the main checkout, so every linked worktree of the same repository reads and writes the same file under the same name.

## How it works

1. A Stop sub-script computes a signature of what it found, for example the ADR paths a session touched.
2. `devteam_warn_once` reads the marker and compares it with the signature.
3. Equal: return 1, stay silent. Different: write the new signature and return 0, warn.
4. In a linked worktree, `_devteam_warn_once_marker` appends `.<hash>` to the name. The hash is `git hash-object` of the worktree toplevel, cut to 12 characters. The main checkout keeps the bare name.
5. With `--shared`, no suffix is added. One marker serves the main checkout and all its worktrees.

## Gotchas

- **Two trees, one marker.** Tree A writes signature A. Tree B reaches Stop and writes signature B. Tree A's next Stop sees B, differs, and warns again. Each tree keeps overwriting the other, so the warning repeats on every reply.
- **The bare name is the main checkout only.** Any new warn-once call inside a linked worktree gets the suffix automatically. Do not build the marker path by hand.
- **A tree-independent warning opts into `--shared`.** Example: the gitleaks-missing hint in `03b-staged-secret-guard.sh`. Its signature does not depend on the tree, so a per-worktree marker would only repeat it across trees.
- **Without a usable marker the hook warns.** No state dir, or a symlinked marker, returns 0 from the gate. The hook then warns on every Stop rather than going silent.

## References

- `scripts/hooks/lib/warn-once.sh`, `scripts/hooks/stop/03e-adr-gap-check.sh`, `scripts/hooks/stop/03c-reuse-lint.sh`
- `tests/test_adr_scope_check.py` (per-worktree and shared marker cases)
- `CLAUDE-md/hooks.md`, Stop sub-script conventions
