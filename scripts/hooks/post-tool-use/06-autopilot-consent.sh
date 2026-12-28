#!/usr/bin/env bash
# PostToolUse sub-script: the user's own answer to the question tool arms autopilot when the option they
# chose is exactly one of the canonical `Autopilot — …` labels (`CHOSEN_LABELS` in
# scripts/lib/devteam/autopilot.py, ADR-0089), and records the authorizations that label grants; any other
# answer to a question that offered one disarms the session. `devteam autopilot arm` reads only the
# structured answer to the exact questions in `tool_input.questions`.
#   Claude Code  AskUserQuestion          (PostToolUse matcher)
#   Codex        request_user_input(_async)
#   opencode     the `question` tool, which the plugin forwards from `tool.execute.after` as
#                AskUserQuestion with its args as `tool_input` and the answer text in `output`
# Runs after every question tool, so bash gates first: the tool name, and the word `Autopilot` somewhere
# in the payload (the question's own options carry it). No other tool forks python. A marker in some other
# tool's output never arms: only the question tools' answers are read. Exits 0 always.
unset BASH_ENV ENV
set -uo pipefail

if [ -f /dev/stdin ]; then INPUT="$(</dev/stdin)"; else INPUT="$(cat)"; fi
QUESTION_RE='"tool_name"[[:space:]]*:[[:space:]]*"(AskUserQuestion|(functions\.)?request_user_input(_async)?)"'
[[ "$INPUT" =~ $QUESTION_RE ]] || exit 0
case "$INPUT" in *Autopilot*|*"Integrate reviewed sprint"*) ;; *) exit 0 ;; esac

# shellcheck source=scripts/hooks/lib/autopilot.sh
. "$(cd "$(dirname "${BASH_SOURCE[0]}")/../lib" && pwd)/autopilot.sh"
devteam_autopilot_init "$INPUT" || exit 0
[ -f "$AP_CLI" ] || exit 0
printf '%s' "$INPUT" | python3 "$AP_CLI" autopilot arm --project-root "$AP_ROOT" --provider "$(devteam_autopilot_provider)" --json >/dev/null 2>&1
# The same trusted answer may grant one parent sprint orchestration. It is stored separately: an
# orchestration choice never arms the parent as an ordinary Autopilot run.
printf '%s' "$INPUT" | devteam_autopilot_guard sprint-consent >/dev/null 2>&1
exit 0
