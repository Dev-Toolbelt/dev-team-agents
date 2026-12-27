#!/usr/bin/env bash
# PostToolUse sub-script: after a file edit, records the edited path under the session id, so a Stop
# sub-script can tell what each session changed from what the checkout holds (lib/session-touched.sh).
#   Claude Code  Edit|MultiEdit|Write|NotebookEdit   file_path / notebook_path
#   opencode     edit|write|multiedit (filePath), patch (patchText)
#   Codex        apply_patch — `*** Add|Update|Delete File:` and `*** Move to:` headers
# Runs after every edit, so the cheap gates come first: an edit tool in the payload head, then a session
# id. The path is recorded against the tree that contains the edited file, which is not always the
# hook's working directory (an edit by absolute path into a linked worktree) — but only a tree of the
# same repository as the hook's: another repository's state is never touched. A relative path is
# resolved against the hook's working directory.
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
for P in "${DEVTEAM_EDIT_PATHS[@]}"; do
    TREE="$ROOT"
    case "$P" in
        /*)
            # Outside the working tree, or spelled through a symlink (/var for /private/var): resolve the
            # directory — the nearest existing ancestor stands in for one the edit has not created — and
            # find its tree from the real path.
            DIR="${P%/*}"
            [ -n "$DIR" ] || DIR=/
            while [ ! -d "$DIR" ] && [ "$DIR" != "/" ]; do DIR="${DIR%/*}"; [ -n "$DIR" ] || DIR=/; done
            [ "$DIR" != "/" ] || continue
            REAL="$(cd "$DIR" 2>/dev/null && pwd -P)" || continue
            TREE="$(git -C "$REAL" rev-parse --show-toplevel 2>/dev/null)" || continue
            P="$REAL${P#"$DIR"}"
            case "$P" in "$TREE"/*) P="${P#"$TREE"/}" ;; *) continue ;; esac
            if [ "$TREE" != "$LAST_TREE" ]; then
                LAST_TREE="$TREE"
                LAST_OK=0
                [ "$(common_dir "$TREE")" = "$OWN_COMMON" ] && LAST_OK=1
            fi
            [ "$LAST_OK" = "1" ] || continue
            ;;
        *) P="${PREFIX}${P#./}" ;;
    esac
    devteam_session_touched_record "$SESSION" "$TREE" "$P"
done
exit 0
