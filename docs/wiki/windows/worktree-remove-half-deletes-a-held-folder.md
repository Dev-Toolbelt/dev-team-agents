# `git worktree remove` half-deletes a folder that a process holds open on Windows

**Origin:** git cleanup removing a worktree whose dev server was still running | 2026-12-27
**Tags:** windows, worktree, git worktree remove, rename probe, in_use, restore_failed, partially_removed, file lock, git cleanup

> On Windows an open file handle blocks deletion of that file, not of the folder. `git worktree remove` deletes what it can, then fails. The folder is left with some files gone and the rest still there. Git cleanup therefore probes the folder by renaming it first.

---

## Where it bites

A process keeps a file open inside a linked worktree: a dev server, an editor's language server, a shell with its working directory there. `git worktree remove <path>` on Windows deletes the files it can and stops at the first locked file. The worktree is no longer a valid checkout, and the folder is partly empty. Nothing reports a clean failure.

## The rename probe

Before it removes a worktree, `devteam git cleanup` renames the folder to a sibling name and renames it back. On Windows a rename fails while a process holds a file or the folder open. The probe outcome sets the reason:

| Reason | Meaning | Action |
|--------|---------|--------|
| `in_use` | The probe's rename is refused because a process holds the folder | Nothing is removed; the worktree is reported |
| `restore_failed` | The folder was renamed away and the rename back still fails after about 4 s of retries | Reported at once; the user must restore the folder by hand |
| `partially_removed` | `git worktree remove` failed after some files were deleted; the folder remains and its `.git` link is gone | Reported; not removed again without a new confirmation |
| `use_unknown` | Any other rename error from the probe | Reported; nothing is removed |

`partially_removed` is not Windows-only and does not come from the probe. It can follow any failed `git worktree remove`.

## Rule

Probe before removing. Do not treat a failed `git worktree remove` as a clean state, and do not retry it blindly. Stop the process that holds the folder, then run the cleanup again.

## Related

- [`git/worktree-remove-deletes-ignored-files-and-runs-filters.md`](../git/worktree-remove-deletes-ignored-files-and-runs-filters.md) covers what the same command deletes on every OS.
- ADR-0125 (teardown and git cleanup) and its 2026-12-27 Amendment.
