# Shell expansion and find change what a command deletes, so a text check misses it

**Origin:** autopilot guard recursive delete check (hooks) | 2026-12-09
**Tags:** bash, zsh, brace expansion, glob, find -delete, find -prune, rm -rf, dotglob, autopilot guard, fnmatch

> A guard that reads the typed text of a command judges the wrong paths: the shell expands braces, globs and zsh `=word` before the command runs. Judge the expanded words, and for `find` check the `-prune` and `-delete` order.

---

## What it is

A check on a shell command sees what was typed. The shell rewrites that text before the program starts, and `find` applies its own rules to what it walks. Each step can change the paths a command touches.

## How it works

Expansion happens in this order, before the command runs:

| Step | Example typed | What the command receives |
|------|---------------|---------------------------|
| Brace | `rm -rf {/outside/x,b}` | `rm -rf /outside/x b` |
| Glob | `rm -rf lin*/x` (`linked` is a symlink out of the tree) | `rm -rf linked/x`, which resolves outside the tree |
| zsh `=word` | `=python3` | the full path of `python3` |
| Quote-aware brace | `{a'}',..}` | `a}` and `..` |

Quoting changes brace grouping. A guard that strips quotes first and then expands braces gets a different list than the shell does.

`find` order matters:

| Command | Result |
|---------|--------|
| `find . -name .git -prune -o -name '*.pyc' -exec rm -rf {} +` | Skips `.git` and deletes the rest |
| `find . -name '*.pyc' -delete` | `-delete` implies `-depth`, so `-prune` does nothing and find still walks into `.git` |

In a linked worktree `.git` is a file, so `find` never enters it. In a main checkout `.git` is a directory, so the first form is the one that protects it.

## Gotchas

- Python `fnmatch` does not match the shell's bracket handling: it negates only `[!a]` and reads `[^a]` as "`^` or `a`", while bash negates both. It cannot stand in for the shell matcher.
- A `-name` filter alone does not keep `find` out of `.git`: pack files and ref names can match it.
- `*` and `?` never match `.` or `..` unless the pattern starts with a literal dot. `dotglob`, `nocaseglob` and `extendedglob` change matching, so check the options in effect.

## References

- `scripts/lib/autopilot_guard.py` (recursive delete targets are judged after expansion)
- ADR-0089 section 20 (`docs/development/adrs/0089-*.md`) for the guard's rules and known limits
