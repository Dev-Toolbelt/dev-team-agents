#!/usr/bin/env bash
# autopilot-prime.sh — print the re-prime lines of the session's active autopilot run (ADR-0089), at most five
# (`devteam autopilot prime`). Called by session-start.sh on source=compact|resume (Claude Code, Codex), which
# queues each line on the context-hints channel, and by the opencode plugin from
# `experimental.session.compacting`. The payload (session id) is read from stdin. Silent when no run is
# active for the session or outside a bound project. Exits 0 always.
unset BASH_ENV ENV
set -uo pipefail

INPUT="$(cat 2>/dev/null)" || INPUT=""
# shellcheck source=scripts/hooks/lib/autopilot.sh
. "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib/autopilot.sh"
devteam_autopilot_init "$INPUT" || exit 0
if [ -f "${AP_STATE_DIR}/sprint-orchestrations/security.json" ]; then
    SPRINT_PRIME="$(printf '%s' "$INPUT" | devteam_autopilot_guard sprint-prime)"
    if [ -n "$SPRINT_PRIME" ]; then
        printf '%s\n' "$SPRINT_PRIME"
    fi
fi
devteam_autopilot_maybe_live || exit 0
printf '%s' "$INPUT" | devteam_autopilot_guard prime
exit 0
