#!/usr/bin/env bash
# PreToolUse sub-script: the autopilot guard (ADR-0086). scripts/lib/autopilot_guard.py decides; its header
# is the one description of what is refused. In short:
#   ALWAYS (no run needed): a shell call of a hook-only verb (`devteam autopilot arm|pause|stop-check|prime`,
#     `defer --from-hook`, the module run by python) and a shell or file-write call naming `autopilot-runs`.
#   While a run is active for the session: a question tool (Claude Code AskUserQuestion, Codex
#     request_user_input(_async), opencode `question` sent as AskUserQuestion); a shell command whose raw
#     text names push, merge, publish, deploy, release, upload or update-ref (one simple call of
#     `devteam autopilot push|merge|draft-pr` and the other in-run leaves excepted) or a destructive one
#     outside the run's worktree; an MCP tool whose name carries merge, push, release, publish, deploy,
#     create_or_update_file, update_ref or create_pull_request. Each refusal is logged.
# A refusal exits 2 with the reason on stderr; the dispatcher propagates it and the opencode plugin turns it
# into a thrown Error. This runs on EVERY tool call, so the gates are bash string tests; python forks only
# for a tool that can matter, and (outside the always-on case) only when a run record was written in the
# last 48 hours. SHAPE_RE is autopilot_guard.PREFILTER_WORDS (a test keeps the two equal), matched
# case-insensitively against the command value only, never the whole payload.
set -uo pipefail
shopt -s nocasematch

INPUT="$(cat)"
QUESTION_RE='"tool_name"[[:space:]]*:[[:space:]]*"(AskUserQuestion|request_user_input(_async)?)"'
SHELL_RE='"(tool_name|tool)"[[:space:]]*:[[:space:]]*"([A-Za-z_]+\.)?(Bash|bash|exec_command|shell|local_shell)"'
EDIT_RE='"(tool_name|tool)"[[:space:]]*:[[:space:]]*"([A-Za-z_]+\.)?(Write|Edit|MultiEdit|NotebookEdit|write|edit|multiedit|patch|apply_patch)"'
MCP_RE='"(tool_name|tool)"[[:space:]]*:[[:space:]]*"[^"]*_[^"]*(merge|push|release|publish|deploy|create_or_update_file|update_ref|create_pull_request)[^"]*"'
SHAPE_RE='(push|merge|publish|deploy|release|upload|update-ref|branch|create|api|terraform|kubectl|helm|pulumi|prod|rebase|reset|rm|find|rmtree)'

# The command value: what follows the first "command" key (05-recall.sh reads "prompt" the same way).
COMMAND=""
BEFORE="${INPUT%%\"command\"*}"
[ "$BEFORE" = "$INPUT" ] || COMMAND="${INPUT:$((${#BEFORE} + 9))}"

ALWAYS=""
NEED_RUN=""
if [[ "$INPUT" =~ $QUESTION_RE ]]; then
    NEED_RUN=1
elif [[ "$INPUT" =~ $SHELL_RE ]]; then
    [[ "$COMMAND" == *autopilot* ]] && ALWAYS=1
    [[ "$COMMAND" =~ $SHAPE_RE ]] && NEED_RUN=1
elif [[ "$INPUT" =~ $EDIT_RE ]]; then
    [[ "$INPUT" == *autopilot-runs* ]] && ALWAYS=1
elif [[ "$INPUT" =~ $MCP_RE ]]; then
    NEED_RUN=1
fi
[ -n "$ALWAYS$NEED_RUN" ] || exit 0
shopt -u nocasematch

# shellcheck source=scripts/hooks/lib/autopilot.sh
. "$(cd "$(dirname "${BASH_SOURCE[0]}")/../lib" && pwd)/autopilot.sh"
if ! devteam_autopilot_init "$INPUT"; then
    # No project here: the always-on refusals still apply (an arming can name any project).
    [ -n "$ALWAYS" ] || exit 0
    AP_ROOT=""
elif [ -z "$ALWAYS" ]; then
    devteam_autopilot_maybe_live || exit 0
fi
REASON="$(printf '%s' "$INPUT" | devteam_autopilot_guard pre-tool)"
[ -n "$REASON" ] || exit 0
printf '%s\n' "$REASON" >&2
exit 2
