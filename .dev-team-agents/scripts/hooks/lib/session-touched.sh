#!/usr/bin/env bash
# Per-session record of the repo-relative paths a session edited. Sourced, not dispatched.
#
# `git status` and today's commits describe the whole checkout, so with two sessions in one
# checkout each is blamed for the other's files. The record is what each session did:
# 05-session-touched.sh appends every edit's target after the edit tool ran, and a Stop
# sub-script removes from the checkout-wide set the paths only OTHER sessions recorded.
# A path nobody recorded (a shell edit, a capped record) stays in the set.
#
#   devteam_session_touched_record <session> <tree-root> <path>...
#   devteam_session_touched_read <session> <tree-root>     this session's paths, one per line;
#                                                          returns 1 when it has no record there
#   devteam_session_touched_others <session> <tree-root>   the union of every other session's paths
#                                                          for that tree
#   devteam_session_touched_session <payload>              the session to record under: the payload's
#                                                          `root_session_id` (opencode sends it for a
#                                                          subagent's child session) when it is a valid
#                                                          id, else its own session id, else ""
#   devteam_session_touched_state_dir <tree-root>          the machine-local state dir ("" if none)
#   devteam_session_touched_prune_markers <tree-root>      drop old per-session warn-once markers
#
# Records live in `.session-touched/` in the machine-local state dir of the main checkout (a
# dot-prefixed name, so paths.is_machine_local_record() already classifies it), one file per
# session. A linked worktree's file is named `<session>@<tree>`, <tree> derived from the
# worktree's path, as in warn-once.sh: a path edited in one tree means nothing in another. A
# symlinked directory or file is never read or written: a cloned repository could commit one
# pointing at a file of the user's. Files untouched for DEVTEAM_SESSION_TOUCHED_TTL_DAYS days are
# removed when a new one is created; nothing else in the directory is ever deleted.
#
# Every function returns 0 (or 1 from _read for "no record") and prints nothing on failure.

# shellcheck source=scripts/hooks/lib/data-dirs.sh
. "$(dirname "${BASH_SOURCE[0]}")/data-dirs.sh"
# shellcheck source=scripts/hooks/lib/context-hints.sh
. "$(dirname "${BASH_SOURCE[0]}")/context-hints.sh"

DEVTEAM_SESSION_TOUCHED_DIR_NAME=".session-touched"
DEVTEAM_SESSION_TOUCHED_MAX_BYTES=262144
DEVTEAM_SESSION_TOUCHED_MAX_PATH=512
DEVTEAM_SESSION_TOUCHED_MAX_RECORDS=200
DEVTEAM_SESSION_TOUCHED_TTL_DAYS="${DEVTEAM_SESSION_TOUCHED_TTL_DAYS:-7}"

# The opencode plugin builds the payload with `JSON.stringify({ sessionID, root_session_id, tool, ... })`,
# so the id sits right after `sessionID`, at the very start. Only that spot is read: a
# `root_session_id` key anywhere else (inside `args`, `tool_input`, a file's content) is data.
_DEVTEAM_ST_ROOT_RE='^\{"sessionID":"[A-Za-z0-9][A-Za-z0-9._-]{0,127}","root_session_id":"([A-Za-z0-9][A-Za-z0-9._-]{0,127})"'

devteam_session_touched_session() {
    local head="${1:0:600}"
    if [[ "$head" =~ $_DEVTEAM_ST_ROOT_RE ]]; then
        printf '%s' "${BASH_REMATCH[1]}"
        return 0
    fi
    devteam_hints_session_id "$1"
}

# The tree's real root, its main checkout's real root and the state dir, as three lines; nothing on failure.
_devteam_st_roots() {
    local root="$1" common main state
    [ -n "$root" ] || return 0
    common="$(git -C "$root" rev-parse --git-common-dir 2>/dev/null)" || return 0
    common="$(cd "$root" 2>/dev/null && cd "$common" 2>/dev/null && pwd -P)" || return 0
    main="$(cd "$common/.." 2>/dev/null && pwd -P)" || return 0
    root="$(cd "$root" 2>/dev/null && pwd -P)" || return 0
    state="$(devteam_state_dir "$main" 2>/dev/null || true)"
    [ -n "$state" ] || return 0
    printf '%s\n%s\n%s\n' "$root" "$main" "$state"
}

devteam_session_touched_state_dir() {
    _devteam_st_roots "$1" | sed -n 3p
}

# The tree's record-name suffix: empty for the main checkout, `@<hash>` for a linked worktree.
_devteam_st_tree_suffix() {
    local roots root main tree
    roots="$(_devteam_st_roots "$1")"
    [ -n "$roots" ] || return 1
    root="$(printf '%s\n' "$roots" | sed -n 1p)"
    main="$(printf '%s\n' "$roots" | sed -n 2p)"
    [ "$root" = "$main" ] && return 0
    tree="$(printf '%s' "$root" | git hash-object --stdin 2>/dev/null | cut -c1-12)"
    [ -n "$tree" ] || return 1
    printf '@%s' "$tree"
}

