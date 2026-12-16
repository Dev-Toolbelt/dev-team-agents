#!/usr/bin/env bash
# PreCompact hook — flushes session-summary before context is compacted.
# Mirrors the logic of stop/01-session-summary.sh so that in-progress work
# is captured even when the conversation is compacted mid-session.

# Prevent WSL from loading /etc/bash.bashrc (and its start-systemd-namespace
# call) for every bash sub-process spawned by this script.
unset BASH_ENV ENV

set -euo pipefail

# `python3` resolves to a working Python 3.9+ on Windows Git Bash too (see the file).
_dta_py="$(dirname "${BASH_SOURCE[0]}")/../lib/python.sh"
# shellcheck source=../lib/python.sh
[ -f "$_dta_py" ] && . "$_dta_py"

# The payload is read once, first: the shown-set reset below and the checkpoint helper both need it.
_payload="$(cat 2>/dev/null || true)"

# A compaction takes the delivered recall pointers and hints out of the context, so the compacting
# session's shown-set is cleared and they can be delivered again (ADR-0109). Only that session's
# `.context-shown-<id>`; the queue of pending hints is left alone. Claude Code and Codex send
# `session_id` in the PreCompact payload, opencode's plugin builds one with `session_id`. Fails open.
(
    # shellcheck source=scripts/hooks/lib/context-hints.sh
    . "$(dirname "${BASH_SOURCE[0]}")/lib/context-hints.sh" 2>/dev/null || exit 0
    _session="$(devteam_hints_session_id "$_payload")"
    [ -n "$_session" ] || exit 0
    devteam_hints_init || exit 0
    rm -f -- "${CH_STATE_DIR}/.context-shown-${_session}"
) >/dev/null 2>&1 || true

# An unattended workflow session (ADR-0073) writes no session summary, so a compaction in the
# middle of a long step must not wait for one. Same variable and reasoning as in `stop.sh`.
[ "${DEVTEAM_UNATTENDED_RUN:-}" = "1" ] && exit 0

git rev-parse --is-inside-work-tree >/dev/null 2>&1 || exit 0

# A compact is a distinct hand-off even when Git is clean or an earlier compact
# happened today. Do not use exit 2: Codex treats it as a hook failure rather
# than a compact veto. The helper records a bounded pending cycle and exits 0.
_checkpoint="$(dirname "${BASH_SOURCE[0]}")/lib/session-summary-checkpoint.py"
if [ -f "$_checkpoint" ] && command -v python3 >/dev/null 2>&1; then
    printf '%s' "$_payload" | python3 "$_checkpoint" prepare >/dev/null 2>&1 || true
    _aux="$(dirname "${BASH_SOURCE[0]}")/lib/codex-compact-checkpoint.py"
    if [ "${DEVTEAM_COMPACT_CHECKPOINT_AUX:-}" != "1" ] && [ -f "$_aux" ]; then
        printf '%s' "$_payload" | python3 "$_aux" || true
    fi
fi
