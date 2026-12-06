#!/usr/bin/env bash
# PreToolUse sub-script: the autopilot guard (ADR-0089). scripts/lib/autopilot_guard.py decides; its header
# is the one description of what is refused. In short:
#   ALWAYS (no run needed), by coarse text: EXECUTING a hook-only verb (a line naming devteam or autopilot
#     with arm, pause, stop-check, prime or --from-h… / from_hook, unless it is one simple literal agent call) and
#     WRITING the records (a line naming `autopilot-` with a write indicator, or a file tool on
#     `autopilot-runs`). Reading, diffing or staging the autopilot sources passes.
#   While a run is active for the session: a question tool (Claude Code AskUserQuestion, Codex
#     request_user_input(_async), opencode `question` sent as AskUserQuestion); a shell command that names
#     push, merge, publish, deploy, release, upload, update-ref, send-pack or http-push (one simple call of
#     an in-run `devteam autopilot` leaf or of `devteam backlog claim|release|prime|ready` excepted); a git
#     config/remote change of where a push goes; a write to .git/config, .git/hooks, the hooks path or the
#     global git config; a delivery command with a substitution in it; a
#     destructive command outside the run's worktrees; an MCP tool whose name carries merge, push, release,
#     publish, deploy, create_or_update_file, update_ref or create_pull_request. Each refusal is logged.
# A best-effort defence against an injected or mistaken one-line call, not a boundary against a determined
# agent with the same OS account. A refusal exits 2 with the reason on stderr; the dispatcher propagates it
# and the opencode plugin turns it into a thrown Error. This runs on EVERY tool call, so the gates are bash
# string tests; python forks only for a tool that can matter, and (outside the always-on case) only when a
# run record that is active or paused was written in the last 48 hours. The command is the JSON value of
# `command` (Claude Code, opencode, Codex Bash), `cmd` (Codex exec_command, a string or an array) and `chars`
# (Codex write_stdin), each cut at its own end (a `description` beside it is never read), with every quote
# and backslash removed (NCOMMAND) before it is matched. SHAPE_RE is autopilot_guard.PREFILTER_WORDS (a test
# keeps the two equal), matched case-insensitively against that command only, never the whole payload.
set -uo pipefail
shopt -s nocasematch

INPUT="$(cat)"
QUESTION_RE='"tool_name"[[:space:]]*:[[:space:]]*"(AskUserQuestion|request_user_input(_async)?)"'
SHELL_RE='"(tool_name|tool)"[[:space:]]*:[[:space:]]*"([A-Za-z_]+\.)?(Bash|bash|exec_command|write_stdin|shell|local_shell)"'
EDIT_RE='"(tool_name|tool)"[[:space:]]*:[[:space:]]*"([A-Za-z_]+\.)?(Write|Edit|MultiEdit|NotebookEdit|write|edit|multiedit|patch|apply_patch)"'
MCP_RE='"(tool_name|tool)"[[:space:]]*:[[:space:]]*"[^"]*_[^"]*(merge|push|release|publish|deploy|create_or_update_file|update_ref|create_pull_request)[^"]*"'
SHAPE_RE='(push|merge|publish|deploy|release|upload|update-ref|send-pack|http-push|branch|create|api|terraform|kubectl|helm|pulumi|prod|rebase|reset|rm|find|rmtree|config|remote|hook|gitdir|alias|credential|insteadof|sshcommand|include)'

# The command: the JSON value after the first "command", "cmd" and "chars" keys, each cut at its end (a
# string at its closing quote, an array at its closing `"]`; an escaped quote or backslash never ends it),
# then quotes and backslashes removed so `git 'pu'sh` and `auto"pilot"` are seen whole.
COMMAND=""
_ap_value() {
    local rest masked
    rest="${INPUT#*\""$1"\"}"
    [ "$rest" = "$INPUT" ] && return 0
    rest="${rest#*:}"
    rest="${rest#"${rest%%[![:space:]]*}"}"
    masked="${rest//\\\\/__}"
    masked="${masked//\\\"/__}"
    case "$rest" in
        \"*) masked="${masked:1}"; masked="${masked%%\"*}"; COMMAND="${COMMAND} ${rest:1:${#masked}}" ;;
        \[*) masked="${masked%%\"]*}"; COMMAND="${COMMAND} ${rest:0:${#masked}}" ;;
    esac
}
for KEY in command cmd chars; do
    _ap_value "$KEY"
done
NCOMMAND="${COMMAND//[\"\'\\]/}"

ALWAYS=""
NEED_RUN=""
if [[ "$INPUT" =~ $QUESTION_RE ]]; then
    NEED_RUN=1
elif [[ "$INPUT" =~ $SHELL_RE ]]; then
    # Always-on: the mode named, or the CLI named with a hook-only verb (or a python split of the name).
    # `from[-_]h` covers both `--from-hook` and python's `defer_from_hook`.
    if [[ "$NCOMMAND" == *autopilot* ]]; then
        ALWAYS=1
    elif [[ "$NCOMMAND" == *devteam* && "$NCOMMAND" =~ (arm|pause|prime|stop|from[-_]h|pilot) ]]; then
        ALWAYS=1
    fi
    [[ "$NCOMMAND" =~ $SHAPE_RE ]] && NEED_RUN=1
    # A substitution in a delivery command is judged during a run (ADR-0089 § 4).
    # shellcheck disable=SC2016 # the literal `$(`, `${` and backtick are what is looked for
    [[ "$NCOMMAND" == *'$('* || "$NCOMMAND" == *'${'* || "$NCOMMAND" == *'`'* ]] && NEED_RUN=1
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
