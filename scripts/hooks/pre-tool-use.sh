#!/usr/bin/env bash
# Dispatcher for all PreToolUse hooks.
# Reads stdin once (Claude Code sends hook JSON here) and pipes it to each sub-script.
# Sub-scripts run in alphabetical order; a non-zero exit from any sub-script is propagated (exit 2 wins over exit 1).
# The first exit 2 (a refusal) stops the run: the call is not going to happen, so the sub-scripts after it have
# nothing to record, and the provider's hook timeout (opencode 20 s) is not spent on them while the refusal waits.

# Prevent WSL from loading /etc/bash.bashrc (and its start-systemd-namespace
# call) for every bash sub-process spawned by this dispatcher.
unset BASH_ENV ENV

set -euo pipefail

# `python3` resolves to a working Python 3.9+ on Windows Git Bash too (see the file).
# A process start costs tens of milliseconds on Windows, so paths and names are cut with parameter
# expansion here, never with `dirname` or `basename` (both separators: opencode passes Windows paths).
_DIR="${BASH_SOURCE[0]%[/\\]*}"
[ "$_DIR" != "${BASH_SOURCE[0]}" ] || _DIR=.
# shellcheck source=../lib/python.sh
[ -f "$_DIR/../lib/python.sh" ] && . "$_DIR/../lib/python.sh"

HOOKS_DIR="$(cd "$_DIR/pre-tool-use" && pwd)"
INPUT=$(cat)
# The payload is fed to each sub-script from a file, never through a pipe: a
# sub-script that exits without reading stdin would otherwise kill the writer
# with SIGPIPE (141) on payloads larger than the pipe buffer.
INPUT_FILE=$(mktemp "${TMPDIR:-/tmp}/devteam-hook-input.XXXXXX")
trap 'rm -f "$INPUT_FILE"' EXIT
printf '%s\n' "$INPUT" > "$INPUT_FILE"
EXIT_CODE=0

# Only files matching the documented sub-script convention are executed:
# NN-name.sh or NNx-name.sh (see CLAUDE.md, "PreToolUse Hook Sub-script
# Convention"). Drafts, backups and half-finished files are ignored instead of
# being auto-run on every single tool call.
SUBSCRIPT_RE='^[0-9]{2}[a-z]?-[a-z0-9]([a-z0-9-]*[a-z0-9])?\.sh$'

for script in "$HOOKS_DIR"/*.sh; do
    [ -f "$script" ] || continue
    name="${script##*/}"
    if [[ ! "$name" =~ $SUBSCRIPT_RE ]]; then
        [ -n "${DEVTEAM_HOOK_DEBUG:-}" ] && \
            echo "[devteam:pre-tool-use] skipped (name does not match ${SUBSCRIPT_RE}): $name" >&2
        continue
    fi
    SCRIPT_EXIT=0
    [ -n "${DEVTEAM_HOOK_DEBUG:-}" ] && echo "[devteam:pre-tool-use] running: $name" >&2
    # BASH_ENV and ENV are unset above, so a plain child is clean without an `env -u` process.
    bash "$script" < "$INPUT_FILE" || SCRIPT_EXIT=$?
    [ -n "${DEVTEAM_HOOK_DEBUG:-}" ] && echo "[devteam:pre-tool-use] exit ${SCRIPT_EXIT}: $name" >&2
    # First non-zero exit wins, except that exit 2 (a refusal) is never masked by an earlier
    # exit 1 from another sub-script.
    if [ "$SCRIPT_EXIT" -ne 0 ] && { [ "$EXIT_CODE" -eq 0 ] || { [ "$SCRIPT_EXIT" -eq 2 ] && [ "$EXIT_CODE" -ne 2 ]; }; }; then
        EXIT_CODE=$SCRIPT_EXIT
    fi
    [ "$SCRIPT_EXIT" -eq 2 ] && break
done

exit $EXIT_CODE
