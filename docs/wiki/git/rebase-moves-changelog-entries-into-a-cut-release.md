# A rebase onto a cut release moves changelog entries into that release's section

**Origin:** Rebasing a fix branch onto main after main cut release 2.52.0 | 2026-11-30
**Tags:** git rebase, CHANGELOG.md, Unreleased, Keep a Changelog, release section, hunk context, merge, changelog entry

> A rebase applies changelog lines with no conflict and can put them under the wrong release heading. After every rebase or merge that touches `CHANGELOG.md`, check that the new entries sit under `[Unreleased]`.

---

## What it is

A branch added three entries under `## [Unreleased]` → `### Fixed` in `CHANGELOG.md`. While it was in progress, main cut a release. Main inserted `## [2.52.0] - 2026-11-30` with its own `### Fixed` items and left `[Unreleased]` empty.

## How it works

1. `git rebase main` replays the branch's changelog lines.
2. The hunk context (`### Fixed` and the bullet after it) now matches inside `[2.52.0]`.
3. Git applies the lines with no conflict, so they land in the released section.

## Gotchas

- **No conflict does not mean correct placement.** Git reports success while the entries sit under `[2.52.0]`.
- **Check after every rebase or merge that touches the file:**

  ```bash
  grep -n "^## \[" CHANGELOG.md
  ```

  Then read the lines between the first two headings. New entries belong between `## [Unreleased]` and the first released version.
- **Move the entries in their own commit,** for example `docs(changelog): keep ... under Unreleased`.
- **Repeat the check when main moves again.** A second rebase can repeat the same misplacement.

## References

- `CHANGELOG.md`
- `skills/shared/conventional-commits/SKILL.md`
