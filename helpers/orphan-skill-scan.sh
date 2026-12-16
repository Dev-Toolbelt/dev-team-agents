#!/usr/bin/env bash
# Scans for orphaned skills and broken skill references across agents/, commands/.
#
# Orphaned  — skill exists in skills/ but no consumer file loads it (by path or name).
# Broken    — a consumer file references a skills/.../SKILL.md path that does not exist.
#
# Broken references are repaired in place when the skill can be located by its
# directory basename (the moved-skill case); anything else is reported, never
# deleted. This script runs unattended from the Stop hook.
# Orphaned skills produce an ACTION REQUIRED block for Claude to act on.
# Unreferenced — a *.md under a skill's references/ or sections/ that no skill
# points to (by filename mention in its skill, full path, or a version placeholder
# such as <N> in a filename pattern); reported only.
#
# Usage:
#   bash helpers/orphan-skill-scan.sh                # full scan + auto-fix
#   bash helpers/orphan-skill-scan.sh --quiet        # suppress output when clean
#   bash helpers/orphan-skill-scan.sh --errors-only  # suppress WARN/ACTION SUGGESTED; show ACTION REQUIRED only
set -euo pipefail

ERRORS_ONLY=false
for arg in "$@"; do
    [ "$arg" = "--errors-only" ] && ERRORS_ONLY=true
done

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
AGENTS_DIR="$REPO_ROOT/agents"
COMMANDS_DIR="$REPO_ROOT/commands"
SKILLS_DIR="$REPO_ROOT/skills"
CLAUDE_MD="$REPO_ROOT/CLAUDE.md"

