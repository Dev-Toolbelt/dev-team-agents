#!/usr/bin/env bash
# autopilot.sh — the gates every autopilot hook shares (ADR-0089).
#
# Not a hook. Source it, then:
#   devteam_autopilot_init [payload] resolve AP_ROOT (the main checkout), AP_STATE_DIR, AP_CLI and AP_GUARD from the
#                                   hook's cwd, else $CLAUDE_PROJECT_DIR, else the payload's "cwd"; 1 outside a project
#   devteam_autopilot_maybe_live    0 when a run record in this project was written in the last 48 hours and
#                                   is active or paused
#   devteam_autopilot_guard <mode>  run scripts/lib/autopilot_guard.py (stdin passes through); prints nothing on failure
#   devteam_autopilot_provider      the provider the process names (DEVTEAM_PROVIDER), else `auto`
#
# `maybe_live` is a cheap superset test, not a parse: a run lives at most 24 hours past its start and its
# record is rewritten whenever it changes, so a project with no run.json touched in 48 hours, or none whose
# status is active or paused, has no live run and the hook returns before forking python. Whether a run is
# really live is the guard's answer.
#
# `devteam_autopilot_guard pre-tool` has a time budget (PRE_TOOL_BUDGET in the guard): past it the guard ends
# with a stack dump on stdout that begins `Timeout (`, and the caller (05b) refuses the call with the `timed-out`
# mode's message instead of showing the dump.
#
# `devteam_autopilot_guard active` returns the guard's answer (0 active for the payload's session, else 1);
# the other modes return 0 whatever happens. A hook never disturbs the provider and prints only what its
# caller asked.

_AP_LIB_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" 2>/dev/null && pwd)"
# shellcheck source=scripts/hooks/lib/data-dirs.sh
. "${_AP_LIB_DIR}/data-dirs.sh"
# shellcheck source=scripts/lib/python.sh
[ -f "${_AP_LIB_DIR}/../../lib/python.sh" ] && . "${_AP_LIB_DIR}/../../lib/python.sh"

# shellcheck disable=SC2034 # AP_CLI is read by the scripts that source this file
AP_CLI="${_AP_LIB_DIR}/../../cli/devteam"
AP_GUARD="${_AP_LIB_DIR}/../../lib/autopilot_guard.py"
AP_ROOT=""
AP_STATE_DIR=""

# The main checkout of the repository `$1` sits in, on stdout; 1 when it is not in one.
_devteam_autopilot_main_of() {
    [ -n "$1" ] && [ -d "$1" ] || return 1
    (
        cd "$1" 2>/dev/null || exit 1
        common="$(git rev-parse --git-common-dir 2>/dev/null)" || exit 1
        common="$(cd "$common" 2>/dev/null && pwd -P)" || exit 1
        cd "${common}/.." 2>/dev/null && pwd -P
    )
}

devteam_autopilot_init() {
    local candidate main cwd=""
    # Inherited git overrides would read another repository's state (ADR-0043).
    unset GIT_DIR GIT_COMMON_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_OBJECT_DIRECTORY
    command -v python3 >/dev/null 2>&1 || return 1
    if [[ "${1:-}" =~ \"cwd\"[[:space:]]*:[[:space:]]*\"([^\"\\]+)\" ]]; then
        cwd="${BASH_REMATCH[1]}"
    fi
    for candidate in "$PWD" "${CLAUDE_PROJECT_DIR:-}" "$cwd"; do
        main="$(_devteam_autopilot_main_of "$candidate")" || continue
        AP_ROOT="$main"
        AP_STATE_DIR="$(devteam_state_dir "$AP_ROOT")"
        [ -d "$AP_STATE_DIR" ] && return 0
    done
    AP_ROOT=""
    AP_STATE_DIR=""
    return 1
}

devteam_autopilot_maybe_live() {
    local runs="${AP_STATE_DIR}/autopilot-runs" record
    [ -d "$runs" ] || return 1
    while IFS= read -r record; do
        [ -n "$record" ] || continue
        grep -qE '"status": *"(active|paused-by-user)"' "$record" 2>/dev/null && return 0
    done <<EOF
$(find "$runs" -maxdepth 2 -name run.json -mmin -2880 2>/dev/null)
EOF
    return 1
}

# -X utf8: `-I` ignores PYTHONUTF8, and under a legacy code page (Windows cp1252) a payload holding a character
# that page cannot decode would read as empty, so the call would pass unjudged.
devteam_autopilot_guard() {
    [ -f "$AP_GUARD" ] || return 0
    python3 -I -X utf8 "$AP_GUARD" "$1" "$AP_ROOT" 2>/dev/null
}

# The opencode plugin sets DEVTEAM_PROVIDER on every script it spawns; Claude Code and Codex set nothing we
# can trust (a Codex run can inherit CLAUDECODE from the terminal that started it), so they are told apart by
# their payloads.
devteam_autopilot_provider() {
    case "${DEVTEAM_PROVIDER:-}" in
        claude|codex|opencode) printf '%s' "$DEVTEAM_PROVIDER" ;;
        *) printf 'auto' ;;
    esac
}
