#!/usr/bin/env bash
# UserPromptSubmit sub-script: points at the end-of-activity message format on EVERY prompt, so the
# main conversation closes work the same way in long sessions too. The format itself lives only in
# .dev-team-agents/skills/shared/output-format/references/closing-message.md. Claude Code and Codex add this stdout
# to the model context; the opencode plugin captures it from `chat.message` and adds it to the
# system prompt.
# The section labels are printed in the project's language: a model left to translate English names
# wrote English headings in a pt-BR project. `en` and `pt-BR` are the labels of that file; `es` is not
# part of its standard and comes from the hook's language helper (`devteam_msg`). Any other
# language gets the English labels, which the line asks the model to translate.
# Prints for every language, English included. Prints nothing when that file is not installed (not a
# devteam project, or an older core) or in an unattended run. No python fork. Exits 0 always.
set -uo pipefail

# An unattended workflow run (ADR-0073) ends on its result marker, which a closing format must not
# compete with. Same variable as in `stop.sh`.
[ "${DEVTEAM_UNATTENDED_RUN:-}" = "1" ] && exit 0

FILE=".dev-team-agents/skills/shared/output-format/references/closing-message.md"
WHERE=""
CORE_ROOT="$PWD"
# Decided by the file, never by the directory: a linked worktree of a bound project has a
# `.dev-team-agents/` holding only `project.json`, and its core lives in the MAIN checkout.
if [ ! -f "${PWD}/${FILE}" ]; then
    COMMON="$(git rev-parse --git-common-dir 2>/dev/null)" || exit 0
    [ -n "$COMMON" ] || exit 0
    ROOT="$(cd "${COMMON}/.." 2>/dev/null && pwd)" || exit 0
    [ -f "${ROOT}/${FILE}" ] || exit 0
    WHERE=" (in the main checkout)"
    CORE_ROOT="$ROOT"
fi

# Read as `04-language.sh` does: same files, same strict tag shape and length limit.
PREFS="${CORE_ROOT}/.dev-team-agents/resolved/preferences.json"
[ -f "$PREFS" ] || PREFS="${CORE_ROOT}/.dev-team-agents/user-data/preferences.json"
LANG_TAG=""
if [ -f "$PREFS" ]; then
    lang_re='"language"[[:space:]]*:[[:space:]]*"([A-Za-z]{2,3}(-[A-Za-z0-9]{2,8}){0,2})"'
    while IFS= read -r line || [ -n "$line" ]; do
        if [[ "$line" =~ $lang_re ]]; then LANG_TAG="${BASH_REMATCH[1]}"; break; fi
    done 2>/dev/null < "$PREFS"
    [ "${#LANG_TAG}" -le 20 ] || LANG_TAG=""
fi

WHERE_LABEL="Where it is"
HEADINGS="Delivered, Verification (table), Risks, Out of scope, 📌 Needs you (numbered), Next step"
HERE="${BASH_SOURCE[0]%/*}"
[ "$HERE" != "${BASH_SOURCE[0]}" ] || HERE="."
NOTIFY_LIB="${HERE}/../lib/notify.sh"
# shellcheck source=../lib/notify.sh
if [ -f "$NOTIFY_LIB" ] && . "$NOTIFY_LIB"; then
    WHERE_LABEL="$(devteam_msg "$LANG_TAG" "$WHERE_LABEL" "Onde está" "Dónde está")"
    HEADINGS="$(devteam_msg "$LANG_TAG" "$HEADINGS" \
        "Entregue, Verificação (tabela), Riscos, Fora do escopo, 📌 Precisa de você (numerado), Próximo passo" \
        "Entregado, Verificación (tabla), Riesgos, Fuera de alcance, 📌 Te necesita (numerado), Próximo paso")"
fi

echo "[DEVTEAM:CLOSING] Last message of an activity: open with a heading, \`## ✅\`, \`## ⚠️\` (unverified, missing or blocking) or \`## ❌\`, plus the result. Small change: just 1-3 plain lines below. Larger: Read ${FILE}${WHERE} before writing, then a bold \"${WHERE_LABEL}\" line and \`###\` headings in the user's language: ${HEADINGS}; omit empty. Investigation, no change: conclusion as title, no icon. Not for plans, progress, ordinary answers or review findings."
exit 0