# ── Parse user-invocable skills (excluded from orphan check) ─────────────────
# Reads the "User-Invocable Skills" table from CLAUDE.md.
USER_INVOCABLE=()
if [ -f "$CLAUDE_MD" ]; then
    while IFS= read -r line; do
        if [[ "$line" =~ ^\|[[:space:]]*\`([a-zA-Z0-9_-]+)\`[[:space:]]*\| ]]; then
            USER_INVOCABLE+=("${BASH_REMATCH[1]}")
        fi
    done < <(awk '/User-Invocable Skills/{found=1} found && /^\|/{print} found && /^(##|###) /{found=0}' "$CLAUDE_MD")
fi

# Deprecation stubs are meant to have no consumer. Drop the entry together with the skill.
DEPRECATED_SKILLS=("model-identity")

is_deprecated() {
    local dep
    for dep in "${DEPRECATED_SKILLS[@]:-}"; do
        [ "$dep" = "$1" ] && return 0
    done
    return 1
}

is_user_invocable() {
    local name="$1"
    local inv
    for inv in "${USER_INVOCABLE[@]:-}"; do
        [ "$inv" = "$name" ] && return 0
    done
    return 1
}

# ── Collect consumer files (agents + commands) ──────────────────────────────
CONSUMER_FILES=()
while IFS= read -r f; do
    CONSUMER_FILES+=("$f")
done < <(find "$AGENTS_DIR" "$COMMANDS_DIR" -name "*.md" 2>/dev/null | sort)

# ── Phase 1: Repair broken path references in consumer files ─────────────────
# This phase runs UNATTENDED from the Stop hook, so it must never destroy
# content. A broken reference is repaired only when the skill can be located
# unambiguously by its directory basename (the moved-skill case). Anything else
# is reported for a human to resolve.
#
# It previously ran `sed "/$ref/d"`, deleting the whole line. On a routing-table
# row that took the detection signals with it — silently, on every Stop. Do not
# reintroduce a delete here.
FIXED_MSGS=()
UNRESOLVED_MSGS=()

for consumer_file in "${CONSUMER_FILES[@]}"; do
    broken_refs=()
    while IFS= read -r ref; do
        [ -z "$ref" ] && continue
        [ ! -f "$REPO_ROOT/$ref" ] && broken_refs+=("$ref")
    done < <(grep -oE 'skills/[a-zA-Z0-9/_-]+/SKILL\.md' "$consumer_file" 2>/dev/null || true)

    for ref in "${broken_refs[@]:-}"; do
        [ -z "$ref" ] && continue
        rel_consumer="${consumer_file#"$REPO_ROOT"/}"

        # Locate the skill by directory basename: skills/<cat>/<name>/SKILL.md
        skill_name=$(basename "$(dirname "$ref")")
        matches=()
        while IFS= read -r m; do
            [ -n "$m" ] && matches+=("${m#"$REPO_ROOT"/}")
        done < <(find "$SKILLS_DIR" -type d -name "$skill_name" \
                 -exec test -f '{}/SKILL.md' \; -print 2>/dev/null | sort)

        if [ "${#matches[@]}" -eq 1 ]; then
            new_ref="${matches[0]}/SKILL.md"
            # Single quotes are required: these are sed programs, not strings to
            # expand — `&` and the bracket class must reach sed verbatim.
            # shellcheck disable=SC2016
            old_e=$(printf '%s\n' "$ref"     | sed 's/[[\.*^$()+?{|/]/\\&/g')
            # shellcheck disable=SC2016
            new_e=$(printf '%s\n' "$new_ref" | sed 's/[[\.*^$&/]/\\&/g')
            if sed -i.bak "s/$old_e/$new_e/g" "$consumer_file" 2>/dev/null; then
                rm -f "${consumer_file}.bak"
                FIXED_MSGS+=("  · $rel_consumer: repaired path → $new_ref")
            fi
        else
            UNRESOLVED_MSGS+=("  · $rel_consumer: broken ref → $ref")
        fi
    done
done

# ── Phase 2: Detect orphaned skills ──────────────────────────────────────────
# Pre-build a single combined consumer text so Phase 2 needs only 2 greps per
# skill instead of 2 × N_consumers greps (O(skills) vs O(skills × consumers)).
COMBINED_TMP=$(mktemp "${TMPDIR:-/tmp}/devteam-consumers.XXXXXX")
trap 'rm -f "$COMBINED_TMP"' EXIT
if [ ${#CONSUMER_FILES[@]} -gt 0 ]; then
    cat "${CONSUMER_FILES[@]}" > "$COMBINED_TMP" 2>/dev/null || true
fi

ORPHAN_MSGS=()
DUPLICATE_MSGS=()

while IFS= read -r skill_file; do
    rel_path="${skill_file#"$REPO_ROOT"/}"
    skill_dir="$(dirname "$skill_file")"
    skill_name="$(basename "$skill_dir")"

    # Skip entries inside references/ or sections/ subdirectories
    [[ "$rel_path" == *"/references/"* ]] && continue
    [[ "$rel_path" == *"/sections/"* ]] && continue

    # Skip user-invocable skills
    is_user_invocable "$skill_name" && continue
    is_deprecated "$skill_name" && continue

    referenced=false
    # A vendored third-party skill is loaded through the framework skill that
    # routes to it (skills/third-party/README.md), not directly by an agent.
    if [[ "$rel_path" == skills/third-party/* ]]; then
        grep -rqF --include=SKILL.md --exclude-dir=third-party "\`${skill_name}\`" "$SKILLS_DIR" 2>/dev/null \
            && continue
    fi
    if grep -q "$rel_path" "$COMBINED_TMP" 2>/dev/null; then
        referenced=true
    elif grep -qE "\`${skill_name}\`|[^a-zA-Z0-9_-]${skill_name}[[:space:]]+(skill|Skill)|[Ss]kill[[:space:]]+\`?${skill_name}\`?" \
             "$COMBINED_TMP" 2>/dev/null; then
        referenced=true
    fi

    if [ "$referenced" = false ]; then
        category="$(echo "$rel_path" | cut -d'/' -f2)"
        case "$category" in
            shared)       suggested="all coding agents or commands" ;;
            architecture) suggested="software-architect, backend-developer, or frontend-developer" ;;
            testing)      suggested="backend-test-specialist or frontend-test-specialist" ;;
            security)     suggested="security-specialist or qa-specialist" ;;
            design)       suggested="ui-ux-designer or frontend-developer" ;;
            devops)       suggested="devops-specialist" ;;
            integrations) suggested="backend-developer or devops-specialist (inspect skill content to decide)" ;;
            ui-libraries) suggested="frontend-developer or ui-ux-designer" ;;
            *)            suggested="(inspect skill content to determine the right agent)" ;;
        esac
        ORPHAN_MSGS+=("  · $rel_path\n    → Suggested consumer: $suggested\n    → Add a load reference matching the existing skill-loading pattern")
    fi
done < <(find "$SKILLS_DIR" -name "SKILL.md" | sort)

# ── Phase 3: Detect duplicate skill loads in same consumer file ──────────────
# A bare path regex cannot tell a load directive from a narrative mention, so it
# reports prose ("… via the adr skill") as a second load. The awk
# program below extracts only paths that appear as an actual load directive:
#
#   counted   Load `path` · Apply `path` · Follow `path` · When X, load `path`
#             - `path` — description   (top-level skill-load bullet list)
#   ignored   | trigger | `path` |     (conditional load tables — one row per
#                                       trigger is legitimate, not a duplicate)
#             nested/indented list items (branches of one decision cascade, and
#                                       instruction blocks aimed at sub-agents)
#             "… load `path` …"        (quoted prompts passed to another agent)
#             prose connectors: "defined in `path`", "table in `path`",
#                               "the `x` skill (`path`)", "format from `path`",
#                               "the Hard rule in `path`", "the guard in `path`"
# Single-quoted on purpose: this is an awk program, not a shell string.
# shellcheck disable=SC2016
LOAD_DIRECTIVE_AWK='
{
  line = $0
  if (line ~ /^[[:space:]]*\|/) next            # table row
  if (line ~ /^[[:space:]][[:space:]]+/) next   # nested list item / continuation
  gsub(/"[^"]*"/, " ", line)                    # drop quoted sub-agent instructions
  gsub(/\.dev-team-agents\//, "", line)         # the exemptions below look at what precedes `skills/`
  while (match(line, /skills\/[a-zA-Z0-9\/_-]+\/SKILL\.md/)) {
    before = substr(line, 1, RSTART - 1)
    path   = substr(line, RSTART, RLENGTH)
    if (before !~ /(^|[^a-zA-Z])(defined in|described in|documented in|table in|format from|listed in|rule in|guard in|see|skill) *\(?`?$/)
      print path
    line = substr(line, RSTART + RLENGTH)
  }
}'

