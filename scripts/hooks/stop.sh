#!/usr/bin/env bash
# Dispatcher for all Stop hooks.
# Captures the Claude Code hook payload from stdin and makes it available to
# sub-scripts via the DEVTEAM_HOOK_PAYLOAD env var (path to a temp JSON file).
# Runs each sub-script in alphabetical order; a non-zero exit from any
# sub-script is propagated.

# Prevent WSL from loading /etc/bash.bashrc (and its start-systemd-namespace
# call) for every bash sub-process spawned by this dispatcher.
unset BASH_ENV ENV

set -euo pipefail

# `python3` resolves to a working Python 3.9+ on Windows Git Bash too (see the file).
_dta_py="$(dirname "${BASH_SOURCE[0]}")/../lib/python.sh"
# shellcheck source=../lib/python.sh
[ -f "$_dta_py" ] && . "$_dta_py"

# Capture hook payload from stdin before dispatching to sub-scripts.
HOOK_TMP=$(mktemp "${TMPDIR:-/tmp}/devteam-stop-payload.XXXXXX")
cat > "$HOOK_TMP" || true
export DEVTEAM_HOOK_PAYLOAD="$HOOK_TMP"
trap 'rm -f "$HOOK_TMP"' EXIT

# Fast-path: compute git state once here so sub-scripts 01–05 can skip
# expensive checks when nothing relevant changed in this session.
# DEVTEAM_NO_CHANGES=1 means: no staged/unstaged changes AND no commits today.
DEVTEAM_NO_CHANGES=0
if git rev-parse --is-inside-work-tree &>/dev/null 2>&1; then
    if git diff --quiet 2>/dev/null && git diff --cached --quiet 2>/dev/null; then
        TODAY=$(date +%Y-%m-%d)
        if ! git log --oneline --since="${TODAY} 00:00:00" --format="%h" 2>/dev/null | grep -q .; then
            DEVTEAM_NO_CHANGES=1
        fi
    fi
fi
export DEVTEAM_NO_CHANGES

# Touched-path set, computed once here so sub-scripts 02/02b/03/03b do not each
# re-fork `git status` + `git log`. Only worth computing when something changed —
# with DEVTEAM_NO_CHANGES=1 every consumer exits at its own fast path anyway.
# Sub-scripts fall back to computing it themselves when run standalone.
LIB_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/lib" 2>/dev/null && pwd)" || LIB_DIR=""
DEVTEAM_TOUCHED_PATHS=""
DEVTEAM_TOUCHED_COMPUTED=0
if [ "$DEVTEAM_NO_CHANGES" = "0" ] && [ -f "$LIB_DIR/touched-paths.sh" ]; then
    # shellcheck source=scripts/hooks/lib/touched-paths.sh
    . "$LIB_DIR/touched-paths.sh"
    DEVTEAM_TOUCHED_PATHS="$(devteam_compute_touched_paths || true)"
    DEVTEAM_TOUCHED_COMPUTED=1
fi
export DEVTEAM_TOUCHED_PATHS DEVTEAM_TOUCHED_COMPUTED

HOOKS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/stop" && pwd)"
EXIT_CODE=0

# Only files matching the documented sub-script convention are executed:
# NN-name.sh or NNx-name.sh (see CLAUDE.md, "Stop Hook Sub-script Convention").
# Drafts, backups (02-foo.sh.bak), notes.sh and half-finished files are ignored
# instead of being auto-run — a non-zero exit from a stray file would otherwise
# surface to the user on every Stop.
SUBSCRIPT_RE='^[0-9]{2}[a-z]?-[a-z0-9]([a-z0-9-]*[a-z0-9])?\.sh$'

# An unattended workflow session (ADR-0073, `interaction-patterns` § Unattended Run) closes with
# its result marker as the last line of its last message. A Stop block would add a turn after it,
# asking for a session summary that run is told not to write, and the engine would read a finished
# step as failed. So in that run only the `00-` session bookkeeping runs and nothing blocks. The
# variable is set by `devteam workflow run` on the provider process, which is the parent of this
# hook: a shell the agent starts cannot set it for the dispatcher.
UNATTENDED_RUN=0
[ "${DEVTEAM_UNATTENDED_RUN:-}" = "1" ] && UNATTENDED_RUN=1
# An autopilot continuation (stop/98-autopilot-continue.sh, ADR-0089) is the one block that survives
# `stop_hook_active`: `devteam autopilot stop-check` owns that loop and ends the run at its caps.
AUTOPILOT_BLOCK=0

for script in "$HOOKS_DIR"/*.sh; do
    [ -f "$script" ] || continue
    if [ "$UNATTENDED_RUN" = "1" ] && [[ "$(basename "$script")" != 00* ]]; then
        [ -n "${DEVTEAM_HOOK_DEBUG:-}" ] && \
            echo "[devteam:stop] skipped (unattended run): $(basename "$script")" >&2
        continue
    fi
    if [[ ! "$(basename "$script")" =~ $SUBSCRIPT_RE ]]; then
        [ -n "${DEVTEAM_HOOK_DEBUG:-}" ] && \
            echo "[devteam:stop] skipped (name does not match ${SUBSCRIPT_RE}): $(basename "$script")" >&2
        continue
    fi
    SCRIPT_EXIT=0
    [ -n "${DEVTEAM_HOOK_DEBUG:-}" ] && echo "[devteam:stop] running: $(basename "$script")" >&2
    env -u BASH_ENV -u ENV bash "$script" || SCRIPT_EXIT=$?
    [ -n "${DEVTEAM_HOOK_DEBUG:-}" ] && echo "[devteam:stop] exit ${SCRIPT_EXIT}: $(basename "$script")" >&2
    [ "$SCRIPT_EXIT" -eq 2 ] && [ "$(basename "$script")" = "98-autopilot-continue.sh" ] && AUTOPILOT_BLOCK=1
    # First non-zero exit wins, except that exit 2 (a refusal) is never masked by an earlier
    # exit 1 from another sub-script.
    if [ "$SCRIPT_EXIT" -ne 0 ] && { [ "$EXIT_CODE" -eq 0 ] || { [ "$SCRIPT_EXIT" -eq 2 ] && [ "$EXIT_CODE" -ne 2 ]; }; }; then
        EXIT_CODE=$SCRIPT_EXIT
    fi
done

# A Stop block re-runs the turn with `stop_hook_active: true`. The sub-scripts still run and
# still print their message, but a condition the turn cannot clear must not block again forever.
if [ "$EXIT_CODE" -eq 2 ] && [ "$AUTOPILOT_BLOCK" = "0" ] && grep -Eq '"stop_hook_active"[[:space:]]*:[[:space:]]*true' "$HOOK_TMP" 2>/dev/null; then
    EXIT_CODE=0
fi

# Bookkeeping never holds an unattended run open, whatever it exited with.
[ "$UNATTENDED_RUN" = "1" ] && EXIT_CODE=0

exit $EXIT_CODE
