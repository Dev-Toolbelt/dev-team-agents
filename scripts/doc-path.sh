#!/usr/bin/env bash
# Prints where a fact category's document lives in this project (ADR-0045), from
# the docs layout map scripts/lib/doc-layouts.json and project.json `docs_layout`.
# Run from the project root.
#
# Usage: bash .dev-team-agents/scripts/doc-path.sh <key>       → <write-root>/<path>, or an
#                                                                 empty line when the layout
#                                                                 has no such doc
#        bash .dev-team-agents/scripts/doc-path.sh --layout    → development | gated | site
#        bash .dev-team-agents/scripts/doc-path.sh --readonly  → read-only paths, one per line
#        bash .dev-team-agents/scripts/doc-path.sh --writable  → writable owner-doc paths, one per line
# Exit: 0 answered, 2 usage error or unknown key, 3 cannot tell. 3 happens only
# without a Python that runs: lib/docs-root.sh then reads project.json and the map
# itself, and prints no answer when it cannot read or parse them.
set -euo pipefail

# shellcheck source=scripts/lib/docs-root.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib/docs-root.sh"

usage() {
    echo "Usage: $0 <key> | --layout | --readonly | --writable" >&2
    exit 2
}

cannot_tell() {
    echo "doc-path.sh: cannot tell: .dev-team-agents/project.json or the layout map cannot be read or parsed" >&2
    exit 3
}

# $1 = the lib/docs-root.sh function that answers one of the flags
answer() {
    local rc=0
    "$1" "$PWD" || rc=$?
    if [ "$rc" -eq 3 ]; then cannot_tell; fi
    return "$rc"
}

case "${1:-}" in
    "" | -h | --help) usage ;;
    --layout) answer devteam_docs_layout ;;
    --readonly) answer devteam_doc_readonly ;;
    --writable) answer devteam_doc_writable ;;
    -*) usage ;;
    *)
        rc=0
        devteam_doc_path "$PWD" "$1" || rc=$?
        if [ "$rc" -eq 3 ]; then cannot_tell; fi
        if [ "$rc" -ne 0 ]; then
            printf 'doc-path.sh: unknown doc key: %s\n' "$(printf '%s' "$1" | LC_ALL=C tr -d '\000-\037\177' | cut -c1-80)" >&2
            exit 2
        fi
        ;;
esac
