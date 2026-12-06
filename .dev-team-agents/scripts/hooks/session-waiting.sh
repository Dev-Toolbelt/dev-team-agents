#!/usr/bin/env bash
# session-waiting.sh — raise `session.waiting` when a session stops for its user (ADR-0080).
#
# Not a dispatcher: one script, reached from every provider —
#   Claude Code  `Notification` (permission_prompt), and PreToolUse on `AskUserQuestion`
#                through pre-tool-use/06-session-waiting.sh
#   Codex        `PermissionRequest`, and PreToolUse on `request_user_input(_async)`
#                through the same PreToolUse sub-script
#   opencode     its `question` tool through the same PreToolUse sub-script (the plugin names
#                it `AskUserQuestion`), and the plugin's `permission.asked` event, as a payload
#                whose `hook_event_name` is `permission.asked`
# The CLI (`devteam tasks waiting`) reads the payload and names the session; this script only
# gates, renders the message in the user's language and queues it. Exits 0 always, prints
# nothing: a notice never delays or blocks the prompt it announces.
unset BASH_ENV ENV
set -uo pipefail

# `python3` resolves to a working Python 3.9+ on Windows Git Bash too (see the file).
_dta_py="$(dirname "${BASH_SOURCE[0]}")/../lib/python.sh"
# shellcheck source=../lib/python.sh
[ -f "$_dta_py" ] && . "$_dta_py"

INPUT="$(cat)"
# Nobody is at the keyboard of an unattended workflow run (ADR-0073): nothing to tell.
[ -n "${DEVTEAM_UNATTENDED_RUN:-}" ] && exit 0

# No python for a payload that is not ours: a bash string test first.
case "$INPUT" in
    *'"Notification"'*'"permission_prompt"'*|*'"permission_prompt"'*'"Notification"'*) ;;
    *'"PermissionRequest"'*|*'"permission.asked"'*) ;;
    *'"AskUserQuestion"'*|*'"request_user_input'*) ;;
    *) exit 0 ;;
esac

# Nobody waits on a prompt an autopilot run denies (ADR-0080 amended by ADR-0089): while a run is active
# for this session, `pre-tool-use/05b-autopilot-guard.sh` and `autopilot-permission.sh` already deny the
# question or the approval and log it, so nothing is raised.
# shellcheck source=scripts/hooks/lib/autopilot.sh
. "$(cd "$(dirname "${BASH_SOURCE[0]}")/lib" && pwd)/autopilot.sh"
if devteam_autopilot_init "$INPUT" && devteam_autopilot_maybe_live; then
    printf '%s' "$INPUT" | devteam_autopilot_guard active && exit 0
fi

# shellcheck source=scripts/hooks/lib/task-board.sh
. "$(cd "$(dirname "${BASH_SOURCE[0]}")/lib" && pwd)/task-board.sh"
SESSION="$(devteam_task_board_session_id "$INPUT")"
[ -n "$SESSION" ] || exit 0
devteam_task_board_init || exit 0

OUT="$(printf '%s' "$INPUT" | python3 "$TB_CLI" tasks waiting --project-root "$TB_ROOT" 2>/dev/null)" || exit 0
IFS=$'\x1f' read -r KIND LABEL TOOL TEXT MORE KEY <<< "$OUT"
[ -n "${KIND:-}" ] && [ -n "${LABEL:-}" ] && [ -n "${KEY:-}" ] || exit 0

LANG_PREF="$(_tb_pref language en)"
case "$KIND" in
    question)
        [ -n "${TEXT:-}" ] || exit 0
        MSG="${LABEL}: ${TEXT}"
        [ "${MORE:-0}" -gt 0 ] 2>/dev/null && MSG="${MSG} (+${MORE})"
        ;;
    permission)
        DETAIL="${TEXT:+: ${TEXT}}"
        if [ -n "${TOOL:-}" ]; then
            MSG="$(devteam_msg "$LANG_PREF" \
                "${LABEL} is waiting for your approval to run ${TOOL}${DETAIL}" \
                "${LABEL} está esperando sua aprovação para rodar ${TOOL}${DETAIL}" \
                "${LABEL} está esperando tu aprobación para ejecutar ${TOOL}${DETAIL}")"
        else
            MSG="$(devteam_msg "$LANG_PREF" \
                "${LABEL} is waiting for your approval${DETAIL}" \
                "${LABEL} está esperando sua aprovação${DETAIL}" \
                "${LABEL} está esperando tu aprobación${DETAIL}")"
        fi
        ;;
    *) exit 0 ;;
esac

devteam_notify_init "$TB_ROOT" "$TB_STATE_DIR" "$(_tb_suppress)" "$SESSION"
# One notice per prompt, worth showing for an hour: a question nobody answered by then has
# been seen in the session itself.
devteam_notify info "session.waiting" "$MSG" 3600 "session.waiting:${SESSION}:${KEY}"
exit 0
