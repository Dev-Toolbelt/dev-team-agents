#!/usr/bin/env bash
# autopilot-permission.sh — an approval prompt while an autopilot run is active is logged and DENIED, never
# allowed (ADR-0086). Not a dispatcher: one script, reached from each provider's approval event —
#   Claude Code  `PermissionRequest`: prints {"hookSpecificOutput":{"hookEventName":"PermissionRequest",
#                "decision":{"behavior":"deny","message":"…D-nnn…"}}}
#   Codex        `PermissionRequest`: the same decision shape (unverified in a live session)
#   opencode     the plugin's `permission.ask` hook (and the `permission.asked` event): prints
#                {"status":"deny","id":"D-nnn","message":"…"}, which the plugin sets as `output.status`
# The entry is written through `devteam autopilot defer --from-hook`. Without an active run for the
# session it prints nothing and exits 0: no decision is returned, so the prompt proceeds as today.
# Always exits 0. A bash string gate first, then the cheap run test; python only past both.
unset BASH_ENV ENV
set -uo pipefail

INPUT="$(cat)"
case "$INPUT" in
    *'"PermissionRequest"'*|*'"permission.asked"'*|*'"permission.v2.asked"'*) ;;
    *) exit 0 ;;
esac

# shellcheck source=scripts/hooks/lib/autopilot.sh
. "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib/autopilot.sh"
devteam_autopilot_init "$INPUT" || exit 0
devteam_autopilot_maybe_live || exit 0
printf '%s' "$INPUT" | devteam_autopilot_guard permission
exit 0
