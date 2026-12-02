#!/usr/bin/env bash
# PreToolUse sub-script: the autopilot guard (ADR-0086). scripts/lib/autopilot_guard.py decides; its header
# is the one description of what is refused. In short:
#   ALWAYS (no run needed): EXECUTING a hook-only verb (`devteam autopilot arm|pause|stop-check|prime`,
#     `defer --from-hook`, the module or the guard run by python) and WRITING the records (a shell write or a
#     file tool naming `autopilot-runs`). Reading, diffing or staging the autopilot sources passes.
#   While a run is active for the session: a question tool (Claude Code AskUserQuestion, Codex
#     request_user_input(_async), opencode `question` sent as AskUserQuestion); a shell command that names
#     push, merge, publish, deploy, release, upload, update-ref, send-pack or http-push (one simple call of
#     an in-run `devteam autopilot` leaf or of `devteam backlog claim|release|prime|status` excepted); a git
#     config/remote change of where a push goes; a write to .git/config, .git/hooks or the hooks path; a
#     destructive command outside the run's worktrees; an MCP tool whose name carries merge, push, release,
#     publish, deploy, create_or_update_file, update_ref or create_pull_request. Each refusal is logged.
# A best-effort defence against an injected or mistaken one-line call, not a boundary against a determined
# agent with the same OS account. A refusal exits 2 with the reason on stderr; the dispatcher propagates it
# and the opencode plugin turns it into a thrown Error. This runs on EVERY tool call, so the gates are bash
# string tests; python forks only for a tool that can matter, and (outside the always-on case) only when a
# run record was written in the last 48 hours. The command is the value of `command` (Claude Code, opencode,
# Codex Bash) or `cmd` (Codex exec_command, a string or an array), with every quote and backslash removed
# (NCOMMAND) before it is matched. SHAPE_RE is autopilot_guard.PREFILTER_WORDS (a test keeps the two equal),
# matched case-insensitively against that command only, never the whole payload.
set -uo pipefail
shopt -s nocasematch

INPUT="$(cat)"
QUESTION_RE='"tool_name"[[:space:]]*:[[:space:]]*"(AskUserQuestion|request_user_input(_async)?)"'
SHELL_RE='"(tool_name|tool)"[[:space:]]*:[[:space:]]*"([A-Za-z_]+\.)?(Bash|bash|exec_command|shell|local_shell)"'
EDIT_RE='"(tool_name|tool)"[[:space:]]*:[[:space:]]*"([A-Za-z_]+\.)?(Write|Edit|MultiEdit|NotebookEdit|write|edit|multiedit|patch|apply_patch)"'
MCP_RE='"(tool_name|tool)"[[:space:]]*:[[:space:]]*"[^"]*_[^"]*(merge|push|release|publish|deploy|create_or_update_file|update_ref|create_pull_request)[^"]*"'
SHAPE_RE='(push|merge|publish|deploy|release|upload|update-ref|send-pack|http-push|branch|create|api|terraform|kubectl|helm|pulumi|prod|rebase|reset|rm|find|rmtree|config|remote|hook|gitdir|alias|credential|insteadof|sshcommand|include)'

# The command value: what follows the first "command" key and the first "cmd" key (05-recall.sh reads
# "prompt" the same way), quotes and backslashes removed so `git 'pu'sh` and `auto"pilot"` are seen whole.
COMMAND=""
for KEY in '"command"' '"cmd"'; do
    BEFORE="${INPUT%%"$KEY"*}"
    [ "$BEFORE" = "$INPUT" ] || COMMAND="${COMMAND}${INPUT:$((${#BEFORE} + ${#KEY}))}"
done
NCOMMAND="${COMMAND//[\"\'\\]/}"

ALWAYS=""
NEED_RUN=""
if [[ "$INPUT" =~ $QUESTION_RE ]]; then
    NEED_RUN=1
elif [[ "$INPUT" =~ $SHELL_RE ]]; then
    [[ "$NCOMMAND" == *pilot* || "$NCOMMAND" == *-runs* || "$NCOMMAND" == *devteam* ]] && ALWAYS=1
    [[ "$NCOMMAND" =~ $SHAPE_RE ]] && NEED_RUN=1
elif [[ "$INPUT" =~ $EDIT_RE ]]; then
    [[ "$INPUT" == *autopilot-run* ]] && ALWAYS=1
    # During a run every file write is checked (.git/config, .git/hooks, the hooks path, a records symlink).
    NEED_RUN=1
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
