# A Commit Message Naming a Hook-Only Verb Is Refused

**Origin:** a session that added next-step questions to the autopilot on branch `feat/autopilot-next-step-quiz` | 2026-12-25
**Tags:** autopilot guard, hook-only verb, commit message, git commit, pause, PreToolUse, DEVTEAM:AUTOPILOT, autopilot_guard.py

> Read this first: a `git commit` is refused when its command text names devteam or autopilot and also contains a hook-only verb word. The commit runs no autopilot command. Reword the subject or body without the verb word.

---

## Symptom
`git commit -m` is refused by the PreToolUse guard with `[DEVTEAM:AUTOPILOT] Refused: a line that names devteam or autopilot with a hook-only verb (arm, pause, stop-check, prime, --from-hook)`. No autopilot command runs in the call.

## Cause
`scripts/hooks/pre-tool-use/05b-autopilot-guard.sh` decides with `scripts/lib/autopilot_guard.py`. Its always-on coarse test, `_coarse_hook_only`, checks the command text, including the commit message. A line is refused when `_NAMES_CLI` (`devteam` or `autopilot`) and `_HOOK_VERB` both match it. `_HOOK_VERB` matches `arm`, `pause`, `stop-check`, `stop_check` and `prime` as whole words, and `--from-h`. A commit subject about the autopilot that contains `pause` therefore matches.

## Fix
Reword the subject or body so the verb word is absent. For example, change "pause" to "hold". Check the exact list in `scripts/lib/autopilot_guard.py` (`_HOOK_VERB`) before you rely on it.

## References
- `scripts/lib/autopilot_guard.py` (`_NAMES_CLI`, `_HOOK_VERB`, `_coarse_hook_only`)
- `scripts/hooks/pre-tool-use/05b-autopilot-guard.sh`
- `docs/wiki/hooks/the-autopilot-guard-matches-arm-inside-a-word.md` (word-boundary match)
- `docs/wiki/hooks/the-autopilot-guard-matches-heredocs-and-the-word-release.md` (other text matches of the same guard)
