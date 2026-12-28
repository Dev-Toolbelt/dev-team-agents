#!/usr/bin/env bash
# Stop sub-script: reminds the agent (non-blocking) when the session touched a path
# that an Accepted ADR declares it governs, through its `**Applies to:**` line — see
# .dev-team-agents/skills/shared/adr/SKILL.md § Applies To.
#
# 03e-adr-gap-check.sh catches a decision with no ADR; this one catches the opposite
# gap: code changing under an existing decision nobody re-read. An ADR whose own file
# was touched this session is skipped — whoever edited it has it in view.
#
# "Touched this session" is the checkout-wide set minus the paths only OTHER sessions edited:
# the Stop payload's session id selects the records 05-session-touched.sh keeps, and a path
# that another session's record holds for this tree and this session's does not is dropped.
# A path nobody recorded (a shell edit, a capped record) stays. Without a session id the
# checkout-wide set is used unchanged, which also blames a path another session left dirty.
#
# Patterns are globs (`*`, `?`), anchored, matched against repo-relative paths; `*` also
# crosses `/`. They are never evaluated, expanded against the disk, or handed to bash's own
# glob matcher.
#
# A fork costs ~17 ms in Git Bash, so each grep reads every ADR in one call and only an ADR
# that declares patterns costs one process more, a `grep -E` of its own; none does when no
# touched path matches any pattern at all.
#
# Exit 2 reaches the agent in the same session, once per distinct set of matches
# (`lib/warn-once.sh`, marker `.adr-scope-warned`, or `.adr-scope-warned.<session>` when the
# payload names a session, so two sessions sharing a checkout do not overwrite each other's).
# Claude Code and Codex surface the stderr; the opencode plugin only logs it — the same accepted
# gap as 03e.
set -euo pipefail

[ "${DEVTEAM_NO_CHANGES:-0}" = "1" ] && exit 0

REPO_ROOT="$(git rev-parse --show-toplevel 2>/dev/null)" || exit 0

LIB_DIR="$(dirname "${BASH_SOURCE[0]}")/../lib"
if [ "${DEVTEAM_TOUCHED_COMPUTED:-0}" != "1" ]; then
    # shellcheck source=scripts/hooks/lib/touched-paths.sh
    . "$LIB_DIR/touched-paths.sh"
    DEVTEAM_TOUCHED_PATHS="$(devteam_compute_touched_paths || true)"
fi
[ -n "${DEVTEAM_TOUCHED_PATHS:-}" ] || exit 0

# shellcheck source=scripts/hooks/lib/context-hints.sh
. "$LIB_DIR/context-hints.sh"
# shellcheck source=scripts/hooks/lib/session-touched.sh
. "$LIB_DIR/session-touched.sh"
# The lines of stdin that are not lines of $1. One awk pass, linear in both inputs: grep -vxF -f
# is quadratic on BSD grep. The leading blank line keeps the exclusion file non-empty, which the
# NR==FNR idiom needs (an empty first file would make every input line an exclusion).
subtract_lines() {
    awk 'NR==FNR{s[$0];next} !($0 in s)' <(printf '\n%s\n' "$1") -
}

SESSION_ID=""
if [ -f "${DEVTEAM_HOOK_PAYLOAD:-}" ]; then
    SESSION_ID="$(devteam_hints_session_id "$(head -c 65536 "$DEVTEAM_HOOK_PAYLOAD" 2>/dev/null || true)")"
fi
if [ -n "$SESSION_ID" ]; then
    OTHERS="$(devteam_session_touched_others "$SESSION_ID" "$REPO_ROOT" | sed '/^$/d' | sort -u)"
    if [ -n "$OTHERS" ]; then
        MINE="$(devteam_session_touched_read "$SESSION_ID" "$REPO_ROOT" | sed '/^$/d' || true)"
        ONLY_OTHERS="$(printf '%s\n' "$OTHERS" | subtract_lines "$MINE")"
        if [ -n "$ONLY_OTHERS" ]; then
            DEVTEAM_TOUCHED_PATHS="$(printf '%s\n' "$DEVTEAM_TOUCHED_PATHS" | subtract_lines "$ONLY_OTHERS")"
            [ -n "$DEVTEAM_TOUCHED_PATHS" ] || exit 0
        fi
    fi
