# A sandbox that cannot run Python gets the docs layout from awk, not from a guessed `development`

**Origin:** the logo-kit step of a `site` project wrote to the `development` paths when a provider's sandbox had no working Python | 2026-12-30

**Tags:** windows, codex sandbox, python, no interpreter, awk, docs_root.awk, doc-path.sh, docs layout, site, development, exit 3, DTA_PROJECT, mawk

> `scripts/doc-path.sh` used to fall back to the `development` column of `doc-layouts.json` when no Python ran. A `site` project keeps its logo kit elsewhere, so the step failed on a path it never wrote.

---

## Why it matters

A sandboxed provider session can be unable to start any interpreter. The docs layout is needed then too, so a fallback that always says `development` is a silent wrong answer, and a caller cannot tell it from a real one.

## The rule

Answer from the same two files the Python resolver reads: `.dev-team-agents/project.json` and `scripts/lib/doc-layouts.json`. `scripts/lib/docs_root.awk` does this in POSIX awk, and `scripts/lib/docs-root.sh` calls it. When neither can tell (a file that cannot be read or parsed), print nothing and exit 3. A caller stops on 3 and never takes a guessed path (ADR-0045, amended 2026-12-30).

## Limits

- The awk copy refuses an input above 65,536 bytes (`docs_root.awk`); it then exits 3 with no answer.
- `--layout`, `--readonly` and `--writable` print nothing and exit 3 when they cannot tell, like a key does.
- Exit 3 needs both answers to fail: Python prints nothing usable and the awk copy cannot tell either.

## Git-less folders (related)

A run with no project, or a pre-run check in its throwaway folder, may have no `.git` in or above it. The engine then tells the session to skip the git steps. A bound project still needs git and is refused with `reason: no-git`. Where a `.git` is present and git fails, a warning says ignore protection could not be verified, once per step.

## Gotchas

- Pass the paths through environment variables (`DTA_PROJECT`, `DTA_MAP`), not `awk -v`: `-v` rewrites the backslashes of a Windows path.
- A Git Bash `awk` on Windows may be mawk; keep the script to POSIX syntax (no `gensub`, no `asort`).
- An exit code of 3 from `doc-path.sh` means "cannot tell". It is not an unknown key (that is exit 2).

## References

- `scripts/lib/docs_root.awk`
- `scripts/lib/docs-root.sh`
- `scripts/doc-path.sh`
- `docs/development/adrs/0045-a-gated-pre-implementation-documentation-flow-is-the-default-docs-layout-for-new-projects.md`
