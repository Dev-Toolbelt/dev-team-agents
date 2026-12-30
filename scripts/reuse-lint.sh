#!/usr/bin/env bash
# Enforces the reuse registry against the working diff — the docs layout map's
# `reuse-guidelines` key under the docs write root (lib/docs-root.sh;
# docs/development/reuse-guidelines.md by default).
# No-op (exit 0) when the registry does not exist — absence means no rule
# registered, not a failure. See skills/shared/reuse-guidelines/SKILL.md.
#
# Only `code-pattern` and `path-convention` rows are mechanically checked.
# `design-rule` and `review-rule` rows are parsed and skipped on purpose — they
# have no regex, by design, and are enforced only by the review gate.
#
# Columns: name | type | rule | detection | canonical_ref | scope | severity | added
# The last three are optional, so a five-column registry stays valid.
#
# What is checked: the branch's commits against its base, plus staged, unstaged
# and untracked changes. The Stop hook runs before anything is committed, so a
# committed-only diff would never see the change it exists to catch.
#
# Usage: reuse-lint.sh [--quiet] [--validate]
#   --quiet     no output, exit code only
#   --validate  check the registry itself (regex compiles, canonical_ref exists,
#               known type/severity) instead of the diff
# Exit: 0 clean (advisory findings do not fail), 1 blocking finding or invalid row.
set -euo pipefail

QUIET=0
VALIDATE=0
for arg in "$@"; do
  case "$arg" in
    --quiet) QUIET=1 ;;
    --validate) VALIDATE=1 ;;
  esac
done

REPO_ROOT="$(git rev-parse --show-toplevel 2>/dev/null)" || exit 0
# The registry is the docs layout map's `reuse-guidelines` key (lib/docs-root.sh):
# <docs>/development/reuse-guidelines.md in the development layout, <docs>/reuse-guidelines.md
# in the gated one. Empty means the layout has no registry.
REGISTRY_REL="docs/development/reuse-guidelines.md"
DOCS_ROOT_SH="$(dirname "${BASH_SOURCE[0]}")/lib/docs-root.sh"
# shellcheck source=scripts/lib/docs-root.sh
if [ -f "$DOCS_ROOT_SH" ] && . "$DOCS_ROOT_SH"; then
    REGISTRY_REL="$(devteam_doc_path "$REPO_ROOT" reuse-guidelines)" || exit 0
fi
[ -n "$REGISTRY_REL" ] || exit 0
REGISTRY="$REPO_ROOT/$REGISTRY_REL"
[ -f "$REGISTRY" ] || exit 0
cd "$REPO_ROOT"

_say() { [ "$QUIET" = "1" ] || printf '%s\n' "$*"; }

# The helpers below answer in REPLY: a `$(...)` per table cell is a fork per cell, and
# Git Bash pays for each one.

# Repo-controlled text reaches the agent's prompt through the Stop hook: cap it.
_cap() { REPLY="$1"; [ "${#REPLY}" -gt 120 ] && REPLY="${REPLY:0:120}…"; return 0; }

