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
_ST_LIB_DIR="${BASH_SOURCE[0]%[/\\]*}"
[ "$_ST_LIB_DIR" != "${BASH_SOURCE[0]}" ] || _ST_LIB_DIR=.
. "$_ST_LIB_DIR/data-dirs.sh"
# shellcheck source=scripts/hooks/lib/context-hints.sh
. "$_ST_LIB_DIR/context-hints.sh"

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

# The tree's real root, its main checkout's real root and the state dir, in _ST_ROOT, _ST_MAIN and
# _ST_STATE; 1 on failure. Remembered for the last tree asked about: every function below needs them.
_ST_KEY=""
_devteam_st_roots() {
    local root="$1" common
    [ -n "$root" ] || return 1
    [ "$root" != "$_ST_KEY" ] || return 0
    _ST_KEY=""
    common="$(git -C "$root" rev-parse --git-common-dir 2>/dev/null)" || return 1
    case "$common" in
        /* | [A-Za-z]:*) ;;
        *) common="$root/$common" ;;
    esac
    devteam_realdir_var "$common" || return 1
    devteam_realdir_var "$DT_DIR/.." || return 1
    _ST_MAIN="$DT_DIR"
    devteam_realdir_var "$root" || return 1
    _ST_ROOT="$DT_DIR"
    devteam_state_dir_var "$_ST_MAIN" 2>/dev/null || true
    _ST_STATE="$DT_DIR"
    [ -n "$_ST_STATE" ] || return 1
    _ST_SUFFIX=""
    if [ "$_ST_ROOT" != "$_ST_MAIN" ]; then
        _ST_SUFFIX="$(printf '%s' "$_ST_ROOT" | git hash-object --stdin 2>/dev/null)"
        [ -n "$_ST_SUFFIX" ] && _ST_SUFFIX="@${_ST_SUFFIX:0:12}"
    fi
    _ST_KEY="$root"
}

devteam_session_touched_state_dir() {
    _devteam_st_roots "$1" || return 0
    printf '%s\n' "$_ST_STATE"
}

# The record file for <session> in the tree at <tree-root>, in _ST_FILE ("" when it cannot be placed).
# The name's suffix is empty for the main checkout, `@<hash>` for a linked worktree.
_devteam_st_file() {
    local session="$1" root="$2"
    _ST_FILE=""
    [[ "$session" =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$ ]] || return 0
    _devteam_st_roots "$root" || return 0
    [ "$_ST_ROOT" = "$_ST_MAIN" ] || [ -n "$_ST_SUFFIX" ] || return 0
    _ST_FILE="$_ST_STATE/$DEVTEAM_SESSION_TOUCHED_DIR_NAME/$session$_ST_SUFFIX"
}

# Only plain repo-relative paths are recorded: no control characters, no absolute or parent-relative path.
_devteam_st_path_ok() {
    local p="$1"
    [ -n "$p" ] && [ "${#p}" -le "$DEVTEAM_SESSION_TOUCHED_MAX_PATH" ] || return 1
    case "$p" in /* | ../* | */../* | */.. | ..) return 1 ;; esac
    case "${BASH_VERSINFO[5]:-}" in
        *-msys* | *-cygwin*) case "$p" in [A-Za-z]:*) return 1 ;; esac ;;
    esac
    local LC_ALL=C
    case "$p" in *[$'\001'-$'\037'$'\177']*) return 1 ;; esac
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
    _devteam_st_file "$session" "$root"
    file="$_ST_FILE"
    [ -n "$file" ] || return 0
    dir="${file%/*}"
    [ -L "$dir" ] && return 0
    [ -L "$file" ] && return 0
    [ -d "$file" ] && return 0
    mkdir -p "$dir" 2>/dev/null || return 0
    [ -L "$dir" ] && return 0
    [ -f "$file" ] || fresh=1
    [ "$fresh" = "1" ] && _devteam_st_prune "$dir" '[A-Za-z0-9]*'
    size=0
    [ -f "$file" ] && size="$(wc -c <"$file")"
    size="${size//[[:space:]]/}"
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
    _devteam_st_file "$1" "$2"
    file="$_ST_FILE"
    [ -n "$file" ] && [ -f "$file" ] && [ ! -L "$file" ] && [ ! -L "${file%/*}" ] || return 1
    _devteam_st_cat "$file"
}

devteam_session_touched_others() {
    local session="$1" root="$2" own dir suffix f name seen=0
    _devteam_st_file "$session" "$root"
    own="$_ST_FILE"
    [ -n "$own" ] || return 0
    dir="${own%/*}"
    [ -d "$dir" ] && [ ! -L "$dir" ] || return 0
    suffix="$_ST_SUFFIX"
    for f in "$dir"/*; do
        [ "$f" != "$own" ] || continue
        [ -f "$f" ] && [ ! -L "$f" ] || continue
        name="${f##*/}"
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
