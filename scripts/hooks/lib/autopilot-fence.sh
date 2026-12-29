#!/usr/bin/env bash
# autopilot-fence.sh — whether this hook's payload belongs to a fenced session (ADR-0135): one whose forked sprint
# run ended. A hook sourced by the PreToolUse guard and the prompt hook, for every tool call and prompt, so it
# uses bash builtins only and forks nothing: a session of a project with no fence pays a few file tests. It is a
# superset test; `autopilot.fence` decides.
#
#   devteam_autopilot_fenced <payload>   0 when some fence file of the project may name this payload's session
#
# A fence file is named by its session id, so a substring test finds it; `any.*` (an id that is not a safe file
# name) always passes. The project is found without git: up from the hook's cwd, $CLAUDE_PROJECT_DIR or the
# payload's "cwd" to `.git`, following a linked worktree's `gitdir:` line to the main checkout.

_devteam_autopilot_fences_of() {
    local dir="$1" line state file name
    while [ -n "$dir" ] && [ ! -e "$dir/.git" ]; do
        case "$dir" in */*) dir="${dir%/*}" ;; *) return 1 ;; esac
    done
    [ -n "$dir" ] || return 1
    if [ -f "$dir/.git" ]; then
        IFS= read -r line < "$dir/.git" || [ -n "$line" ] || return 1
        line="${line%$'\r'}"
        line="${line#gitdir: }"
        case "$line" in
            */.git/worktrees/*) line="${line%/.git/worktrees/*}" ;;
            *) return 1 ;;
        esac
        case "$line" in /*|[A-Za-z]:*) dir="$line" ;; *) dir="$dir/$line" ;; esac
    fi
    state="$dir/.dev-team-agents/user-data"
    file="$dir/.dev-team-agents/state-dir"
    if [ -f "$file" ]; then
        IFS= read -r line < "$file" || [ -n "$line" ] || line=""
        line="${line%$'\r'}"
        [ -z "$line" ] || state="$line"
    fi
    for file in "$state"/autopilot-runs/fences/*.json; do
        [ -f "$file" ] || continue
        name="${file##*/}"
        name="${name%.json}"
        case "$name" in any.*) return 0 ;; esac
        case "$2" in *"$name"*) return 0 ;; esac
    done
    return 1
}

devteam_autopilot_fenced() {
    local cwd="" candidate
    if [[ "$1" =~ \"cwd\"[[:space:]]*:[[:space:]]*\"([^\"\\]+)\" ]]; then
        cwd="${BASH_REMATCH[1]}"
    fi
    for candidate in "$PWD" "${CLAUDE_PROJECT_DIR:-}" "$cwd"; do
        [ -n "$candidate" ] && [ -d "$candidate" ] || continue
        _devteam_autopilot_fences_of "$candidate" "$1" && return 0
    done
    return 1
}