# The record file for <session> in the tree at <tree-root>; prints nothing when it cannot be placed.
_devteam_st_file() {
    local session="$1" root="$2" state suffix
    [[ "$session" =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$ ]] || return 0
    state="$(devteam_session_touched_state_dir "$root")"
    [ -n "$state" ] || return 0
    suffix="$(_devteam_st_tree_suffix "$root")" || return 0
    printf '%s/%s/%s%s' "$state" "$DEVTEAM_SESSION_TOUCHED_DIR_NAME" "$session" "$suffix"
}

# Only plain repo-relative paths are recorded: no control characters, no absolute or parent-relative path.
_devteam_st_path_ok() {
    local p="$1"
    [ -n "$p" ] && [ "${#p}" -le "$DEVTEAM_SESSION_TOUCHED_MAX_PATH" ] || return 1
    case "$p" in /* | ../* | */../* | */.. | ..) return 1 ;; esac
    [ "$(printf '%s' "$p" | LC_ALL=C tr -d '\000-\037\177'; printf x)" = "${p}x" ] || return 1
    return 0
}

# Our own files older than the TTL: records in <dir> (or markers, with a name pattern) — nothing else.
_devteam_st_prune() {
    local dir="$1" pattern="$2"
    [[ "$DEVTEAM_SESSION_TOUCHED_TTL_DAYS" =~ ^[0-9]+$ ]] || return 0
    [ -d "$dir" ] && [ ! -L "$dir" ] || return 0
    find "$dir" -maxdepth 1 -type f -name "$pattern" -mtime "+$DEVTEAM_SESSION_TOUCHED_TTL_DAYS" -exec rm -f {} + 2>/dev/null
    return 0
}

devteam_session_touched_prune_markers() {
    local state
    state="$(devteam_session_touched_state_dir "$1")"
    [ -n "$state" ] && _devteam_st_prune "$state" '.adr-scope-warned.*'
    return 0
}

devteam_session_touched_record() {
    local session="$1" root="$2" file dir p fresh=0 size
    shift 2
    file="$(_devteam_st_file "$session" "$root")"
    [ -n "$file" ] || return 0
    dir="$(dirname "$file")"
    [ -L "$dir" ] && return 0
    [ -L "$file" ] && return 0
    [ -d "$file" ] && return 0
    mkdir -p "$dir" 2>/dev/null || return 0
    [ -L "$dir" ] && return 0
    [ -f "$file" ] || fresh=1
    [ "$fresh" = "1" ] && _devteam_st_prune "$dir" '[A-Za-z0-9]*'
    size=0
    [ -f "$file" ] && size="$(wc -c <"$file" | tr -d ' ')"
    [ "${size:-0}" -lt "$DEVTEAM_SESSION_TOUCHED_MAX_BYTES" ] 2>/dev/null || return 0
    for p in "$@"; do
        p="${p#./}"
        _devteam_st_path_ok "$p" || continue
        [ -f "$file" ] && grep -qxF -- "$p" "$file" 2>/dev/null && continue
        printf '%s\n' "$p" >>"$file" 2>/dev/null || true
    done
    return 0
}

_devteam_st_cat() {
    [ -f "$1" ] && [ ! -L "$1" ] || return 0
    head -c "$DEVTEAM_SESSION_TOUCHED_MAX_BYTES" "$1" 2>/dev/null
    return 0
}

devteam_session_touched_read() {
    local file
    file="$(_devteam_st_file "$1" "$2")"
    [ -n "$file" ] && [ -f "$file" ] && [ ! -L "$file" ] && [ ! -L "$(dirname "$file")" ] || return 1
    _devteam_st_cat "$file"
}

devteam_session_touched_others() {
    local session="$1" root="$2" own dir suffix f name seen=0
    own="$(_devteam_st_file "$session" "$root")"
    [ -n "$own" ] || return 0
    dir="$(dirname "$own")"
    [ -d "$dir" ] && [ ! -L "$dir" ] || return 0
    suffix="$(_devteam_st_tree_suffix "$root")" || return 0
    for f in "$dir"/*; do
        [ "$f" != "$own" ] || continue
        [ -f "$f" ] && [ ! -L "$f" ] || continue
        name="$(basename "$f")"
        if [ -n "$suffix" ]; then
            case "$name" in *"$suffix") ;; *) continue ;; esac
        else
            case "$name" in *@*) continue ;; esac
        fi
        seen=$((seen + 1))
        [ "$seen" -le "$DEVTEAM_SESSION_TOUCHED_MAX_RECORDS" ] || break
        _devteam_st_cat "$f"
    done
    return 0
}
