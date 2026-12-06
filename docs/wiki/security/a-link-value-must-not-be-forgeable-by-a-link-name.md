# A link's recorded value must not be forgeable by a link's name

**Origin:** PROTECTED_PATHS link hashing in the workflow step baseline (ADR-0073) | 2026-12-05
**Tags:** PROTECTED_PATHS, snapshot_protected, symlink, link:, outside:, rsplit, realpath, S_ISREG, byte cap, sha256

> A link name is untrusted input. Never build a recorded value as `<target>|sha256:<hex>` and parse it by splitting: a name can carry the separator and forge the second half. Record exactly one suffix, parse it with `rsplit`, and tag an outside link by its realpath.

---

## What it is

A workflow step's PROTECTED_PATHS check compares a before and after snapshot. A protected path that is a symlink used to be recorded by its target string only, so an unattended step could edit the content behind `CLAUDE.md -> AGENTS.md` without being caught. Hashing the content behind an in-project link closes that gap, and the encoding of that hash introduced its own attack surface.

## How it works

| Input | Recorded value | Why |
|-------|----------------|-----|
| Regular file | `sha256:<hex>` | Content hash |
| Link whose realpath is inside the project | `link:<target>\|sha256:<hex>` of the content behind it | Content is what must not change |
| Link whose realpath is outside the project | `outside:<realpath>` | Its content is not the project's, and hashing it reads files the step does not own |
| Directory link inside the project | Walked once, keyed by realpath | Catches new files behind the link |
| Anything not `S_ISREG` (FIFO, socket, device) | `special` | Opening a FIFO blocks forever |

## Gotchas

- **Encoding ambiguity.** A link named `AGENTS.md|sha256:H` that points outside the project reproduces the value `link:<target>|sha256:H` exactly. The fix is one suffix token, parsed with `rsplit("|sha256:", 1)` from the right, plus `outside:<realpath>` for every outside link so no name can produce a hash-shaped value.
- **Byte cap measured with `lstat` counts the link, not the target.** N links to one large file each pass a cap of a few megabytes. Measure the `stat` of the resolved file, and count each realpath once.
- **A "skip ancestor links" cycle guard hides new files.** Skipping any link that is an ancestor of itself drops legitimate content from the snapshot. A visited-realpath set is enough to terminate a cycle, and it sees everything once.
- **Hash only `S_ISREG` after `fstat` on the opened handle.** A FIFO opened for reading blocks forever, even when the path check looked safe.
- **macOS `realpath` keeps the input's letter case.** A string containment check against the project root can misclassify a case-mismatched link as outside. Compare with `relative_to` on resolved paths, or normalise case on both sides.

## References

- `scripts/lib/devteam/workflow.py` (`snapshot_protected`)
- `docs/wiki/python/path-containment-and-symlinks.md`
- `docs/wiki/python/hashing-a-user-writable-directory.md`
