#!/usr/bin/env bash
# PreToolUse sub-script: the autopilot guard (ADR-0089). scripts/lib/autopilot_guard.py decides; its header
# is the one description of what is refused. In short:
#   ALWAYS (no run needed), by coarse text: EXECUTING a hook-only verb (a line naming devteam or autopilot
#     with arm, pause, stop-check, prime or --from-h… / from_hook, unless it is one simple literal agent call) and
#     WRITING the records (a line naming `autopilot-` with a write indicator, or a file tool on
#     `autopilot-runs`). Reading, diffing or staging the autopilot sources passes.
#     Also always: a prompt that would ARM another session, sent by a session tool or by a shell launch of
#     claude, codex or opencode (only the user's own typed command arms).
#     Also always (ADR-0127): writing `environment-approvals.json`, and calling the hook that stores an approval.
#   While the session is fenced (its forked sprint run ended, ADR-0135): every file write, every shell command but
#     the closing report's plain reads, session tools, spawns and MCP tools not named as reads.
#   While a run is active for the session: a question tool (Claude Code AskUserQuestion, Codex
#     request_user_input(_async), opencode `question` sent as AskUserQuestion); a shell command that names
#     push, merge, publish, deploy, release, upload, update-ref, send-pack or http-push (one simple call of
#     an in-run `devteam autopilot` leaf or of `devteam backlog claim|release|prime|ready` excepted); a git
#     config/remote change of where a push goes; a write to .git/config, .git/hooks, the hooks path or the
#     global git config; a delivery command with a substitution (`$(`, a backtick, `${`, `$'`, `$"`) in it; a
#     destructive command outside the run's worktrees; an MCP tool whose name carries merge, push, release,
#     publish, deploy, create_or_update_file, update_ref, create_pull_request, remove_sub_issue,
#     delete_project_item, projects_write, copilot, update_pull_request, pull_request_review, pending_review,
#     pull_request_comment or review_write. Each refusal is logged.
#   A GitHub tracker write is DEFERRED, not parked (ADR-0116): a command whose program is gh and whose noun and
#     first verb are issue create|new|edit|close|reopen|comment, label create|edit or project item-add|item-edit,
#     and the GitHub MCP tools create_issue, update_issue, add_issue_comment, add_sub_issue and issue_write,
#     label_write or sub_issue_write with a method of create, update or add. No gh api or graphql call is
#     deferred: a writing one is parked, and so is a write to the GitHub API by curl, wget or httpie. The hook's log entry is the deferral; the call is still refused so the
#     agent does the local part and continues. Any class C hit or substitution in the same call wins.
# A best-effort defence against an injected or mistaken one-line call, not a boundary against a determined
# agent with the same OS account. A refusal exits 2 with the reason on stderr; the dispatcher propagates it
# and the opencode plugin turns it into a thrown Error. This runs on EVERY tool call, so the gates are bash
# string tests; python forks only for a tool that can matter, and (outside the always-on case) only when a
# run record that is active or paused was written in the last 48 hours. The command is the JSON value of
# `command` (Claude Code Bash and PowerShell, opencode, Codex Bash), `cmd` (Codex exec_command, a string or an array) and `chars`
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

