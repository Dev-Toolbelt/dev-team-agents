# The Autopilot Guard Matched "arm" Inside a Word (Fixed)

**Origin:** a session that ran scripts from a worktree named `charming-wilbur-…` under autopilot guard rules | 2026-12-05
**Tags:** autopilot guard, _PY_VERB, word boundary, letter boundary, alarm, python line, DEVTEAM:AUTOPILOT, 05b-autopilot-guard.sh, arm, from_hook

> Read this first: fixed on 2026-12-05. `_PY_VERB` now matches a verb only when no letter sits right before or after it, so a python line naming devteam is no longer refused for a path under `charming-wilbur-…`, or for `alarm`, `warm`, `stopwatch`. A whole-word `arm` between hyphens, such as `dashboard-arm-fix`, is still refused.

---

## What it is
`scripts/hooks/pre-tool-use/05b-autopilot-guard.sh` decides with `scripts/lib/autopilot_guard.py`. Its always-on coarse test, `_coarse_hook_only`, refuses a python line that reaches the devteam autopilot entry points. The refusal text is `[DEVTEAM:AUTOPILOT] Refused: a python line that reaches the devteam autopilot entry points`.

Before the fix, `_PY_VERB` was `arm|pause|prime|stop` with no boundary, so any word that merely contained those letters tripped it. `charming` contains `arm`, so every command that touched a worktree path like `charming-wilbur-…` was refused.

## How it works
1. `_PY_LINE` matches a python invocation: `python`, `pypy`, `runpy`, `importlib`, `__import__`.
2. The line must contain `devteam`.
3. `_PY_VERB` is `(?<![^\W\d_])(?:arm|pause|prime|stop|from_hook)(?![^\W\d_])`, case-insensitive. The verb matches unless a letter sits right before or after it. `_`, `-`, `.`, `/`, `(`, quotes, `+`, digits and spaces all separate. Before the match, `\xHH`, `\uHHHH`, `\UHHHHHHHH`, octal and `\N{NAME}` escapes are decoded to their character and `%s`-style format codes become a space, so `'\x5farm'` and `'%sarm' % chr(95)` still match.
4. The line is refused when step 3 matches, or when it names both `auto` and `pilot`.

Matches: `stop_check`, `stop-check`, `cmd_autopilot_arm`, `.arm(`, `endswith('_arm')`. No match: `charming`, `alarm`, `warm`, `stopwatch`, `paused`.

`from_hook` is in the list so `defer_from_hook` is caught on a line that does not name autopilot. The old fragment list missed it.

The first coarse test (`_NAMES_CLI` plus `_HOOK_VERB`, which uses `(?<![\w-])…(?![\w-])`) was never the cause and is unchanged.

## Gotchas
- Accepted limit: a verb cut out of a longer word by slicing or a string method (`'xarm'[1:]`, `.replace`, `.strip`, `.removesuffix`) passes, like a concatenated verb (`'ar'+'m'`). The guard is best-effort, not a boundary.
- Accepted false positive: a whole-word `arm` between hyphens in a path, such as `dashboard-arm-fix`, on a python line that names devteam is still refused. Hyphens separate words, so it is a real `arm` word to the guard.
- A doc-only python heredoc is refused the same way, with no run active. A `python3 - <<'EOF'` script that edits `docs/` is refused when the same unit holds the word `devteam` and either a whole word `stop`, `arm`, `pause`, `prime` or `from_hook`, or the text `autopilot` (so `06-autopilot.sh` counts, because it contains both `auto` and `pilot`). A heredoc with `devteam` and no such word passes. The guard matches text, not intent. Remedy: change the file with the Edit or Write tool, and keep the shell line free of python and of the autopilot words.
- Tests: `AlwaysOnGuardTest` in `tests/test_autopilot_hooks_always_on.py` (`PY_WORDS_PASS`, `PY_WORDS_REFUSED`) covers every provider and shell shape.
- Workaround for the remaining case: write the script with the Write tool and pass the path through a glob such as `*wilbur*`, so the shell line no longer contains the word.

## References
- `scripts/lib/autopilot_guard.py` (`_PY_LINE`, `_PY_VERB`, `_NAMES_CLI`, `_coarse_hook_only`)
- `scripts/hooks/pre-tool-use/05b-autopilot-guard.sh`
- `tests/test_autopilot_hooks_always_on.py` (`AlwaysOnGuardTest`)
- `docs/wiki/hooks/the-autopilot-guard-matches-heredocs-and-the-word-release.md` (the other text-matching false positives of the same guard)