# Strip surrounding backticks/whitespace a Markdown table cell may carry.
_clean() {
  local s="$1"
  s="${s#"${s%%[![:space:]]*}"}"
  s="${s%"${s##*[![:space:]]}"}"
  s="${s#\`}"
  REPLY="${s%\`}"
}

# grep exits 2 on an invalid pattern; 0/1 both mean it compiled. Back-references
# are refused: the registry is repo-controlled, and `\1` makes BSD grep exponential,
# which would hang every Stop.
_regex_ok() {
  local rc=0
  # shellcheck disable=SC1003 # a literal backslash in the pattern, not an escaped quote
  case "$1" in *'\'[1-9]*) return 1 ;; esac
  grep -E -e "$1" </dev/null >/dev/null 2>&1 || rc=$?
  [ "$rc" -ne 2 ]
}

# A scope is a comma-separated list of globs matched against the repo-relative
# path; `*` crosses directory separators, so `src/api/*` covers nested files.
# Empty or `*` means the whole repository. _set_scope splits one rule's scope once;
# _in_scope then tests each path against it.
GLOBS=() NGLOBS=0 SCOPED=0
_set_scope() {
  local glob parts
  GLOBS=() NGLOBS=0 SCOPED=0
  [ -z "$1" ] && return 0
  SCOPED=1
  # read -a splits without pathname expansion; an unquoted `for in $scope` would
  # expand `src/*` against the working tree.
  IFS=',' read -r -a parts <<<"$1"
  for glob in "${parts[@]}"; do
    _clean "$glob"
    [ -z "$REPLY" ] && continue
    GLOBS[NGLOBS]="$REPLY"
    NGLOBS=$((NGLOBS + 1))
  done
}

_in_scope() {
  local j=0
  [ "$SCOPED" = "0" ] && return 0
  while [ "$j" -lt "$NGLOBS" ]; do
    # shellcheck disable=SC2053 # intentional glob match against the registry's scope
    [[ "$1" == ${GLOBS[j]} ]] && return 0
    j=$((j + 1))
  done
  return 1
}

NAMES=() TYPES=() DETECTS=() REFS=() SCOPES=() SEVS=() ADDEDS=() CELLS=()

# `\|` is how a Markdown table cell carries a literal pipe (a regex alternation).
# Swap it for a unit separator before splitting on `|`, then restore it unescaped.
SEP=$'\x1f'
while IFS= read -r raw; do
  row="${raw//\\|/$SEP}"
  pipes="${row//[^|]/}"
  IFS='|' read -r _ f_name f_type _ f_detect f_ref f_scope f_sev f_added _ <<<"$row"
  _clean "$f_name"; name="$REPLY"
  [ -z "$name" ] && continue
  [ "$name" = "name" ] && continue
  case "$name" in *---*) continue ;; esac
  _cap "$name"; NAMES+=("$REPLY")
  _clean "$f_type"; TYPES+=("$REPLY")
  _clean "$f_detect"; DETECTS+=("${REPLY//$SEP/|}")
  _clean "$f_ref"; _cap "$REPLY"; REFS+=("$REPLY")
  _clean "${f_scope:-}"; scope="$REPLY"
  [ "$scope" = "*" ] && scope=""
  SCOPES+=("${scope//$SEP/|}")
  _clean "${f_sev:-}"; SEVS+=("$REPLY")
  _clean "${f_added:-}"; ADDEDS+=("$REPLY")
  CELLS+=("$((${#pipes} - 1))")
done < <(grep '^|' "$REGISTRY" || true)

[ "${#NAMES[@]}" -gt 0 ] || exit 0

if [ "$VALIDATE" = "1" ]; then
  PROBLEMS=0
  _bad() { PROBLEMS=$((PROBLEMS + 1)); _say "[reuse-lint] INVALID — rule '$1': $2"; }
  for i in "${!NAMES[@]}"; do
    n="${NAMES[$i]}" t="${TYPES[$i]}" d="${DETECTS[$i]}" r="${REFS[$i]}"
    # An unescaped `|` inside a regex shifts every later column; it shows as extra cells.
    [ "${CELLS[$i]}" -gt 8 ] && _bad "$n" "row has ${CELLS[$i]} cells (max 8) — escape a literal | as \\|"
    case "$t" in
      code-pattern)
        if [ -z "$d" ]; then _bad "$n" "code-pattern has an empty detection"
        elif ! _regex_ok "$d"; then _bad "$n" "detection is not a valid extended regex (back-references are not allowed)"; fi ;;
      path-convention)
        case "$d" in path:?*=\>?*) : ;; *) _bad "$n" "detection must be path:<name-glob>=><required-dir>" ;; esac ;;
      design-rule|review-rule) : ;;
      *) _bad "$n" "unknown type '$t'" ;;
    esac
    ref_path="${r%%#*}"
    case "$ref_path" in
      /*|..|../*|*/../*|*/..) _bad "$n" "canonical_ref must be a repo-relative path without .."; ref_path="" ;;
    esac
    if [ -n "$ref_path" ] && [ ! -e "$ref_path" ]; then
      _bad "$n" "canonical_ref '$ref_path' does not exist"
    fi
    case "${SEVS[$i]}" in ""|blocking|advisory) : ;; *) _bad "$n" "severity must be blocking or advisory" ;; esac
    a="${ADDEDS[$i]}"
    if [ -n "$a" ] && ! [[ "$a" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]]; then
      _bad "$n" "added must be YYYY-MM-DD"
    fi
  done
  [ "$PROBLEMS" -gt 0 ] && exit 1
  exit 0