for consumer_file in "${CONSUMER_FILES[@]}"; do
    rel_consumer="${consumer_file#"$REPO_ROOT"/}"
    while IFS= read -r dup_path; do
        [ -z "$dup_path" ] && continue
        DUPLICATE_MSGS+=("  · $rel_consumer loads $dup_path more than once")
    done < <(
        awk "$LOAD_DIRECTIVE_AWK" "$consumer_file" 2>/dev/null \
          | sort | uniq -d || true
    )
done

# ── Phase 4: Reference files no skill points to ─────────────────────────────
# Every *.md under a references/ or sections/ directory of a non-vendored skill
# must be reachable by one of:
#   1. a filename mention in any other .md of the owning skill (with a boundary,
#      so config.md is not satisfied by loki-config.md; when several files of the
#      skill share a basename the relative path is required),
#   2. a full repo-relative path mention from agents/, commands/, skills/,
#      templates/ or CLAUDE.md,
#   3. a version placeholder such as <N> in a filename pattern of the owning skill
#      (legacy-routing-v<N>.md); the pattern must keep at least 3 literal
#      characters besides .md, so a bare <feature>.md never counts.
# Rule 3 patterns come from repository content, so they are converted to an
# anchored ERE and matched with grep -E, never with bash's own matcher
# (docs/wiki/bash/matching-untrusted-globs.md). The corpora are built once.
# Report only — never delete or auto-fix.
UNREF_MSGS=()

# Rule 2 corpus: every skills/.../x.md path a consumer file other than the file
# itself mentions, once, newline-delimited.
MENTIONS=$(cd "$REPO_ROOT" && grep -rHoE --include='*.md' --exclude-dir=third-party \
    '(^|[^A-Za-z0-9_./-])(\.dev-team-agents/)?skills/[A-Za-z0-9_./-]+\.md' agents commands skills templates CLAUDE.md 2>/dev/null \
    | sed -E -e 's#^([^:]+):[^A-Za-z0-9_./-]#\1:#' -e 's#^([^:]+):\.dev-team-agents/skills/#\1:skills/#' \
    | awk -F: '$1 != $2 { print $2 }' | sort -u || true)
MENTIONS=$'\n'"$MENTIONS"$'\n'

