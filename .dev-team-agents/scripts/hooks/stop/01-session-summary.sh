#!/usr/bin/env bash
# Stop sub-script: (1) stamps the session anchor on entries `devteam memory add` wrote this session
# (ADR-0109 section 5); (2) warns when meaningful changes exist but session-summary has no entry for today.
# Returns exit 2 to surface the warning in the Claude Code UI.
set -euo pipefail

_SS_HOOKS_LIB="$(cd "$(dirname "${BASH_SOURCE[0]}")/../lib" 2>/dev/null && pwd)" || _SS_HOOKS_LIB=""

# Anchor stamp. It runs BEFORE the no-changes fast path: the summary lives outside the repository, so a
# session that only ran `devteam memory add` can look unchanged. Gated on the pending file's existence, so
# a Stop with nothing pending forks no python. Skipped in an unattended run, where the dispatcher runs only
# the `00-` tier and never reaches this script. Fails open.
if [ -n "$_SS_HOOKS_LIB" ] && [ -f "$_SS_HOOKS_LIB/memory-hook.py" ] && command -v python3 >/dev/null 2>&1 \
    && git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    # shellcheck source=scripts/hooks/lib/data-dirs.sh
    . "$_SS_HOOKS_LIB/data-dirs.sh"
    _ss_main="$(cd "$(git rev-parse --git-common-dir 2>/dev/null)/.." 2>/dev/null && pwd)" || _ss_main=""
    if [ -n "$_ss_main" ] && [ -f "$(devteam_state_dir "$_ss_main")/.memory-pending-anchors.json" ]; then
        if [ -n "${DEVTEAM_HOOK_PAYLOAD:-}" ] && [ -f "$DEVTEAM_HOOK_PAYLOAD" ]; then
            python3 -I "$_SS_HOOKS_LIB/memory-hook.py" claim < "$DEVTEAM_HOOK_PAYLOAD" >/dev/null 2>&1 || true
        fi
    fi
fi

# Fast-path: dispatcher sets DEVTEAM_NO_CHANGES=1 when there are no staged/unstaged
# changes and no commits today — nothing to summarise.
[ "${DEVTEAM_NO_CHANGES:-0}" = "1" ] && exit 0

git rev-parse --is-inside-work-tree >/dev/null 2>&1 || exit 0

# shellcheck source=scripts/hooks/lib/session-summary-detect.sh
. "$(dirname "${BASH_SOURCE[0]}")/../lib/session-summary-detect.sh"
# shellcheck source=scripts/hooks/lib/notify.sh
. "$(dirname "${BASH_SOURCE[0]}")/../lib/notify.sh"

# SUMMARY_FILE is exported by session-summary-detect.sh, resolved through the
# `memory-dir` pointer (ADR-0013) — layout 1's user-data/ or layout 2's
# portable project directory in the store.

_ss_lang="$(sed -n 's/.*"language"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$(devteam_prefs_file "$REPO_ROOT")" 2>/dev/null | head -n 1)" || _ss_lang=""
_ss_msg() { devteam_msg "${_ss_lang:-en}" "$@"; }

# _ss_require <headline in the user's language>: the one prompt, for a missing file and a missing day alike.
_ss_require() {
    local headline="$1" english guidance fallback
    english="$(_ss_msg "IMPORTANT: Write the entry in English." \
        "IMPORTANTE: escreva a entrada em inglês." \
        "IMPORTANTE: escribe la entrada en inglés.")"
    guidance="$(_ss_msg \
        "Write the entry with the CLI (title is required; done, decisions, next and agent are optional):" \
        "Escreva a entrada com a CLI (o título é obrigatório; done, decisions, next e agent são opcionais):" \
        "Escribe la entrada con la CLI (el título es obligatorio; done, decisions, next y agent son opcionales):")"
    fallback="$(_ss_msg \
        "If the devteam CLI is not available, edit the file instead and add a new entry at the top:" \
        "Se a CLI devteam não estiver disponível, edite o arquivo e adicione uma nova entrada no topo:" \
        "Si la CLI devteam no está disponible, edita el archivo y añade una nueva entrada al principio:")"
    cat >&2 <<EOF

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 SESSION SUMMARY REQUIRED
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 $headline

 $english

 $guidance

 echo '{"title":"brief task title","done":"what was implemented or changed","decisions":"key choices made and why","next":"what remains or is recommended next"}' | devteam memory add

 $fallback

 ## $NOW | [brief task title]
 **Done**: what was implemented or changed

 **Decisions**: key choices made and why

 **Next**: what remains or is recommended next

 ---
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
EOF
}

# Warn when there are uncommitted/staged changes OR commits were made today.
if [ "$HAS_CHANGES" = true ]; then

    if [ ! -f "$SUMMARY_FILE" ]; then
        _ss_require "$(_ss_msg \
            "Changes detected but $SUMMARY_FILE does not exist." \
            "Mudanças detectadas, mas $SUMMARY_FILE não existe." \
            "Cambios detectados, pero $SUMMARY_FILE no existe.")"
        exit 2
    fi

    if ! grep -q "^## $TODAY" "$SUMMARY_FILE" 2>/dev/null; then
        _ss_require "$(_ss_msg \
            "Changes detected but today's entry ($TODAY) is missing from $SUMMARY_FILE." \
            "Mudanças detectadas, mas a entrada de hoje ($TODAY) não existe em $SUMMARY_FILE." \
            "Cambios detectados, pero falta la entrada de hoy ($TODAY) en $SUMMARY_FILE.")"
        exit 2
    fi
fi