fi

# --- Collect added lines --------------------------------------------------------
TMP="$(mktemp -d 2>/dev/null || mktemp -d -t reuselint)"
trap 'rm -rf "$TMP"' EXIT
PATHS_F="$TMP/paths" LINES_F="$TMP/lines" FILES_F="$TMP/files" NAMES_F="$TMP/names"
: >"$PATHS_F"; : >"$LINES_F"; : >"$FILES_F"

# `.dev-team-agents/` is the installed framework — immutable, replaced on update, and
# materialized as untracked copies in some bind modes. It is never project code.
PATHSPEC=(-- . ':(exclude).dev-team-agents')
UNTRACKED_MAX_BYTES=1048576

# The user's diff settings (noprefix, mnemonicPrefix, external diff, textconv) are
# pinned off; and the file path is never read out of a diff header — git C-quotes
# names with quotes, backslashes or control characters there. Paths are listed with
# -z. One diff then covers all of them, and a section counts only when its header is
# exactly the one a listed path predicts; a path that no header matched (a quoted
# name, an empty diff) is diffed on its own.
GIT_LIST=(git -c core.quotepath=false diff --no-ext-diff --no-textconv --no-color)
# --unified implies a patch, so the listing command must not carry it.
GIT_DIFF=("${GIT_LIST[@]}" --unified=0)

# Appends the added lines of one file's diff (stdin) to the path/line files. Values go
# through ENVIRON, not `awk -v`, which would interpret backslashes in a file name.
_record_hunks() {
  RL_F="$1" RL_PF="$PATHS_F" RL_LF="$LINES_F" awk '
    BEGIN { f = ENVIRON["RL_F"]; pf = ENVIRON["RL_PF"]; lf = ENVIRON["RL_LF"] }
    /^diff --git / { h = 0; next }
    /^@@/ { h = 1; next }
    h && /^\+/ { print f >> pf; print substr($0, 2) >> lf }
  '
}

# _record_range <rev-args...> — every non-deleted file the range changes.
# Renames are off so a renamed file is all added lines, as when it is diffed alone.
_record_range() {
  local meta f names="" alone=""
  while IFS= read -r -d '' meta && IFS= read -r -d '' f; do
    case "$f" in *$'\n'*) continue ;; esac
    printf '%s\n' "$f" >&3
    case "$meta" in
      # A submodule's section depends on diff.submodule: always diffed on its own.
      ':160000 '* | :??????' 160000 '*) alone="$alone$f"$'\n' ;;
      *) names="$names$f"$'\n' ;;
    esac
  done < <("${GIT_LIST[@]}" --raw -z --no-renames --diff-filter=d "$@" "${PATHSPEC[@]}" 2>/dev/null || true)

  if [ -n "$names" ]; then
    printf '%s' "$names" >"$NAMES_F"
    # Prints the listed paths that got no section.
    alone="$alone$("${GIT_DIFF[@]}" --no-renames --src-prefix=a/ --dst-prefix=b/ --diff-filter=d "$@" "${PATHSPEC[@]}" 2>/dev/null |
      LC_ALL=C RL_NF="$NAMES_F" RL_PF="$PATHS_F" RL_LF="$LINES_F" awk '
        BEGIN {
          nf = ENVIRON["RL_NF"]; pf = ENVIRON["RL_PF"]; lf = ENVIRON["RL_LF"]
          while ((getline n < nf) > 0) listed["diff --git a/" n " b/" n] = n
        }
        /^diff --git / { h = 0; known = ($0 in listed); if (known) { f = listed[$0]; seen[$0] = 1 } next }
        /^@@/ { h = known; next }
        h && /^\+/ { print f >> pf; print substr($0, 2) >> lf }
        END { for (k in listed) if (!(k in seen)) print listed[k] }
      ')" || true
  fi

  [ -n "$alone" ] || return 0
  while IFS= read -r f; do
    [ -n "$f" ] || continue
    # Literal: a glob character in the name must not match another file.
    "${GIT_DIFF[@]}" "$@" -- ":(literal)$f" 2>/dev/null | _record_hunks "$f" || true
  done <<<"$alone"
}

