#!/usr/bin/env bash
# PostToolUse sub-script: after a file edit, records the edited path under the session id, so a Stop
# sub-script can tell what each session changed from what the checkout holds (lib/session-touched.sh).
#   Claude Code  Edit|MultiEdit|Write|NotebookEdit   file_path / notebook_path
#   opencode     edit|write|multiedit (filePath), patch (patchText)
#   Codex        apply_patch — `*** Add|Update|Delete File:` and `*** Move to:` headers
# Runs after every edit, so the cheap gates come first: an edit tool in the payload head, then a session
# id. The path is recorded against the tree that contains the edited file, which is not always the
# hook's working directory (an edit into a linked worktree, nested under this tree or not) — but only a
# tree of the same repository as the hook's: another repository's state is never touched. A relative
# path is resolved against the hook's working directory.
# Fail-open: any error or unparseable payload exits 0 and prints nothing.
set -uo pipefail

INPUT="$(head -c 1048577)"
[ "${#INPUT}" -le 1048576 ] || exit 0

# The folder of this script, cut without starting `dirname`.
_HERE="${BASH_SOURCE[0]%[/\\]*}"
[ "$_HERE" != "${BASH_SOURCE[0]}" ] || _HERE=.
HOOK_LIB="$(cd "${_HERE}/../lib" 2>/dev/null && pwd)" || exit 0
# shellcheck source=scripts/hooks/lib/edit-payload.sh
. "$HOOK_LIB/edit-payload.sh" 2>/dev/null || exit 0
devteam_edit_payload_is_edit "$INPUT" || exit 0

# shellcheck source=scripts/hooks/lib/context-hints.sh
. "$HOOK_LIB/context-hints.sh" 2>/dev/null || exit 0
# shellcheck source=scripts/hooks/lib/session-touched.sh
. "$HOOK_LIB/session-touched.sh" 2>/dev/null || exit 0
# A subagent's edits belong to the conversation that started it. Claude Code and Codex send the
# parent's session id with a subagent's calls; opencode's child session has its own id, so its
# plugin adds `root_session_id`.
SESSION="$(devteam_session_touched_session "$INPUT")"
[ -n "$SESSION" ] || exit 0

ROOT="$(git rev-parse --show-toplevel 2>/dev/null)" || exit 0
PREFIX="$(git rev-parse --show-prefix 2>/dev/null || true)"
devteam_edit_payload_paths "$INPUT" "$ROOT" 64 1
[ "${#DEVTEAM_EDIT_PATHS[@]}" -gt 0 ] || exit 0

common_dir() {
    local c
    c="$(git -C "$1" rev-parse --git-common-dir 2>/dev/null)" || return 1
    (cd "$1" && cd "$c" && pwd -P) 2>/dev/null
}
OWN_COMMON="$(common_dir "$ROOT")" || exit 0

LAST_TREE=""
LAST_OK=0
# Folder checks that found nothing, shared by both walks across every path of the edit: on Windows each
# costs milliseconds, and a payload can name thousands of folders that do not exist. An existing folder
# is never counted, so a real edit does not reach the limit.
MISSES=0
MAX_MISSES=256

# The tree holding the absolute path $1 and its place there, in TREE and P; 1 when git names no tree of
# this repository that really contains it.
place_by_path() {
    local DIR UP OUT SUB STEPS=0
    # git resolves the directory — the nearest existing ancestor stands in for one the edit has not
    # created — to its tree and its place in it, so two spellings of a root are never compared.
    DIR="${1%/*}"
    while [ "$STEPS" -lt 64 ]; do
        STEPS=$((STEPS + 1))
        case "$DIR" in
            "") DIR=/ ;;
            [A-Za-z]:) [ "$DEVTEAM_EDIT_WINDOWS" = "0" ] || DIR="$DIR/" ;;
        esac
        [ ! -d "$DIR" ] || break
        MISSES=$((MISSES + 1))
        [ "$MISSES" -lt "$MAX_MISSES" ] || return 1
        UP="${DIR%/*}"
        # `C:` and `C:/` cut to themselves: stop as soon as the value no longer shrinks.
        [ "$UP" != "$DIR" ] && [ "$UP/" != "$DIR" ] || break
        DIR="$UP"
    done
    [ -d "$DIR" ] && [ "$DIR" != "/" ] || return 1
    OUT="$(git -C "$DIR" rev-parse --show-toplevel --show-prefix 2>/dev/null)" || return 1
    # A prefix ends in `/` and follows the last newline; a tree's own path may hold newlines.
    TREE="$OUT"
    SUB=""
    case "$OUT" in *$'\n'*/) TREE="${OUT%$'\n'*}" SUB="${OUT##*$'\n'}" ;; esac
    # A hostile `core.worktree` can name a network share, which even a stat would contact.
    if [ "$DEVTEAM_EDIT_WINDOWS" = "1" ]; then
        case "$TREE" in //*) return 1 ;; esac
    fi
    # The file must really sit under the tree git named: a cloned folder can carry a bare-looking
    # repository whose config points at another checkout.
    [ "$TREE/$SUB" -ef "$DIR" ] || return 1
    P="$SUB${1#"${DIR%/}"/}"
    if [ "$TREE" != "$LAST_TREE" ]; then
        LAST_TREE="$TREE"
        LAST_OK=0
        [ "$(common_dir "$TREE")" = "$OWN_COMMON" ] && LAST_OK=1
    fi
    [ "$LAST_OK" = "1" ]
}