# Rule 1 matcher: literal search (no regex built from file names). $1/$2 are the
# accepted names, $self the file under test. With dirs=1 a name may be preceded by
# directory segments (a unique basename); otherwise it needs a clean left boundary.
# shellcheck disable=SC2016
RULE1_AWK='
function leftok(s, pos,   p, c) {
    p = pos - 1
    while (1) {
        if (p < 1) return 1
        c = substr(s, p, 1)
        if (c == "/" && dirs) {
            p--
            while (p >= 1 && substr(s, p, 1) ~ /[A-Za-z0-9_.-]/) p--
            continue
        }
        return (c !~ /[A-Za-z0-9_.\/-]/)
    }
}
function mentions(s, name,   from, i, rest, end) {
    from = 1
    while ((i = index(substr(s, from), name)) > 0) {
        i += from - 1
        end = substr(s, i + length(name), 1)
        if (leftok(s, i) && end !~ /[A-Za-z0-9_-]/) return 1
        from = i + 1
    }
    return 0
}
BEGIN { FS = "\t" }
{
    f = $1; line = substr($0, length($1) + 2)
    if (f == self) next
    if (mentions(line, n1) || (n2 != "" && mentions(line, n2))) { found = 1 }
}
END { exit !found }'

# Rule 3 matcher: token patterns from repository content, matched in awk (ERE, no
# bash matcher). A version placeholder <N> matches any run of characters; the literal
# segments are compared with index/substr (no regex escaping, so every awk agrees)
# and the pattern must keep at least 3 literal characters besides .md.
# shellcheck disable=SC2016
RULE3_AWK='
{
    t = $0
    if (length(t) > 200) next
    lit = t
    gsub(/<[A-Za-z]+>/, "", lit)
    sub(/\.md$/, "", lit)
    if (length(lit) < 3) next
    n = split(t, seg, /<[A-Za-z]+>/)
    if (n == 1) { if (base == t) found = 1; next }
    if (substr(base, 1, length(seg[1])) != seg[1]) next
    rest = substr(base, length(seg[1]) + 1)
    ok = 1
    for (i = 2; i < n && ok; i++) {
        if (seg[i] == "") continue
        at = index(rest, seg[i])
        if (at == 0) ok = 0
        else rest = substr(rest, at + length(seg[i]))
    }
    if (!ok || length(rest) < length(seg[n])) next
    if (seg[n] == "" || substr(rest, length(rest) - length(seg[n]) + 1) == seg[n]) found = 1
}
END { exit !found }'

cur_owner=""
OWNER_CORPUS=""
OWNER_TOKENS=""
OWNER_REFS=""

while IFS= read -r ref_file; do
    rel_ref="${ref_file#"$REPO_ROOT"/}"
    ref_base="${ref_file##*/}"

    owner_a="${rel_ref%%/references/*}"
    owner_b="${rel_ref%%/sections/*}"
    owner_rel="$owner_a"
    [ "${#owner_b}" -lt "${#owner_rel}" ] && owner_rel="$owner_b"
    owner_dir="$REPO_ROOT/$owner_rel"

    if [ ! -f "$owner_dir/SKILL.md" ]; then
        UNREF_MSGS+=("  · $rel_ref (no SKILL.md in $owner_rel)")
        continue
    fi

    if [ "$owner_rel" != "$cur_owner" ]; then
        cur_owner="$owner_rel"
        # shellcheck disable=SC2016
        OWNER_CORPUS=$(find "$owner_dir" -type f -name '*.md' -print0 2>/dev/null \
            | xargs -0 awk -v OFS='\t' '{ print FILENAME, $0 }' 2>/dev/null || true)
        OWNER_TOKENS=$(printf '%s\n' "$OWNER_CORPUS" | awk -F'\t' '{
            line = substr($0, length($1) + 2)
            while (match(line, /[A-Za-z0-9_.-]*<[A-Za-z]+>[A-Za-z0-9_.<>-]*\.md/)) {
                print substr(line, RSTART, RLENGTH); line = substr(line, RSTART + RLENGTH)
            }
        }' | sort -u || true)
        OWNER_REFS=$(find "$owner_dir" -type f -name '*.md' \( -path '*/references/*' -o -path '*/sections/*' \) 2>/dev/null)
    fi

    found=false
    rel_in_skill="${ref_file#"$owner_dir"/}"

    # Rule 2: a consumer file names its full repo-relative path (literal compare)
    [[ "$MENTIONS" == *$'\n'"$rel_ref"$'\n'* ]] && found=true

    # Rule 1: another .md in the owning skill names it (boundary-checked); when the
    # basename is shared inside the skill, its relative path is required
    if [ "$found" = false ]; then
        shared=0
        while IFS= read -r other; do
            [ "${other##*/}" = "$ref_base" ] && shared=$((shared + 1))
        done <<EOF_REFS
