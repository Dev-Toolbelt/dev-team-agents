#!/usr/bin/env bash
# UserPromptSubmit sub-script: restates the conversation language on EVERY prompt. The session
# banner names the language once, at session start, and only the agents load the language policy
# (.dev-team-agents/skills/shared/project-context/SKILL.md § Language Policy); the main conversation drifted to
# English in long sessions, mostly right after writing an English commit or session summary.
# Claude Code and Codex add this stdout to the model context; the opencode plugin captures it from
# `chat.message` and adds it to the system prompt.
# Prints nothing when the language is English or unreadable. No python fork: a single grep.
# Exits 0 always.
set -uo pipefail

# Sets PREFS to a checkout's preferences file: resolved, then the legacy one. 1 when it has neither.
find_prefs() {
    PREFS="$1/.dev-team-agents/resolved/preferences.json"
    [ -f "$PREFS" ] || PREFS="$1/.dev-team-agents/user-data/preferences.json"
    [ -f "$PREFS" ]
}

# Decided by the file, never by the directory: a linked worktree of a bound project has a
# `.dev-team-agents/` holding only `project.json`, and its preferences live in the MAIN checkout.
if ! find_prefs "$PWD"; then
    COMMON="$(git rev-parse --git-common-dir 2>/dev/null)" || exit 0
    [ -n "$COMMON" ] || exit 0
    ROOT="$(cd "${COMMON}/.." 2>/dev/null && pwd)" || exit 0
    find_prefs "$ROOT" || exit 0
fi

# The value becomes model context on every prompt, so it must be shaped like a language tag and
# nothing more: at most two subtags, 20 characters, and only the first match in the file.
LANG_TAG=""
lang_re='"language"[[:space:]]*:[[:space:]]*"([A-Za-z]{2,3}(-[A-Za-z0-9]{2,8}){0,2})"'
while IFS= read -r line || [ -n "$line" ]; do
    if [[ "$line" =~ $lang_re ]]; then LANG_TAG="${BASH_REMATCH[1]}"; break; fi
done 2>/dev/null < "$PREFS"
[ "${#LANG_TAG}" -le 20 ] || exit 0
case "$LANG_TAG" in
    ""|[Ee][Nn]|[Ee][Nn]-*) exit 0 ;;
esac

echo "[DEVTEAM:LANGUAGE] Reply to the user in ${LANG_TAG} — every message, including the last one of a task and any fixed message a command says to output exactly (code, paths, versions, commands, placeholders and emoji stay as written). Only what a command says to output verbatim stays as written. Documents, code comments, commit messages and the session summary stay in English."
exit 0