# True when `<folder>.git` (<folder> ends in `/`) is the pointer file of a linked worktree of this
# repository. Read in bash, before git is started anywhere near it: git follows a `gitdir:` or an
# `include.path` wherever it leads, a network share included.
is_own_worktree() {
    local line="" dir bs=$'\\' sl=/
    [ ! -L "$1.git" ] && [ -f "$1.git" ] || return 1
    IFS= read -r -n 4096 line 2>/dev/null <"$1.git" || [ -n "$line" ] || return 1
    line="${line%$'\r'}"
    case "$line" in "gitdir: "*) dir="${line#gitdir: }" ;; *) return 1 ;; esac
    [ "$DEVTEAM_EDIT_WINDOWS" = "0" ] || dir="${dir//"$bs"/$sl}"
    # A share is refused before anything stats it. `gitdir:` is relative to the folder otherwise.
    case "$dir" in
        //*) return 1 ;;
        /*) ;;
        [A-Za-z]:/*) [ "$DEVTEAM_EDIT_WINDOWS" = "1" ] || dir="$1$dir" ;;
        *) dir="$1$dir" ;;
    esac
    [ "${dir%/*}" -ef "$OWN_COMMON/worktrees" ]
}

# True when the root-relative path $1 lies in a linked worktree of this repository nested under ROOT,
# and every `.git` on the way down to it is one's pointer file. Any other `.git` (another repository, a
# submodule, a broken file) ends the search, so git is never started below it. No process is started,
# since almost no edit has one. Walked from the top, so that a missing folder ends it: nothing below can
# exist. A `..` is left to the record, which refuses it.
under_nested_tree() {
    local rest="$1" ancestor="${ROOT%/}/" STEPS=0 found=1
    case "$1" in ../* | */../*) return 1 ;; esac
    while :; do
        case "$rest" in */*) ;; *) return "$found" ;; esac
        # Folders left unchecked may hold anything: keep the outer entry.
        [ "$STEPS" -lt 64 ] || return 1
        STEPS=$((STEPS + 1))
        ancestor="$ancestor${rest%%/*}/"
        rest="${rest#*/}"
        if [ ! -d "$ancestor" ]; then
            MISSES=$((MISSES + 1))
            return "$found"
        fi
        if [ -e "$ancestor.git" ] || [ -L "$ancestor.git" ]; then
            is_own_worktree "$ancestor" || return 1
            found=0
        fi
    done
}

for ((i = 0; i < ${#DEVTEAM_EDIT_PATHS[@]}; i++)); do
    P="${DEVTEAM_EDIT_PATHS[$i]}"
    TREE="$ROOT"
    ABSOLUTE=0
    case "$P" in
        /*) ABSOLUTE=1 ;;
        [A-Za-z]:/*) ABSOLUTE="$DEVTEAM_EDIT_WINDOWS" ;;
    esac
    if [ "$ABSOLUTE" = "1" ]; then
        # Outside the working tree, or spelled through a symlink (/var for /private/var).
        place_by_path "$P" || continue
    else
        # Only a path that arrived relative starts at the hook's directory; the parser has already cut
        # the root off an absolute one.
        [ "${DEVTEAM_EDIT_ABSOLUTE[$i]}" = "1" ] || P="${PREFIX}${P#./}"
        if under_nested_tree "$P"; then
            OUTER="$P"
            # Another repository or a submodule keeps the entry in this tree; its own state is not touched.
            place_by_path "${ROOT%/}/$P" || { TREE="$ROOT"; P="$OUTER"; }
        fi
    fi
    devteam_session_touched_record "$SESSION" "$TREE" "$P"
done
exit 0
