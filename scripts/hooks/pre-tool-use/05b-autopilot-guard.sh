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
# and backslash removed (NCOMMAND, by lib/shell-text.sh) before it is matched. SHAPE_RE is
# autopilot_guard.PREFILTER_WORDS (a test keeps the two equal), matched case-insensitively against that
# command only, never the whole payload.
# Most providers let a call through when its hook outruns the hook timeout (opencode refuses it), so the guard
# has a time budget of its own (autopilot_guard.PRE_TOOL_BUDGET, 5 s): a judgement that does not finish in it
# is REFUSED. So is a payload nested too deeply to be read. These are the two cases where a failure of the guard
# does not let the call through (a missing python or a crash still does).
set -uo pipefail
shopt -s nocasematch

INPUT="$(cat)"
QUESTION_RE='"tool_name"[[:space:]]*:[[:space:]]*"(AskUserQuestion|request_user_input(_async)?)"'
SHELL_RE='"(tool_name|tool)"[[:space:]]*:[[:space:]]*"([A-Za-z_]+\.)?(Bash|bash|exec_command|write_stdin|shell|local_shell)"'
EDIT_RE='"(tool_name|tool)"[[:space:]]*:[[:space:]]*"([A-Za-z_]+\.)?(Write|Edit|MultiEdit|NotebookEdit|write|edit|multiedit|patch|apply_patch)"'
MCP_RE='"(tool_name|tool)"[[:space:]]*:[[:space:]]*"[^"]*_[^"]*(merge|push|release|publish|deploy|create_or_update_file|update_ref|create_pull_request)[^"]*"'
SHAPE_RE='(push|merge|publish|deploy|release|upload|update-ref|send-pack|http-push|branch|create|api|terraform|kubectl|helm|pulumi|prod|rebase|reset|rm|find|rmtree|config|remote|hook|gitdir|alias|credential|insteadof|sshcommand|include)'
# The guard matches a record name case-folded and without format characters, so the prefilter must not be
# narrower. `print-orche` is the part of sprint-orchestrations that survives `ſ` for an s and `ﬅ`/`ﬆ` for st
# (`autopilot-run` survives the same way). A code point HFS+ ignores in a name can split any stem, so a payload
# carrying one, raw or JSON-escaped, is handed to the guard whole. Other format characters are best effort.
IGNORABLE_RE=$'(\xe2\x80\x8c|\xe2\x80\x8d|\xe2\x80\x8e|\xe2\x80\x8f|\xe2\x80\xaa|\xe2\x80\xab|\xe2\x80\xac|\xe2\x80\xad|\xe2\x80\xae|\xe2\x81\xaa|\xe2\x81\xab|\xe2\x81\xac|\xe2\x81\xad|\xe2\x81\xae|\xe2\x81\xaf|\xef\xbb\xbf|\\\\u200[c-f]|\\\\u202[a-e]|\\\\u206[a-f]|\\\\ufeff)'

# Only a shell call is read for its command, by lib/shell-text.sh: bash string tests on a short payload, the
# same rewrite in the stream on a long one (a 100 KB heredoc must not outrun the provider's hook timeout).
NCOMMAND=""
ALWAYS=""
NEED_RUN=""
if [[ "$INPUT" =~ $QUESTION_RE ]]; then
    NEED_RUN=1
elif [[ "$INPUT" =~ $SHELL_RE ]]; then
    HOOK_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../lib" && pwd)"
    # shellcheck source=../lib/shell-text.sh
    source "$HOOK_DIR/shell-text.sh"
    devteam_shell_command_text "$INPUT"
    NCOMMAND="$DT_TEXT"
    # Always-on: the mode named, or the CLI named with a hook-only verb (or a python split of the name).
    # `from[-_]h` covers both `--from-hook` and python's `defer_from_hook`.
    if [[ "$NCOMMAND" == *autopilot* || "$NCOMMAND" == *print-orche* || "$NCOMMAND" == *sprint_consent* ]]; then
        ALWAYS=1
    elif [[ "$NCOMMAND" == *devteam* && "$NCOMMAND" =~ (arm|pause|prime|stop|from[-_]h|pilot) ]]; then
        ALWAYS=1
    elif [[ "$INPUT" =~ $IGNORABLE_RE ]]; then
        ALWAYS=1
    fi
    [[ "$NCOMMAND" =~ $SHAPE_RE ]] && NEED_RUN=1
    # A substitution in a delivery command is judged during a run (ADR-0089 § 4).
    # shellcheck disable=SC2016 # the literal `$(`, `${` and backtick are what is looked for
    [[ "$NCOMMAND" == *'$('* || "$NCOMMAND" == *'${'* || "$NCOMMAND" == *'`'* ]] && NEED_RUN=1
elif [[ "$INPUT" =~ $EDIT_RE ]]; then
    [[ "$INPUT" == *autopilot-run* || "$INPUT" == *print-orche* || "$INPUT" =~ $IGNORABLE_RE ]] && ALWAYS=1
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
case "$REASON" in
    Timeout\ \(*)
        # The guard ran out of its time budget: its stack dump begins `Timeout (`, which no refusal does.
        # Refuse, and never show the dump; a crash or an import error prints nothing and lets the call through.
        REASON="$(printf '%s' "$INPUT" | devteam_autopilot_guard timed-out)"
        [ -n "$REASON" ] || REASON='[DEVTEAM:AUTOPILOT] Refused: the command could not be checked in time. Put long content in a file with the file tool (Write or Edit), then run a shorter command that reads it. If the command is already short, run it again: a slow git can cause this.' ;;
esac
[ -n "$REASON" ] || exit 0
printf '%s\n' "$REASON" >&2
exit 2
