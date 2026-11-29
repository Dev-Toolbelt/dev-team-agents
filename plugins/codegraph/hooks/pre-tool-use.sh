#!/usr/bin/env bash
# CodeGraph plugin, PreToolUse: once per session, on the first code search, point the agent at the
# index. The MCP server's own guidance reaches only the main agent; this hook also fires in
# subagents, which is why the CLI form is named too, with telemetry off.
#
# A code search is Claude's Glob/Grep, opencode's glob/grep, or a shell `rg` / `grep` (how Codex
# searches). Claude gets the hint at once as PreToolUse context; the other providers get it through
# the context-hints channel (ADR-0048) at the next prompt. Marker in the state dir, cleared by
# session-start.sh. Runs on every tool call: return before forking anything.
set -euo pipefail

ROOT="${DEVTEAM_PROJECT_ROOT:-$PWD}"
[ -f "$ROOT/.codegraph/codegraph.db" ] || exit 0

STATE_DIR="${DEVTEAM_STATE_DIR:-$ROOT/.dev-team-agents/user-data}"
MARKER="$STATE_DIR/.codegraph-hint-shown"
[ -f "$MARKER" ] && exit 0

INPUT=$(cat)

HINT='codegraph: this project has a code graph index. Before searching raw files, ask it: the codegraph_explore MCP tool, or `CODEGRAPH_TELEMETRY=0 codegraph explore "<question>"` from the shell (subagents included). Fall back to search tools only when it does not answer.'

NOW=0
case "$INPUT" in
    *'"tool_name":"Glob"'*|*'"tool_name": "Glob"'*|*'"tool_name":"Grep"'*|*'"tool_name": "Grep"'*) NOW=1 ;;
    *'"tool_name":"glob"'*|*'"tool_name": "glob"'*|*'"tool_name":"grep"'*|*'"tool_name": "grep"'*) ;;
    *'"command":"rg '*|*'"command": "rg '*|*'"command":"grep '*|*'"command": "grep '*) ;;
    *) exit 0 ;;
esac

{ mkdir -p "$STATE_DIR" && : > "$MARKER"; } 2>/dev/null || true

if [ "$NOW" -eq 1 ]; then
    # The hint holds a backtick and quotes: escape for JSON by hand, no jq on the hot path.
    escaped="${HINT//\\/\\\\}"
    escaped="${escaped//\"/\\\"}"
    printf '{"hookSpecificOutput":{"hookEventName":"PreToolUse","additionalContext":"%s"}}\n' "$escaped"
    exit 0
fi

CORE_DIR="$(cd -P "${DEVTEAM_PLUGIN_DIR:-$(dirname "${BASH_SOURCE[0]}")/..}/../.." 2>/dev/null && pwd)" || exit 0
LIB="$CORE_DIR/scripts/hooks/lib/context-hints.sh"
[ -f "$LIB" ] || exit 0
# The dispatcher already resolved this checkout's state dir; the channel must queue into the same
# one the UserPromptSubmit drain reads, so it is handed over rather than resolved a second time.
USER_DATA_DIR="$STATE_DIR"
# shellcheck source=scripts/hooks/lib/context-hints.sh
. "$LIB"
devteam_hints_init || exit 0
session="$(devteam_hints_session_id "$INPUT")"
[ -n "$session" ] || exit 0
devteam_hints_enqueue "$session" "$HINT"
exit 0