fi

# new-adr.sh owns the ADR directory and its naming schemes; ask it rather than
# re-deriving them. It refuses a symlinked directory, and so does this check.
NEW_ADR="$(dirname "${BASH_SOURCE[0]}")/../../new-adr.sh"
[ -f "$NEW_ADR" ] || exit 0
ADR_DIR="$(cd "$REPO_ROOT" && bash "$NEW_ADR" --dir 2>/dev/null)" || exit 0
[ -n "$ADR_DIR" ] && [ -d "$REPO_ROOT/$ADR_DIR" ] && [ ! -L "$REPO_ROOT/$ADR_DIR" ] || exit 0

MAX_PATTERNS=50
MAX_PATTERN_LEN=200
MAX_LINE_LEN=2000
# `read` takes a pipe one byte at a time, so a multi-megabyte line is cut before it gets
# there: in bytes (`cut -c` on BSD fails on invalid UTF-8), with room for a 255-byte name and
# MAX_LINE_LEN four-byte characters, so the character caps below still decide.
MAX_RECORD_BYTES=$((MAX_LINE_LEN * 4 + 512))
# Above this many patterns the combined prefilter grep costs more than the per-ADR greps.
MAX_PREFILTER_PATTERNS=500
# A literal backtick: the patterns are the code spans of the Markdown line.
TICK=$'\x60'
MATCHES=""

# Repository text reaches the agent's context: drop C0 controls (newline kept as the line
# separator) and DEL, then the C1 controls and bidi overrides as UTF-8 byte sequences, and
# cap each line's length.
sanitize() {
    LC_ALL=C tr -d '\000-\011\013-\037\177' |
        LC_ALL=C sed $'s/\xc2[\x80-\x9f]//g; s/\xe2\x80[\xaa-\xae]//g; s/\xe2\x81[\xa6-\xa9]//g' |
        cut -c1-200
}

# A glob becomes an anchored ERE: every regex metacharacter is escaped, `*` becomes `.*`
# and `?` becomes `.`. Matching then runs in grep's regex engine, never in bash's glob
# matcher, which backtracks exponentially on patterns like `*a*a*a*a*b` (bash 3.2) or
# nested `+(…)` groups (bash 4.1+ inside `[[`) and would stall every Stop.
# Converts every glob on stdin, one per line, in one process.
glob_to_ere() {
    LC_ALL=C sed -e 's/[].[^$\\+(){}|]/\\&/g' -e 's/\*/.*/g' -e 's/?/./g' -e 's/^/^/' -e 's/$/$/'
}

# The filename is printed to the agent: only printable ASCII is accepted, which rules out
# newlines, escapes and bidi overrides alike. `|` is the record separator below. LC_ALL=C
# makes the ranges mean bytes; the file list is expanded first, so ADR order still follows
# the user's locale.
files=("$REPO_ROOT/$ADR_DIR"/*.md)
lc_was_set="${LC_ALL+x}"
lc_old="${LC_ALL:-}"
LC_ALL=C
names=()
name_re='^((adr|ADR)-)?[0-9]+-'
touched_lines=$'\n'"$DEVTEAM_TOUCHED_PATHS"$'\n'
for adr in "${files[@]}"; do
    [ -f "$adr" ] && [ ! -L "$adr" ] || continue
    name="${adr##*/}"
    case "$name" in *[!\ -~]* | *'|'*) continue ;; esac
    [[ "$name" =~ $name_re ]] || continue
    # An ADR touched this session is skipped. The expansion is quoted, so it is compared
    # literally: no glob comes from the repository.
    case "$touched_lines" in *$'\n'"$ADR_DIR/$name"$'\n'*) continue ;; esac
    names+=("./$name")
