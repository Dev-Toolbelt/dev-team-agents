#!/usr/bin/env bash
# PostToolUse sub-script: the user's own answer to the question tool arms autopilot when the option they
# chose starts with `Autopilot` (ADR-0086, chosen activation): `devteam autopilot arm` reads the answer.
#   Claude Code  AskUserQuestion          (PostToolUse matcher)
#   Codex        request_user_input(_async)
#   opencode     the `question` tool, which the plugin forwards from `tool.execute.after` as
#                AskUserQuestion with the answer text in `output`
# Runs after every question tool, so bash gates first: the tool name, and the word `Autopilot` somewhere
# in the payload (the question's own options carry it). No other tool forks python. A marker in some other
# tool's output never arms: only the question tools' answers are read. Exits 0 always.
unset BASH_ENV ENV
set -uo pipefail

INPUT="$(cat)"
QUESTION_RE='"tool_name"[[:space:]]*:[[:space:]]*"(AskUserQuestion|request_user_input(_async)?)"'
[[ "$INPUT" =~ $QUESTION_RE ]] || exit 0
case "$INPUT" in *Autopilot*) ;; *) exit 0 ;; esac

# shellcheck source=scripts/hooks/lib/autopilot.sh
. "$(cd "$(dirname "${BASH_SOURCE[0]}")/../lib" && pwd)/autopilot.sh"
devteam_autopilot_init || exit 0
[ -f "$AP_CLI" ] || exit 0
printf '%s' "$INPUT" | python3 "$AP_CLI" autopilot arm --project-root "$AP_ROOT" --provider "$(devteam_autopilot_provider)" >/dev/null 2>&1
exit 0
