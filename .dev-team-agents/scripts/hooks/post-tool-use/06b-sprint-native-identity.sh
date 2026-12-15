#!/usr/bin/env bash
# Capture the native Codex fork -> wait -> read identity chain for a prepared sprint intent.
# Only provider tool results can write the mapping; prompt text and shell output are ignored.
unset BASH_ENV ENV
set -uo pipefail

INPUT="$(cat)"
case "$INPUT" in
  *fork_thread*|*wait_threads*|*read_thread*) ;;
  *) exit 0 ;;
esac

# shellcheck source=scripts/hooks/lib/autopilot.sh
. "$(cd "$(dirname "${BASH_SOURCE[0]}")/../lib" && pwd)/autopilot.sh"
devteam_autopilot_init "$INPUT" || exit 0
printf '%s' "$INPUT" | devteam_autopilot_guard sprint-native >/dev/null 2>&1
exit 0
