#!/usr/bin/env bash
# Edit-payload parsing shared by the PostToolUse sub-scripts that react to a file edit
# (04-branch-overlap.sh, 05-session-touched.sh). Sourced, not dispatched.
#   Claude Code  Edit|MultiEdit|Write|NotebookEdit   file_path / notebook_path
#   opencode     edit|write|multiedit (filePath), patch (patchText)
#   Codex        apply_patch — `*** Add|Update|Delete File:` and `*** Move to:` headers
#
#   devteam_edit_payload_is_edit <payload>
#     returns 0 when the head of the payload names an edit tool
#   devteam_edit_payload_paths <payload> <root> [max-paths] [keep-absolute]
#     fills the array DEVTEAM_EDIT_PATHS with the targets, at most <max-paths> of them, and
#     DEVTEAM_EDIT_ABSOLUTE beside it with 1 where the target arrived absolute. A path
#     under <root> is made relative to it. An absolute path outside <root> is dropped, or kept as
#     given when <keep-absolute> is 1. The patch-header form is read only when the tool is a patch
#     tool (`apply_patch`, `patch`): in a `Write`'s content such a line is text, not a target. A `\`
#     (a JSON escape, or the `\n` closing a patch header) ends a match: the prefix still names the file.
#     Runs of `/` are folded to one, and a target longer than 1024 characters is dropped.
#     DEVTEAM_EDIT_WINDOWS, set on sourcing, is 1 on a Windows bash and 0 elsewhere.
#     On a Windows bash the JSON pair `\\` is a path separator instead, and every spelling of a path
#     (`C:\x`, `c:/x`, `/c/x`, `.\x`) comes out in one form (`C:/x`, `x`), as does <root> before the
#     comparison. UNC and drive-relative (`C:x`) targets are dropped there.
#
# Both matchers are single `grep -o` passes over the payload, linear in its size: a payload can be
# a megabyte, and this runs after every edit.

_DEVTEAM_EDIT_TOOL_RE='"(tool_name|tool)"[[:space:]]*:[[:space:]]*"([A-Za-z_]+\.)?(Edit|MultiEdit|Write|NotebookEdit|apply_patch|edit|write|multiedit|patch)"'
DEVTEAM_EDIT_WINDOWS=0
case "${BASH_VERSINFO[5]:-}" in *-msys* | *-cygwin*) DEVTEAM_EDIT_WINDOWS=1 ;; esac
_DEVTEAM_PATCH_TOOL_RE='"(tool_name|tool)"[[:space:]]*:[[:space:]]*"([A-Za-z_]+\.)?(apply_patch|patch)"'

devteam_edit_payload_is_edit() {
    # The tool name sits in the head of every provider's payload; the body can be a large file.
    [[ "${1:0:4096}" =~ $_DEVTEAM_EDIT_TOOL_RE ]]
}

# <path> with every run of `/` folded to one, in DT_EDIT_PATH. Callers cap its length first.
_devteam_edit_collapse_var() {
    local two='//' one=/
    DT_EDIT_PATH="$1"
    while [[ "$DT_EDIT_PATH" == *"$two"* ]]; do DT_EDIT_PATH="${DT_EDIT_PATH//"$two"/$one}"; done
}

# <path>, still holding its JSON `\\` pairs, in the one Windows spelling, in DT_EDIT_PATH; 1 for a UNC or
# drive-relative one. Pure bash: a fork costs far more on Windows, and there is one call per path.
_devteam_edit_win_path_var() {
    # shellcheck disable=SC1003 # a literal backslash pair, not an escaped quote
    local p="$1" pair='\\' sl=/ drive rest before lower=abcdefghijklmnopqrstuvwxyz upper=ABCDEFGHIJKLMNOPQRSTUVWXYZ
    DT_EDIT_PATH=""
    p="${p//"$pair"/$sl}"
    case "$p" in //*) return 1 ;; esac
    # Folded only after the UNC test, so that `.///srv` cannot turn into one once `./` is cut.
    _devteam_edit_collapse_var "$p"
    p="$DT_EDIT_PATH"
    case "$p" in
        [A-Za-z]:/*) drive="${p:0:1}" rest="${p:2}" ;;
        /[A-Za-z]/*) drive="${p:1:1}" rest="${p:2}" ;;
        [A-Za-z]:*) return 1 ;;
        *)
            DT_EDIT_PATH="${p#./}"
            return 0
            ;;
    esac
    before="${lower%%"$drive"*}"
    [ "${#before}" -ge 26 ] || drive="${upper:${#before}:1}"
    DT_EDIT_PATH="$drive:$rest"
}

_devteam_edit_payload_candidates() {
    local input="$1" patch_tool="$2" value='[^"\\]+'
    # Drops a value over 1024 characters before `read` takes it byte by byte; 205 keeps each bound
    # under BSD's RE_DUP_MAX of 255.
    local too_long='/^(.{205}){5}/d'
    [ "$DEVTEAM_EDIT_WINDOWS" = "0" ] || value='([^"\\]|\\\\)+'
    {
        printf '%s' "$input" | grep -oE '"(file_path|filePath|notebook_path)"[[:space:]]*:[[:space:]]*"'"$value" |
            sed -E -e 's/^"[^"]*"[[:space:]]*:[[:space:]]*"//' -e "$too_long"
        if [ "$patch_tool" = "1" ]; then
            printf '%s' "$input" | grep -oE '\*\*\* (Add File|Update File|Delete File|Move to): '"$value" |
                sed -E -e 's/^\*\*\* [^:]*: //' -e "$too_long"
        fi
    } 2>/dev/null
}

devteam_edit_payload_paths() {
    local input="$1" root="$2" max="${3:-8}" keep_abs="${4:-0}" patch_tool=0 p absolute prefix
    DEVTEAM_EDIT_PATHS=()
    DEVTEAM_EDIT_ABSOLUTE=()
    [[ "${input:0:4096}" =~ $_DEVTEAM_PATCH_TOOL_RE ]] && patch_tool=1
    if [ "$DEVTEAM_EDIT_WINDOWS" = "1" ] && _devteam_edit_win_path_var "$root"; then root="$DT_EDIT_PATH"; fi
    # Built before the `case`: a quoted `"${root%/}"/*` label does not match when root is `/`.
    prefix="${root%/}/"
    while IFS= read -r p; do
        [ -n "$p" ] || continue
        [ "${#DEVTEAM_EDIT_PATHS[@]}" -lt "$max" ] || break
        # Bounded first: pattern replacement is not linear, and a payload value can be a megabyte.
        [ "${#p}" -le 1024 ] || continue
        if [ "$DEVTEAM_EDIT_WINDOWS" = "1" ]; then
            _devteam_edit_win_path_var "$p" || continue
        else
            _devteam_edit_collapse_var "$p"
        fi
        p="$DT_EDIT_PATH"
        absolute=0
        case "$p" in
            "$prefix"*) p="${p#"$prefix"}" absolute=1 ;;
            /*) [ "$keep_abs" = "1" ] || continue; absolute=1 ;;
            [A-Za-z]:/*)
                if [ "$DEVTEAM_EDIT_WINDOWS" = "1" ]; then
                    [ "$keep_abs" = "1" ] || continue
                    absolute=1
                fi
                ;;
        esac
        DEVTEAM_EDIT_PATHS+=("$p")
        DEVTEAM_EDIT_ABSOLUTE+=("$absolute")
    done < <(_devteam_edit_payload_candidates "$input" "$patch_tool" | head -n $((max * 2)))
    return 0
}