exec 3>>"$FILES_F"
DIFF_RANGE="${REUSE_LINT_DIFF_RANGE:-}"
if [ -z "$DIFF_RANGE" ]; then
  # A repository without origin/HEAD (one wired with `git remote add`) is common;
  # under `set -o pipefail` a bare symbolic-ref used to abort the whole lint.
  BASE="$(git symbolic-ref --short refs/remotes/origin/HEAD 2>/dev/null || true)"
  if [ -z "$BASE" ]; then
    for cand in origin/main origin/master main master; do
      if git rev-parse --verify --quiet "$cand^{commit}" >/dev/null 2>&1; then BASE="$cand"; break; fi
    done
  fi
  [ -n "$BASE" ] && DIFF_RANGE="${BASE}...HEAD"
fi

case "$DIFF_RANGE" in -*) DIFF_RANGE="" ;; esac
[ -n "$DIFF_RANGE" ] && _record_range "$DIFF_RANGE"
if git rev-parse --verify --quiet HEAD >/dev/null 2>&1; then
  _record_range HEAD
else
  _record_range --cached
fi

SKIPPED_LARGE=0 SKIPPED_NAMES=""
CHUNK=() CHUNK_N=0 CHUNK_LEN=0

# Records the text files of the pending chunk of untracked paths (each `./`-prefixed, so
# none reads as an option, stdin or an awk assignment): one grep, find and awk per chunk.
# "Text" means `grep -Iq .`. A file past GNU grep's first 32 KB read is asked on its own:
# in a batch the buffer grows, and a late NUL byte would turn it binary.
_record_untracked() {
  local t n=0 kept=0 longs=0 nshort=0 long=$'\n' found=$'\n' large=$'\n' short text keep
  [ "$CHUNK_N" -gt 0 ] || return 0
  while IFS= read -r t; do
    long="$long$t"$'\n'
    longs=$((longs + 1))
  done < <(find "${CHUNK[@]}" -prune -size +32768c -print 2>/dev/null)
  for t in "${CHUNK[@]}"; do
    case "$long" in *$'\n'"$t"$'\n'*) continue ;; esac
    short[nshort]="$t"
    nshort=$((nshort + 1))
  done
  if [ "$nshort" -gt 0 ]; then
    while IFS= read -r t; do
      found="$found$t"$'\n'
    done < <(grep -Il . "${short[@]}" 2>/dev/null)
  fi
  for t in "${CHUNK[@]}"; do
    case "$long" in
      *$'\n'"$t"$'\n'*) grep -Iq . "$t" 2>/dev/null || continue ;;
      *) case "$found" in *$'\n'"$t"$'\n'*) ;; *) continue ;; esac ;;
    esac
    text[n]="$t"
    n=$((n + 1))
  done
  CHUNK=() CHUNK_N=0 CHUNK_LEN=0
  [ "$n" -gt 0 ] || return 0
  if [ "$longs" -gt 0 ]; then
    while IFS= read -r t; do
      large="$large$t"$'\n'
      SKIPPED_LARGE=$((SKIPPED_LARGE + 1))
      [ "$SKIPPED_LARGE" -le 5 ] && SKIPPED_NAMES="$SKIPPED_NAMES ${t#./}"
    done < <(find "${text[@]}" -prune -size +"$UNTRACKED_MAX_BYTES"c -print 2>/dev/null)
  fi
  for t in "${text[@]}"; do
    case "$large" in *$'\n'"$t"$'\n'*) continue ;; esac
    keep[kept]="$t"
    kept=$((kept + 1))
  done
  [ "$kept" -gt 0 ] || return 0
  RL_PF="$PATHS_F" RL_LF="$LINES_F" awk '
    BEGIN { pf = ENVIRON["RL_PF"]; lf = ENVIRON["RL_LF"] }
    FNR == 1 { f = substr(FILENAME, 3) }
    { print f >> pf; print >> lf }' "${keep[@]}"
}

