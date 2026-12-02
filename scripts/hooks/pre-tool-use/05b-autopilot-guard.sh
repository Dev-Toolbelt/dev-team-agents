#!/usr/bin/env bash
# PreToolUse sub-script: while an autopilot run is active for this session, nobody is at the keyboard
# (ADR-0086). It refuses two kinds of call, logs each one through `devteam autopilot defer --from-hook`
# and tells the agent to apply skills/shared/autopilot/SKILL.md § Decision Policy:
#   1. a question tool — Claude Code AskUserQuestion, Codex request_user_input(_async), opencode `question`
#      (sent as AskUserQuestion): exit 2 with `[DEVTEAM:AUTOPILOT] Logged as D-nnn. …`
#   2. a shell command whose shape is push, merge, publish, release, deploy or destructive and that the
#      run's `authorizations` do not cover (`git push` unless push is authorized; `gh pr create` unless
#      draft-pr is authorized and the command has `--draft`; everything else always). The shape list is
#      `SHAPES` in scripts/lib/autopilot_guard.py — the one place — and is defence in depth: the skill is
#      the policy.
# Runs before 06-session-waiting.sh, which raises nothing while a run is active. Without an active run
# for the session: silent, exit 0. This runs on EVERY tool call, so the gates are a bash string test and
# a find; python forks only past both. The dispatcher propagates exit 2, and the opencode plugin turns it
# into a thrown Error.
set -uo pipefail

INPUT="$(cat)"
QUESTION_RE='"tool_name"[[:space:]]*:[[:space:]]*"(AskUserQuestion|request_user_input(_async)?)"'
SHELL_RE='"(tool_name|tool)"[[:space:]]*:[[:space:]]*"(Bash|bash|exec_command|shell|local_shell)"'
# Anything that could be one of the shapes; the guard decides. Words, not the whole shape list.
SHAPE_RE='(push|merge|publish|release|deploy|upload|apply|destroy|reset|branch|rm|delete|create|helm|kubectl|vercel|firebase|wrangler|flyctl|serverless|sls|rollout|rollback|upgrade)'
if [[ "$INPUT" =~ $QUESTION_RE ]]; then
    :
elif [[ "$INPUT" =~ $SHELL_RE ]] && [[ "$INPUT" =~ $SHAPE_RE ]]; then
    :
else
    exit 0
fi

# shellcheck source=scripts/hooks/lib/autopilot.sh
. "$(cd "$(dirname "${BASH_SOURCE[0]}")/../lib" && pwd)/autopilot.sh"
devteam_autopilot_init || exit 0
devteam_autopilot_maybe_live || exit 0
REASON="$(printf '%s' "$INPUT" | devteam_autopilot_guard pre-tool)"
[ -n "$REASON" ] || exit 0
printf '%s\n' "$REASON" >&2
exit 2
