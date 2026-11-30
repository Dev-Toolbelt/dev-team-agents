#!/usr/bin/env bash
# PreToolUse sub-script: a question tool means the session is about to wait for its user, so
# `session-waiting.sh` raises `session.waiting` (ADR-0080). The question tools:
#   Claude Code  AskUserQuestion
#   Codex        request_user_input, request_user_input_async
#   opencode     question, which the plugin sends as tool_name "AskUserQuestion"
# This runs on EVERY tool call, so the gate is a bash string test: the JSON key followed by the
# tool name, so a shell command that only mentions one (its quotes escaped) does not match.
# Exits 0 always, prints nothing: the question is never delayed or blocked by its notice.
set -uo pipefail

INPUT="$(cat)"
QUESTION_RE='"tool_name"[[:space:]]*:[[:space:]]*"(AskUserQuestion|request_user_input(_async)?)"'
[[ "$INPUT" =~ $QUESTION_RE ]] || exit 0
printf '%s' "$INPUT" | bash "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/session-waiting.sh" >/dev/null 2>&1
exit 0