while IFS= read -r -d '' f; do
  # A symlink is never followed: an untracked link could point outside the repository.
  [ -L "$f" ] && continue
  [ -f "$f" ] || continue
  case "$f" in *$'\n'*) continue ;; esac
  printf '%s\n' "$f" >&3
  CHUNK[CHUNK_N]="./$f"
  CHUNK_N=$((CHUNK_N + 1))
  CHUNK_LEN=$((CHUNK_LEN + ${#f} + 3))
  # Windows caps a command line near 32 KB.
  if [ "$CHUNK_N" -ge 200 ] || [ "$CHUNK_LEN" -ge 8000 ]; then _record_untracked; fi
done < <(git ls-files -z --others --exclude-standard "${PATHSPEC[@]}" 2>/dev/null || true)
_record_untracked
exec 3>&-
if [ "$SKIPPED_LARGE" -gt 0 ]; then
  _say "[reuse-lint] SKIPPED — $SKIPPED_LARGE untracked text file(s) over ${UNTRACKED_MAX_BYTES} bytes not scanned:$SKIPPED_NAMES"
fi

# --- Check ----------------------------------------------------------------------
# Findings are collected as <B|A><message> and deduplicated once at the end.
REPORTS=() NREPORTS=0

_report() {
  local mark=B
  [ "$1" = "advisory" ] && mark=A
  REPORTS[NREPORTS]="$mark$2"
  NREPORTS=$((NREPORTS + 1))
}

HITS="$TMP/hits" SORTED_F=""

for i in "${!NAMES[@]}"; do
  n="${NAMES[$i]}" t="${TYPES[$i]}" d="${DETECTS[$i]}" r="${REFS[$i]}" s="${SCOPES[$i]}" sev="${SEVS[$i]}"
  case "$t" in
    code-pattern)
      [ -n "$d" ] || continue
      # The search doubles as the validity check; only exit 2 (or a back-reference,
      # which must never run) is looked at again.
      rc=2
      # shellcheck disable=SC1003 # a literal backslash in the pattern, not an escaped quote
      case "$d" in
        *'\'[1-9]*) : ;;
        *) rc=0; grep -anE -e "$d" "$LINES_F" >"$HITS" 2>/dev/null || rc=$? ;;
      esac
      if [ "$rc" -eq 2 ] && ! _regex_ok "$d"; then
        _report blocking "rule '$n' has an invalid detection regex — fix the registry row (run reuse-lint.sh --validate)"
        continue
      fi
      [ "$rc" -eq 0 ] || continue
      _set_scope "$s"
      # Matching line numbers → their paths in one awk pass, deduplicated.
      while IFS= read -r p; do
        [ -n "$p" ] || continue
        _in_scope "$p" || continue
        _report "$sev" "$p: matches '$n' rule, use $r instead"
      done < <(LC_ALL=C awk 'NR == FNR { want[substr($0, 1, index($0, ":") - 1)] = 1; next } FNR in want' "$HITS" "$PATHS_F" | sort -u || true)
      ;;
    path-convention)
      name_glob="${d#path:}"
      name_glob="${name_glob%%=>*}"
      required_dir="${d#*=>}"
      [ -n "$name_glob" ] && [ -n "$required_dir" ] || continue
      if [ -z "$SORTED_F" ]; then
        SORTED_F="$TMP/sorted"
        sort -u "$FILES_F" >"$SORTED_F"
      fi
      _set_scope "$s"
      while IFS= read -r p; do
        [ -n "$p" ] || continue
        _in_scope "$p" || continue
        base="${p##*/}"
        # shellcheck disable=SC2053 # intentional glob match against the registry's name-glob/dir-prefix
        if [[ "$base" == $name_glob ]] && [[ "$p" != $required_dir* ]]; then
          _report "$sev" "$p: violates '$n' path-convention, must live under $required_dir"
        fi
      done <"$SORTED_F"
      ;;
  esac
done

BLOCKING=0
if [ "$NREPORTS" -gt 0 ]; then
  while IFS= read -r line; do
    case "$line" in
      A*) _say "[reuse-lint] ADVISORY — ${line#?}" ;;
      *)
        BLOCKING=$((BLOCKING + 1))
        _say "[reuse-lint] BLOCKED — ${line#?}"
        ;;
    esac
  done < <(printf '%s\n' "${REPORTS[@]}" | LC_ALL=C awk '!seen[substr($0, 2)]++')
fi

[ "$BLOCKING" -gt 0 ] && exit 1
exit 0