$OWNER_REFS
EOF_REFS
        if [ "$shared" -gt 1 ]; then
            n1="$rel_in_skill"
            n2="${rel_in_skill#references/}"
            n2="${n2#sections/}"
            { [ "$n2" = "$rel_in_skill" ] || [[ "$n2" != */* ]]; } && n2=""
            dirs=0
        else
            n1="$ref_base"; n2=""; dirs=1
        fi
        if printf '%s\n' "$OWNER_CORPUS" | awk -v self="$ref_file" -v n1="$n1" -v n2="$n2" -v dirs="$dirs" "$RULE1_AWK"; then
            found=true
        fi
    fi

    # Rule 3: a version-placeholder filename pattern of the owning skill matches it
    if [ "$found" = false ] && [ -n "$OWNER_TOKENS" ]; then
        if printf '%s\n' "$OWNER_TOKENS" | awk -v base="$ref_base" "$RULE3_AWK"; then
            found=true
        fi
    fi

    [ "$found" = false ] && UNREF_MSGS+=("  · $rel_ref")
done < <(find "$SKILLS_DIR" -type f -name '*.md' \( -path '*/references/*' -o -path '*/sections/*' \) \
           -not -path "$SKILLS_DIR/third-party/*" 2>/dev/null | sort)

# ── Output ────────────────────────────────────────────────────────────────────
EFFECTIVE_DUPLICATE_COUNT=0
[ "$ERRORS_ONLY" = false ] && EFFECTIVE_DUPLICATE_COUNT=${#DUPLICATE_MSGS[@]}

if [ ${#FIXED_MSGS[@]} -eq 0 ] && [ ${#ORPHAN_MSGS[@]} -eq 0 ] && [ ${#UNRESOLVED_MSGS[@]} -eq 0 ] && [ ${#UNREF_MSGS[@]} -eq 0 ] && [ "$EFFECTIVE_DUPLICATE_COUNT" -eq 0 ]; then
    [[ "${1:-}" != "--quiet" && "${1:-}" != "--errors-only" ]] && echo "orphan-skill-scan: clean ✓"
    exit 0
fi

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo " ORPHAN SKILL SCAN"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

if [ ${#FIXED_MSGS[@]} -gt 0 ]; then
    echo ""
    echo " AUTO-FIXED — Broken references repointed to the skill's new location:"
    for msg in "${FIXED_MSGS[@]}"; do
        echo "$msg"
    done
    echo "   → Verify the surrounding text still reads correctly after the move."
fi

if [ ${#UNRESOLVED_MSGS[@]} -gt 0 ]; then
    echo ""
    echo " ACTION REQUIRED — Broken references that could not be resolved:"
    for msg in "${UNRESOLVED_MSGS[@]}"; do
        echo "$msg"
    done
    echo "   → The skill was deleted, or its basename is ambiguous across categories."
    echo "   → Repoint the reference by hand, or remove it if the skill is gone."
fi

if [ ${#ORPHAN_MSGS[@]} -gt 0 ]; then
    echo ""
    echo " ACTION REQUIRED — Skills with no agent reference:"
    for msg in "${ORPHAN_MSGS[@]}"; do
        printf "%b\n" "$msg"
    done
    echo ""
    echo " Fix: add a reference in the suggested agent file."
    echo " Use the full path form or name form already present"
    echo " in that agent's skill-loading section."
fi

if [ ${#UNREF_MSGS[@]} -gt 0 ]; then
    echo ""
    echo " ACTION REQUIRED — Reference files no skill points to:"
    for msg in "${UNREF_MSGS[@]}"; do
        echo "$msg"
    done
    echo "   → Add a pointer to it from the owning SKILL.md routing table or a sibling reference,"
    echo "     or fold it into the file that covers the same topic."
fi

if [ ${#DUPLICATE_MSGS[@]} -gt 0 ] && [ "$ERRORS_ONLY" = false ]; then
    echo ""
    echo " ACTION SUGGESTED — duplicate skill loads detected:"
    for msg in "${DUPLICATE_MSGS[@]}"; do
        echo "$msg"
    done
    echo "  Suggested fix: Edit <file>, find the duplicate load reference, and remove"
    echo "  the redundant occurrence (keep the first/canonical one in the skill gate)."
fi

echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
exit 0
