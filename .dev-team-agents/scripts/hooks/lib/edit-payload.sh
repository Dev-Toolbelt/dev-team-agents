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
#     fills the array DEVTEAM_EDIT_PATHS with the targets, at most <max-paths> of them. A path
#     under <root> is made relative to it. An absolute path outside <root> is dropped, or kept as
#     given when <keep-absolute> is 1. The patch-header form is read only when the tool is a patch
#     tool (`apply_patch`, `patch`): in a `Write`'s content such a line is text, not a target. A `\`
#     (a JSON escape, or the `\n` closing a patch header) ends a match: the prefix still names the file.
#
# Both matchers are single `grep -o` passes over the payload, linear in its size: a payload can be
# a megabyte, and this runs after every edit.

_DEVTEAM_EDIT_TOOL_RE='"(tool_name|tool)"[[:space:]]*:[[:space:]]*"([A-Za-z_]+\.)?(Edit|MultiEdit|Write|NotebookEdit|apply_patch|edit|write|multiedit|patch)"'
_DEVTEAM_PATCH_TOOL_RE='"(tool_name|tool)"[[:space:]]*:[[:space:]]*"([A-Za-z_]+\.)?(apply_patch|patch)"'

devteam_edit_payload_is_edit() {
    # The tool name sits in the head of every provider's payload; the body can be a large file.
    [[ "${1:0:4096}" =~ $_DEVTEAM_EDIT_TOOL_RE ]]
}

_devteam_edit_payload_candidates() {
    local input="$1" patch_tool="$2"
    {
        printf '%s' "$input" | grep -oE '"(file_path|filePath|notebook_path)"[[:space:]]*:[[:space:]]*"[^"\\]+' |
            sed -E 's/^"[^"]*"[[:space:]]*:[[:space:]]*"//'
        if [ "$patch_tool" = "1" ]; then
            printf '%s' "$input" | grep -oE '\*\*\* (Add File|Update File|Delete File|Move to): [^"\\]+' |
                sed -E 's/^\*\*\* [^:]*: //'
        fi
    } 2>/dev/null
}

devteam_edit_payload_paths() {
    local input="$1" root="$2" max="${3:-8}" keep_abs="${4:-0}" patch_tool=0 p
    DEVTEAM_EDIT_PATHS=()
    [[ "${input:0:4096}" =~ $_DEVTEAM_PATCH_TOOL_RE ]] && patch_tool=1
    while IFS= read -r p; do
        [ -n "$p" ] || continue
        [ "${#DEVTEAM_EDIT_PATHS[@]}" -lt "$max" ] || break
        case "$p" in
            "$root"/*) p="${p#"$root"/}" ;;
            /*) [ "$keep_abs" = "1" ] || continue ;;
        esac
        DEVTEAM_EDIT_PATHS+=("$p")
    done < <(_devteam_edit_payload_candidates "$input" "$patch_tool" | head -n $((max * 2)))
    return 0
}
