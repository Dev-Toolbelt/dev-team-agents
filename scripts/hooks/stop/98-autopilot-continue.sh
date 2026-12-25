#!/usr/bin/env bash
# Stop sub-script: while an autopilot run is active, a Stop becomes "continue" (ADR-0089). The payload goes
# to `devteam autopilot stop-check`; when it says block, the reason (it starts `[DEVTEAM:AUTOPILOT]`) is
# printed on stderr and the script exits 2, which every provider reads as "keep going". stop-check ends the
# run itself on expiry, budget or its caps, and that Stop blocks once more so the session prints the report
# and asks what comes next (not for a run of an orchestration). It never blocks for a paused or already
# ended run, a run of another session, a fresh `devteam autopilot wait` signal (at most 300 s old, consumed by the stop it allows; a second delivery of that same stop is allowed too), or a last
# message whose last non-blank line is the waiting marker (`[//]: # (autopilot: waiting)`, or the older
# `<!-- autopilot: waiting -->`); such a stop is counted on the run and shown in the report.
# Runs even when other Stop scripts ran: stop.sh runs every sub-script, and an exit 2 from this one is kept
# when the payload says `stop_hook_active` (stop.sh), because stop-check owns the loop caps. A workflow run
# (DEVTEAM_UNATTENDED_RUN) never reaches this script: stop.sh skips everything but the 00- tier there.
# Silent and exit 0 without a live run. The payload is the file stop.sh captured, else stdin.
unset BASH_ENV ENV
set -uo pipefail

PAYLOAD_FILE="${DEVTEAM_HOOK_PAYLOAD:-}"
if [ -n "$PAYLOAD_FILE" ] && [ -f "$PAYLOAD_FILE" ]; then
    INPUT="$(cat "$PAYLOAD_FILE" 2>/dev/null)"
else
    INPUT="$(cat 2>/dev/null)"
fi

# shellcheck source=scripts/hooks/lib/autopilot.sh
. "$(cd "$(dirname "${BASH_SOURCE[0]}")/../lib" && pwd)/autopilot.sh"
devteam_autopilot_init "$INPUT" || exit 0
if [ -f "${AP_STATE_DIR}/sprint-orchestrations/security.json" ]; then
    SPRINT_REASON="$(printf '%s' "$INPUT" | devteam_autopilot_guard sprint-stop)"
    if [ -n "$SPRINT_REASON" ]; then
        printf '%s\n' "$SPRINT_REASON" >&2
        exit 2
    fi
fi
devteam_autopilot_maybe_live || exit 0
REASON="$(printf '%s' "$INPUT" | devteam_autopilot_guard stop)"
[ -n "$REASON" ] || exit 0
printf '%s\n' "$REASON" >&2
exit 2
