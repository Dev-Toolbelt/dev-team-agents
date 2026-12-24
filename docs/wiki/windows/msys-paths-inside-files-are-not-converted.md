# Git Bash does not convert a `/c/...` path written inside a file

**Origin:** `scripts/tree-state.sh` always printing `unavailable` under Git Bash | 2026-12-24
**Tags:** windows, Git Bash, MSYS, path conversion, cygpath, $PWD, objects/info/alternates, git.exe, tree-state.sh, requires_bash, requires_git_bash

> MSYS rewrites `/c/...` paths in the arguments and environment variables it passes to a native program. It does not rewrite file contents. A `$PWD`-based path written into a file that `git.exe` reads cannot be resolved.

---

## Why it matters

`tree-state.sh` wrote `$PWD/.git/objects` into a temporary `objects/info/alternates`. `git.exe` then could not see the real object store, the script failed, and it printed only `unavailable` with exit 0, so nothing looked broken.

The tests did not catch it on Windows while they were gated by `devteam_support.requires_bash()`, which skips every non-POSIX platform.

## The rule

Convert a path before writing it into a file for a native program: `cygpath -m`, only when `command -v cygpath` exists. A path used only by MSYS tools (`cp`, `[ -f ]`) needs no conversion.

Gate tests of a script that must work on Windows with `devteam_support.requires_git_bash()`, not `requires_bash()`.

## References

- `scripts/tree-state.sh`
- `tests/devteam_support.py`