if [ -f /dev/stdin ]; then INPUT="$(</dev/stdin)"; else INPUT="$(cat)"; fi
QUESTION_RE='"tool_name"[[:space:]]*:[[:space:]]*"(AskUserQuestion|(functions\.)?request_user_input(_async)?)"'
SHELL_RE='"(tool_name|tool)"[[:space:]]*:[[:space:]]*"([A-Za-z_]+\.)?(Bash|bash|PowerShell|exec_command|write_stdin|shell|local_shell)"'
# PowerShell spellings the words below miss: a short alias of a write cmdlet (devteam/pwsh.py), a write cmdlet or
# `.NET` file call, a backtick inside a word, an encoded command.
PS_ALIAS='(ri|rd|del|erase|mi|mv|move|cpi|cp|copy|ren|rni|ni|md|mkdir|sc|ac|clc|tee|si|cli|sp|epcsv)'
PS_RE="(^|[^[:alnum:]_.-])${PS_ALIAS}([^[:alnum:]_-]|\$)|-content|out-file|-item|tee-object|export-c|start-transcript|io\.(file|directory)"
# NCOMMAND has lost the backslash of a JSON `\n`, `\r` or `\t`, which glues the letter to an alias at the start of a
# line (`nri`): the same aliases beside such an escape, read in the raw payload.
PS_ESCAPE='\\([nrt]|u000[9aAdD])'
PS_RAW_RE="${PS_ESCAPE}[[:space:]]*${PS_ALIAS}([^[:alnum:]_-]|\$)|(^|[^[:alnum:]_.-])${PS_ALIAS}${PS_ESCAPE}"
PS_HIDDEN_RE='[[:alnum:]_-]`[[:alnum:]_-]|(powershell|pwsh)(\.exe)?([[:space:]].*)?[[:space:],:(][-/]e[a-z]*[[:space:],:]'
EDIT_RE='"(tool_name|tool)"[[:space:]]*:[[:space:]]*"([A-Za-z_]+\.)?(Write|Edit|MultiEdit|NotebookEdit|write|edit|multiedit|patch|apply_patch)"'
MCP_RE='"(tool_name|tool)"[[:space:]]*:[[:space:]]*"[^"]*_[^"]*(merge|push|release|publish|deploy|create_or_update_file|update_ref|create_pull_request|remove_sub_issue|delete_project_item|projects_write|copilot|update_pull_request|pull_request_review|pending_review|pull_request_comment|review_write|create_issue|update_issue|add_issue_comment|add_sub_issue|issue_write|label_write|sub_issue_write|reprioritize_sub_issue|create_label|update_label|add_project_item|update_project_item)[^"]*"'
SESSION_RE='"(tool_name|tool)"[[:space:]]*:[[:space:]]*"([A-Za-z0-9_-]+(__|\.))*(start_session|hand_off_to_session|send_message|SendMessage|send_message_to_thread|create_thread|fork_thread|create_scheduled_task|update_scheduled_task|CronCreate|ScheduleWakeup)"'
SCHEDULE_RE='"(tool_name|tool)"[[:space:]]*:[[:space:]]*"([A-Za-z0-9_-]+(__|\.))*(ScheduleWakeup|CronCreate|RemoteTrigger|create_scheduled_task|run_scheduled_task|update_scheduled_task|automation_update)"'
SHAPE_RE='(push|merge|publish|deploy|release|upload|update-ref|send-pack|http-push|branch|create|api|gh|issue|label|project|terraform|kubectl|helm|pulumi|prod|rebase|reset|rm|find|rmtree|config|remote|hook|gitdir|alias|credential|insteadof|sshcommand|include|remove-item|delete)'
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
    elif [[ "$NCOMMAND" == *environment-* || "$NCOMMAND" == *environment_approval* || "$NCOMMAND" == *approvals* \
        || "$NCOMMAND" == *"remember on this machine"* ]]; then
        ALWAYS=1
    elif [[ "$NCOMMAND" =~ $PS_HIDDEN_RE ]]; then
        ALWAYS=1
    fi
    # A launch of a provider CLI whose command names an activation may arm the session it starts.
    [[ "$NCOMMAND" == *devteam[:-]* && "$NCOMMAND" =~ (claude|codex|opencode) ]] && ALWAYS=1
    [[ "$NCOMMAND" =~ $SHAPE_RE ]] && NEED_RUN=1
    # Only when nothing above asked for the guard: each costs about half a second on a 200 KB command.
    [ -n "$NEED_RUN" ] || { [[ "$NCOMMAND" =~ $PS_RE ]] && NEED_RUN=1; }
    [ -n "$NEED_RUN" ] || { [[ "$INPUT" =~ $PS_RAW_RE ]] && NEED_RUN=1; }
    # A substitution in a delivery command is judged during a run (ADR-0089 § 4).
    # shellcheck disable=SC2016 # the literal `$(`, `${` and backtick are what is looked for
    [[ "$NCOMMAND" == *'$('* || "$NCOMMAND" == *'${'* || "$NCOMMAND" == *'`'* ]] && NEED_RUN=1
    # ANSI-C and locale quoting (`$'\x70ush'`, `$"..."`) build a word from escapes; NCOMMAND has lost its quotes, so
    # the raw payload is read (`$"` is `$\"` in JSON).
    # shellcheck disable=SC2016
    [[ "$INPUT" == *"\$'"* || "$INPUT" == *'$\"'* ]] && NEED_RUN=1
    # A backslash-newline inside a word is deleted by the shell (`pu\<NL>sh` is `push`); in the JSON payload it is a
    # backslash pair then `n`, `r` or a `\u000a`/`\u000d` escape.
    # shellcheck disable=SC2016
    [[ "$INPUT" == *'\\\n'* || "$INPUT" == *'\\\r'* || "$INPUT" == *'\\\u000'[aAdD]* ]] && NEED_RUN=1
elif [[ "$INPUT" =~ $EDIT_RE ]]; then
    [[ "$INPUT" == *autopilot-run* || "$INPUT" == *print-orche* || "$INPUT" == *environment-appr* \
        || "$INPUT" =~ $IGNORABLE_RE ]] && ALWAYS=1
    # During a run every file write is checked (.git/config, .git/hooks, the hooks path, a records symlink).
    NEED_RUN=1
elif [[ "$INPUT" =~ $SESSION_RE ]]; then
    # A prompt for another session: judged run or no run, and only when it can name an activation.
    [[ "$INPUT" == *devteam* ]] && ALWAYS=1
elif [[ "$INPUT" =~ $MCP_RE ]]; then
    NEED_RUN=1
fi
# A forked run schedules no prompt of its own, so a scheduler call is judged during a run.
[[ "$INPUT" =~ $SCHEDULE_RE ]] && NEED_RUN=1
shopt -u nocasematch
# A session whose forked sprint run ended is judged on EVERY tool call (ADR-0135). Every other session pays only
# the fork-free file tests of the lib.
FENCED=""
# Git Bash can start this script by a backslash path: cut at either separator, without forking `dirname`.
_HERE="${BASH_SOURCE[0]%[/\\]*}"
[ "$_HERE" != "${BASH_SOURCE[0]}" ] || _HERE=.
# shellcheck source=../lib/autopilot-fence.sh
if . "$_HERE/../lib/autopilot-fence.sh"; then
    devteam_autopilot_fenced "$INPUT" && FENCED=1
else
    FENCED=1 # unreadable lib (bash has said so on stderr): the guard itself decides, never silently unfenced
fi
[ -n "$ALWAYS$NEED_RUN$FENCED" ] || exit 0

# shellcheck source=scripts/hooks/lib/autopilot.sh
. "$(cd "$(dirname "${BASH_SOURCE[0]}")/../lib" && pwd)/autopilot.sh"
if ! devteam_autopilot_init "$INPUT"; then
    # No project here: the always-on refusals still apply (an arming can name any project).
    [ -n "$ALWAYS" ] || exit 0
    AP_ROOT=""
elif [ -z "$ALWAYS$FENCED" ]; then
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
