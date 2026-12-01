# A step that overwrites an output directory must stop on uncommitted changes

**Origin:** Social share image step, `og-image/` beside the `brand-guide` doc | 2026-11-30
**Tags:** dirty directory, overwrite output, og-image, git status porcelain, uncommitted changes, unattended Open Decision, hand-edited file, git history

> A step that rewrites an output directory replaces only its own files, and stops when the directory has uncommitted changes. "Git history keeps it" is true only for committed versions.

---

## What it is

The `static-site` workflow step rewrites `og-image/` on each run. A person may have edited a file there, or may not have committed the last run yet.

## How it works

1. Run `git status --porcelain -- <dir>`.
2. If any line appears, stop before writing.
   - Attended: ask with `AskUserQuestion` (overwrite, or keep and stop).
   - Unattended: end with an Open Decision and no default.
3. Otherwise replace only the three files the step owns.

## Gotchas

- Committed history keeps only the versions that were committed. An uncommitted edit has no copy in git.
- Foreign files in the directory are never deleted.
- An unattended run must not pick "overwrite" as its default.

## References

- `skills/design/og-image/SKILL.md` (§ Output, dirty-directory row)
- `commands/og-image.md` (Unattended run table)
