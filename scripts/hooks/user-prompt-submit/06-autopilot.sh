#!/usr/bin/env bash
# UserPromptSubmit sub-script: arms and pauses autopilot (ADR-0089).
#   1. A prompt whose first token is a typed activation (`/devteam:autopilot|sprint|architect|fullstack`,
#      Codex `$devteam-…`) goes to `devteam autopilot arm`, which writes an arming for the session (and
#      writes none when `--attended` is in the prompt, or for a bare `/devteam:autopilot` or its `review`,
#      `stop` and `status` forms). A typed arming records no authorization. Only the user's own prompt
#      arms: this hook is the sole reader of the prompt, and the CLI reads its first tokens only. A prompt whose
#      first line is a delegation marker goes to the same verb, which redeems a parent run's grant (ADR-0135).
#   2. With a run that may be live, the prompt goes to `devteam autopilot pause`: the user came back, so
#      the session's active run becomes `paused-by-user` (an activation prompt or an automation prompt,
#      such as the `[DEVTEAM:AUTOPILOT]` continuation, does not pause). When it paused, one context
#      hint says so, on the context-hints channel (ADR-0048), printed now so this very turn sees it.
# Runs on EVERY prompt: python forks only for an activation prompt, or when a run record was written in
# the last 48 hours. Exits 0 always.
unset BASH_ENV ENV
set -uo pipefail

if [ -f /dev/stdin ]; then INPUT="$(</dev/stdin)"; else INPUT="$(cat)"; fi
# Only what follows the "prompt" key, as in 05-recall.sh: path fields before it must not match.
HEAD="${INPUT:0:4096}"
BEFORE="${HEAD%%\"prompt\"*}"
[ "$BEFORE" != "$HEAD" ] || exit 0
TAIL="${INPUT:$((${#BEFORE} + 8)):1024}"

HOOK_LIB="$(cd "$(dirname "${BASH_SOURCE[0]}")/../lib" 2>/dev/null && pwd)" || exit 0
# shellcheck source=scripts/hooks/lib/autopilot.sh
. "${HOOK_LIB}/autopilot.sh"
devteam_autopilot_init "$INPUT" || exit 0
[ -f "$AP_CLI" ] || exit 0
PROVIDER="$(devteam_autopilot_provider)"

# shellcheck disable=SC2016 # a regex: the `$` is literal
ARM_RE='^[[:space:]]*:[[:space:]]*"(\\[nt]|[[:space:]])*(/devteam:|\[?\$devteam-)(autopilot|sprint|architect|fullstack)'
# A forked sprint's brief (ADR-0135): the delegation marker as the first line, nothing before it.
DELEGATION_RE='^[[:space:]]*:[[:space:]]*"\[DEVTEAM:DELEGATION '
if [[ "$TAIL" =~ $ARM_RE || "$TAIL" =~ $DELEGATION_RE ]]; then
    printf '%s' "$INPUT" | python3 "$AP_CLI" autopilot arm --project-root "$AP_ROOT" --provider "$PROVIDER" --json >/dev/null 2>&1
fi

# The same verb lifts the fence of an ended forked run, when no run is live at all (ADR-0135).
# shellcheck source=scripts/hooks/lib/autopilot-fence.sh
. "${HOOK_LIB}/autopilot-fence.sh"
devteam_autopilot_maybe_live || devteam_autopilot_fenced "$INPUT" || exit 0
OUT="$(printf '%s' "$INPUT" | python3 "$AP_CLI" autopilot pause --project-root "$AP_ROOT" --provider "$PROVIDER" --json 2>/dev/null)" || exit 0
case "$OUT" in
    *'"paused": true'*) ;;
    *) exit 0 ;;
esac

# shellcheck source=scripts/hooks/lib/context-hints.sh
. "${HOOK_LIB}/context-hints.sh"
SESSION="$(devteam_hints_session_id "$INPUT")"
[ -n "$SESSION" ] || exit 0
# The time keeps a later pause of the same session from being swallowed by the once-per-session rule.
devteam_hints_enqueue "$SESSION" "Autopilot paused at $(date +%H:%M:%S). Carry out any real instruction in the message first, then, if the run is still paused, ask the paused-run question of .dev-team-agents/skills/shared/autopilot/SKILL.md § Next-step Questions."
devteam_hints_drain "$SESSION" 1 | while IFS= read -r hint; do
    printf '[DEVTEAM:HINT] %s\n' "$hint"
done
exit 0
