#!/usr/bin/env bash
# devteam_docs_root <project-root> — prints the project's docs write root, relative
# (the first `context_paths` entry; lib/docs_root.py holds the rule). Without a Python
# that runs, lib/docs_root.awk answers the same from the same files. When neither can
# tell (project.json cannot be read or parsed), nothing is printed and the status is 3:
# a caller never takes a guess for the project's folder.

devteam_docs_root() {
    local lib root out=""
    root="${1:-$PWD}"
    lib="$(dirname "${BASH_SOURCE[0]}")"
    # No project.json, no context_paths: skip the interpreter (this runs on every Stop).
    if [ ! -e "$root/.dev-team-agents/project.json" ]; then
        printf 'docs\n'
        return 0
    fi
    if [ -f "$lib/docs_root.py" ]; then
        # python.sh picks a 3.9+ interpreter (and the Windows launcher) where one exists.
        # shellcheck source=scripts/lib/python.sh
        if [ -f "$lib/python.sh" ]; then . "$lib/python.sh" 2>/dev/null || true; fi
        if command -v python3 >/dev/null 2>&1; then
            out="$(python3 -I "$lib/docs_root.py" "$root" 2>/dev/null || true)"
        fi
    fi
    if [ -n "$out" ]; then
        printf '%s\n' "$out"
        return 0
    fi
    _devteam_doc_awk "$root" root
}

# devteam_regex_escape <text> — <text> as a literal for grep -E.
devteam_regex_escape() {
    printf '%s' "$1" | sed 's/[][\.*^$+?(){}|]/\\&/g'
}

# _devteam_doc_awk <project-root> <mode> [key] — lib/docs_root.awk's answer; returns 2
# on an unknown key and 3 when it cannot tell.
_devteam_doc_awk() {
    local lib project="" rc=0 out
    lib="$(dirname "${BASH_SOURCE[0]}")"
    if [ -e "$1/.dev-team-agents/project.json" ]; then
        project="$1/.dev-team-agents/project.json"
        [ -f "$project" ] && [ -r "$project" ] || return 3
    fi
    [ -f "$lib/docs_root.awk" ] && [ -r "$lib/doc-layouts.json" ] || return 3
    out="$(LC_ALL=C DTA_MODE="$2" DTA_KEY="${3:-}" DTA_MAP="$lib/doc-layouts.json" \
        DTA_PROJECT="$project" awk -f "$lib/docs_root.awk" 2>/dev/null)" || rc=$?
    case "$rc" in
        0) if [ -n "$out" ] || [ "$2" = "path" ]; then printf '%s\n' "$out"; fi ;;
        2) return 2 ;;
        *) return 3 ;;
    esac
}

# _devteam_doc_query <project-root> <mode> [key] — the layout map (ADR-0045),
# lib/doc-layouts.json: asked of lib/docs_root.py, else of lib/docs_root.awk. Without
# project.json the answer is fixed, so the interpreter is skipped.
_devteam_doc_query() {
    local lib root rc=0 out
    root="$1"
    lib="$(dirname "${BASH_SOURCE[0]}")"
    if [ -f "$root/.dev-team-agents/project.json" ] && [ -f "$lib/docs_root.py" ] \
        && [ -f "$lib/doc-layouts.json" ]; then
        # shellcheck source=scripts/lib/python.sh
        if [ -f "$lib/python.sh" ]; then . "$lib/python.sh" 2>/dev/null || true; fi
        if command -v python3 >/dev/null 2>&1; then
            if [ "$2" = "path" ]; then
                out="$(python3 -I "$lib/docs_root.py" --path "${3:-}" "$root" 2>/dev/null)" || rc=$?
            else
                out="$(python3 -I "$lib/docs_root.py" "--$2" "$root" 2>/dev/null)" || rc=$?
            fi
            case "$rc" in
                0)
                    if [ -n "$out" ] || [ "$2" = "path" ]; then printf '%s\n' "$out"; fi
                    return 0
                    ;;
                2) return 2 ;;
            esac
        fi
    fi
    _devteam_doc_awk "$@"
}

# devteam_doc_path <project-root> <key> — `<write-root>/<path>` for <key> under the
# project's layout, an empty line when the layout has no such doc; returns 2 on a
# key the map does not define and 3 when it cannot tell.
devteam_doc_path() {
    _devteam_doc_query "${1:-$PWD}" path "${2:-}"
}

# devteam_docs_layout <project-root> — `development`, `gated` or `site`.
devteam_docs_layout() {
    _devteam_doc_query "${1:-$PWD}" layout
}

# devteam_doc_writable <project-root> — the layout's writable owner-doc paths, one per line.
devteam_doc_writable() {
    _devteam_doc_query "${1:-$PWD}" writable
}

# devteam_doc_readonly <project-root> — the layout's read-only paths, one per line
# (none in the `development` layout).
devteam_doc_readonly() {
    _devteam_doc_query "${1:-$PWD}" readonly
}