done
if [ -n "$lc_was_set" ]; then LC_ALL="$lc_old"; else unset LC_ALL; fi
[ "${#names[@]}" -gt 0 ] || exit 0

# One grep over the ADRs in FILES, run inside the directory so the names stay short. Not
# through xargs: it counts the environment against a small limit on Windows, and the exported
# touched-path list alone can exceed it, which would end the check unseen.
grep_adrs() {
    (cd "$REPO_ROOT/$ADR_DIR" && grep "$@" "${FILES[@]}" 2>/dev/null) || true
}

FILES=("${names[@]}")
accepted=()
while IFS= read -r name; do
    accepted+=("$name")
done < <(grep_adrs -lE --null '^\*\*Status(:\*\*|\*\*:)[[:space:]]*Accepted' | tr '\000' '\n')
[ "${#accepted[@]}" -gt 0 ] || exit 0

# `--null` ends the filename with a NUL, which bash cannot hold, so it becomes SEP (not \001,
# which bash 3.2 uses internally). A line without it is grep's "Binary file matches" notice,
# and that ADR is not read.
SEP=$'\002'
FILES=("${accepted[@]}")
cands=()
lines=()
while IFS= read -r rec; do
    case "$rec" in *"$SEP"*) ;; *) continue ;; esac
    line="${rec#*"$SEP"}"
    cands+=("${rec%%"$SEP"*}")
    lines+=("${line:0:$MAX_LINE_LEN}")
done < <(grep_adrs -m1 -HE --null '^\*\*Applies to(:\*\*|\*\*:)' | tr '\000' '\002' |
    LC_ALL=C cut -b "1-$MAX_RECORD_BYTES")
[ "${#cands[@]}" -gt 0 ] || exit 0

# `<candidate number> <glob>`, in ADR order; MAX_PATTERNS counts only the globs that pass
# the length limit.
patterns=()
last=0
kept=0
while IFS= read -r rec; do
    n="${rec%%:*}"
    p="${rec#*:}"
    [ -n "$p" ] && [ "${#p}" -le "$MAX_PATTERN_LEN" ] || continue
    [ "$n" = "$last" ] || { last="$n"; kept=0; }
    [ "$kept" -lt "$MAX_PATTERNS" ] || continue
    kept=$((kept + 1))
    patterns+=("$n $p")
done < <(printf '%s\n' "${lines[@]}" | grep -noE "${TICK}[^${TICK}]+${TICK}" | tr -d "$TICK"'\000-\011\013-\037')
[ "${#patterns[@]}" -gt 0 ] || exit 0

eres=()
while IFS= read -r ere; do
    eres+=("$ere")
done < <(printf '%s\n' "${patterns[@]#* }" | glob_to_ere)

# Most sessions touch nothing governed, which one grep with every pattern settles. Its time
# grows with the square of the pattern count, so a large set goes straight to the greps below.
# Only status 1 (no line selected) ends the check: an error leaves it to them too.
if [ "${#eres[@]}" -le "$MAX_PREFILTER_PATTERNS" ]; then
    status=0
    grep -qE -f <(printf '%s\n' "${eres[@]}") <<<"$DEVTEAM_TOUCHED_PATHS" 2>/dev/null || status=$?
    [ "$status" != 1 ] || exit 0
fi

# One grep per ADR that declares patterns. Each NUL-ended record is the candidate number
# followed by that ADR's hits.
match_adrs() {
    local k=0 n exprs
    while [ "$k" -lt "${#patterns[@]}" ]; do
        n="${patterns[$k]%% *}"
        exprs=()
        while [ "$k" -lt "${#patterns[@]}" ] && [ "${patterns[$k]%% *}" = "$n" ]; do
            exprs+=(-e "${eres[$k]}")
            k=$((k + 1))
        done
        printf '%s\n' "$n"
        grep -m 10 -E "${exprs[@]}" <<<"$DEVTEAM_TOUCHED_PATHS" 2>/dev/null || true
        printf '\0'
    done
}

