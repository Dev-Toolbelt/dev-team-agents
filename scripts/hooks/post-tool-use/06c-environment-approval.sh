#!/usr/bin/env bash
# PostToolUse sub-script: the user's own pick of `Run and remember on this machine` or `Stop and remember on
# this machine` stores a local-environment approval (ADR-0127). `devteam.environment_approval.capture` decides,
# and stores only the digest of the pending request whose exact text the chosen option carried. No CLI leaf
# does this. It reads the same question tools as 06-autopilot-consent.sh, on every provider.
# Bash gates first, so no other tool call forks python. Prints nothing and exits 0 always.
unset BASH_ENV ENV
set -uo pipefail

if [ -f /dev/stdin ]; then INPUT="$(</dev/stdin)"; else INPUT="$(cat)"; fi
QUESTION_RE='"tool_name"[[:space:]]*:[[:space:]]*"([A-Za-z_]+\.)?(AskUserQuestion|request_user_input(_async)?)"'
[[ "$INPUT" =~ $QUESTION_RE ]] || exit 0
[[ "$INPUT" == *"and remember on this machine"* ]] || exit 0

# Inherited git overrides would read another repository's state (ADR-0043).
unset GIT_DIR GIT_COMMON_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_OBJECT_DIRECTORY
LIB="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../lib" 2>/dev/null && pwd)" || exit 0
# shellcheck source=scripts/lib/python.sh
[ -f "${LIB}/python.sh" ] && . "${LIB}/python.sh"
command -v python3 >/dev/null 2>&1 || exit 0
# -X utf8: the labels and option texts must compare equal under a legacy Windows code page too.
printf '%s' "$INPUT" | python3 -I -X utf8 -c \
    'import sys; sys.path.insert(0, sys.argv[1]); from devteam.environment_approval import capture_hook; capture_hook()' \
    "$LIB" >/dev/null 2>&1
exit 0
