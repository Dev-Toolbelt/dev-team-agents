#!/usr/bin/env bash
# UserPromptSubmit sub-script: points at the end-of-activity message format on EVERY prompt, so the
# main conversation closes work the same way in long sessions too. The format itself lives only in
# .dev-team-agents/skills/shared/output-format/references/closing-message.md. Claude Code and Codex add this stdout
# to the model context; the opencode plugin captures it from `chat.message` and adds it to the
# system prompt.
# Prints for every language, English included. Prints nothing when that file is not installed (not a
# devteam project, or an older core) or in an unattended run. No python fork. Exits 0 always.
set -uo pipefail

# An unattended workflow run (ADR-0073) ends on its result marker, which a closing format must not
# compete with. Same variable as in `stop.sh`.
[ "${DEVTEAM_UNATTENDED_RUN:-}" = "1" ] && exit 0

FILE=".dev-team-agents/skills/shared/output-format/references/closing-message.md"
WHERE=""
# Decided by the file, never by the directory: a linked worktree of a bound project has a
# `.dev-team-agents/` holding only `project.json`, and its core lives in the MAIN checkout.
if [ ! -f "${PWD}/${FILE}" ]; then
    COMMON="$(git rev-parse --git-common-dir 2>/dev/null)" || exit 0
    [ -n "$COMMON" ] || exit 0
    ROOT="$(cd "${COMMON}/.." 2>/dev/null && pwd)" || exit 0
    [ -f "${ROOT}/${FILE}" ] || exit 0
    WHERE=" (in the main checkout)"
fi

echo "[DEVTEAM:CLOSING] Last message of an activity: open with a heading, \`## ✅\`, \`## ⚠️\` (anything unverified or pending) or \`## ❌\`, plus the result. One small change: 1-3 plain lines below, nothing else. Anything larger: Read ${FILE}${WHERE} before writing, then a bold \"Where it is\" line and \`###\` headings in the user's language: Delivered, Verification (table), Risks, Out of scope, 📌 Needs you (numbered), Next step; omit empty ones. Not for plans, progress or ordinary answers."
exit 0