hit_lines=()
hit_owners=()
while IFS= read -r -d '' rec; do
    n="${rec%%$'\n'*}"
    hits="${rec#*$'\n'}"
    while [ "${hits%$'\n'}" != "$hits" ]; do hits="${hits%$'\n'}"; done
    [ -n "$hits" ] || continue
    while IFS= read -r h; do
        hit_lines+=("$h")
        hit_owners+=("$n")
    done <<<"$hits"
done < <(match_adrs)
[ "${#hit_lines[@]}" -gt 0 ] || exit 0

clean=()
while IFS= read -r h; do
    clean+=("$h")
done < <(printf '%s\n' "${hit_lines[@]}" | sanitize)

FILES=()
last=0
for n in "${hit_owners[@]}"; do
    [ "$n" = "$last" ] || FILES+=("${cands[$((n - 1))]}")
    last="$n"
done

# The first `# ` line of each matched ADR, in the same order; one without it has no record.
titled=()
heads=()
while IFS= read -r rec; do
    case "$rec" in *"$SEP"*) ;; *) continue ;; esac
    titled+=("${rec%%"$SEP"*}")
    heads+=("${rec#*"$SEP"}")
done < <(grep_adrs -m1 -H --null '^# ' | tr '\000' '\002' | LC_ALL=C cut -b "1-$MAX_RECORD_BYTES")
titles=()
if [ "${#heads[@]}" -gt 0 ]; then
    while IFS= read -r line; do
        titles+=("$line")
    done < <(printf '%s\n' "${heads[@]}" | sed 's/^# //' | sanitize | tr -d '|')
fi

k=0
t=0
last=0
while [ "$k" -lt "${#hit_lines[@]}" ]; do
    n="${hit_owners[$k]}"
    if [ "$n" != "$last" ]; then
        last="$n"
        name="${cands[$((n - 1))]}"
        title=""
        if [ "$t" -lt "${#titled[@]}" ] && [ "${titled[$t]}" = "$name" ]; then
            title="${titles[$t]:-}"
            t=$((t + 1))
        fi
        name="${name#./}"
        MATCHES="${MATCHES}${ADR_DIR}/${name}|${title:-$name}"$'\n'
    fi
    [ -z "${clean[$k]:-}" ] || MATCHES="${MATCHES}  - ${clean[$k]}"$'\n'
    k=$((k + 1))
done

[ -n "$MATCHES" ] || exit 0

SIGNATURE="$(printf '%s' "$MATCHES" | git hash-object --stdin 2>/dev/null || true)"
# shellcheck source=scripts/hooks/lib/warn-once.sh
. "$LIB_DIR/warn-once.sh"
MARKER=".adr-scope-warned"
[ -z "$SESSION_ID" ] || MARKER=".adr-scope-warned.$SESSION_ID"
devteam_warn_once "$MARKER" "$SIGNATURE" || exit 0
[ -z "$SESSION_ID" ] || devteam_session_touched_prune_markers "$REPO_ROOT"

{
    printf '\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n'
    printf ' CODE GOVERNED BY AN ADR CHANGED\n'
    printf '━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n'
    printf ' This session touched paths an Accepted ADR declares it\n'
    printf ' governs. Re-read each ADR and confirm the change still\n'
    printf ' follows it — or amend or supersede the ADR.\n\n'
    printf '%s' "$MATCHES" | while IFS= read -r m; do
        case "$m" in
            "  - "*) printf '%s\n' "$m" ;;
            *) printf ' %s — %s\n' "${m%%|*}" "${m#*|}" ;;
        esac
    done
    printf '\n See .dev-team-agents/skills/shared/adr/SKILL.md § Applies To.\n'
    printf '━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n'
} >&2
exit 2
