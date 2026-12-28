#!/usr/bin/env bash
# orphan-template-scan.sh — Detect templates that no consumer references, and
# references that do not actually resolve at runtime.
#
# Matching a bare basename anywhere in a consumer only proves the name is
# mentioned — not that an agent following the reference can open the file.
# `templates/` ships to `.dev-team-agents/templates/` and is never symlinked into
# `.claude/` (unlike agents/, skills/ and commands/), so a bare relative path such
# as `templates/plan-template.md` resolves in this repo but not from the root of
# an installed project. Reporting those as healthy is worse than not scanning.
#
# Reference classes:
#   resolvable   `.dev-team-agents/templates/<file>`         — installed path
#                `$SCRIPT_DIR/../templates/<file>` and kin   — self-anchored path
#                bare `templates/<file>` in a repo-only consumer (see below)
#   unreachable  bare `templates/<file>` in a shipped consumer — no such path at a
#                                                               project root
#   ignored      the basename with no path at all — prose, not a path reference:
#                neither evidence of health nor a broken link
#
# Consumer contexts:
#   shipped   agents/ skills/ commands/ scripts/ — run with cwd = project root of
#             an *installed* project, so only installed/self-anchored paths work.
#   repo      CLAUDE.md CLAUDE-md/ helpers/ — this repository's own files, run with
#             cwd = repo root, where a bare `templates/…` path does resolve.
#
# Exit 0 always (informational only); use --quiet to suppress clean output.
set -euo pipefail

QUIET=false
[[ "${1:-}" == "--quiet" ]] && QUIET=true

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TEMPLATES_DIR="$REPO_ROOT/templates"

SHIPPED_CONSUMERS="agents skills commands scripts"
REPO_CONSUMERS="CLAUDE.md CLAUDE-md helpers"

ORPHAN_MSGS=()
UNRESOLVED_MSGS=()

# Suggested consumer for an orphan template, mirroring orphan-skill-scan.sh.
suggest_consumer() {
    case "$1" in
        adr-template.md)     SUGGESTED="software-architect (or scripts/new-adr.sh, which already anchors its own path)" ;;
        plan-template.md)    SUGGESTED="skills/shared/plan-mode/SKILL.md or any agent that presents a plan" ;;
        runbook-template.md) SUGGESTED="skills/shared/runbook/SKILL.md or devops-specialist" ;;
        *)                   SUGGESTED="(inspect template content to determine the right agent or skill)" ;;
    esac
}

NAMES=()
PATTERNS=()
for template_file in "$TEMPLATES_DIR"/*.md; do
    [ -f "$template_file" ] || continue
    NAMES+=("${template_file##*/}")
    PATTERNS+=(-e "${template_file##*/}")
done

# One grep per consumer covers every template name; hits are attributed to a
# template below, so the process count does not grow with the template count.
# The consumers stay separate greps: grep omits the file name when its target is
# a single file (CLAUDE.md), and the parsing below depends on the exact output.
HIT_CONTEXT=()
HIT_REL=()
HIT_LINE=()
HIT_TEXT=()
HIT_CONTENT=()
hits=0

collect_hits() {
    local context="$1" consumer target out hit hit_path rest
    shift
    for consumer in "$@"; do
        target="$REPO_ROOT/$consumer"
        [ -e "$target" ] || continue
        out="$(grep -rn "${PATTERNS[@]}" "$target" 2>/dev/null || true)"
        local IFS=$'\n'
        set -f
        for hit in $out; do
            # hit = <path>:<line-no>:<content>
            hit_path="${hit%%:*}"
            rest="${hit#*:}"
            HIT_CONTEXT[$hits]="$context"
            HIT_REL[$hits]="${hit_path#"$REPO_ROOT"/}"
            HIT_LINE[$hits]="${rest%%:*}"
            HIT_CONTENT[$hits]="${rest#*:}"
            # The whole matched line, without grep's prefixes.
            if [ "$target" = "$hit_path" ] || [[ "$hit_path" == "$target"/* ]]; then
                HIT_TEXT[$hits]="${rest#*:}"
            else
                HIT_TEXT[$hits]="$rest"
            fi
            hits=$((hits + 1))
        done
        set +f
        unset IFS
    done
}

if [ "${#NAMES[@]}" -gt 0 ]; then
    # shellcheck disable=SC2086
    collect_hits shipped $SHIPPED_CONSUMERS
    # shellcheck disable=SC2086
    collect_hits repo $REPO_CONSUMERS
fi

ANCHOR_RE='(\$[A-Za-z_][A-Za-z0-9_]*|\.\.)/[^ `"'"'"']*templates/'

for ((t = 0; t < ${#NAMES[@]}; t++)); do
    template_name="${NAMES[$t]}"
    rel_template="templates/$template_name"
    name_re="${template_name//./\\.}"
    installed_re="\\.dev-team-agents/templates/$name_re"
    anchored_re="$ANCHOR_RE$name_re"
    bare_re="templates/$name_re"

    resolvable_refs=0
    unresolved_refs=0

    for ((i = 0; i < hits; i++)); do
        # The unescaped name is a regex on purpose ('.' matches any character).
        [[ "${HIT_TEXT[$i]}" =~ $template_name ]] || continue
        content="${HIT_CONTENT[$i]}"

        if [[ "$content" =~ $installed_re ]]; then
            resolvable_refs=$((resolvable_refs + 1))
        elif [[ "$content" =~ $anchored_re ]]; then
            # Self-anchored path (e.g. "$SCRIPT_DIR/../templates/x.md") — resolves
            # relative to the referencing script, wherever it is installed.
            resolvable_refs=$((resolvable_refs + 1))
        elif [[ "$content" =~ $bare_re ]]; then
            if [ "${HIT_CONTEXT[$i]}" = "repo" ]; then
                resolvable_refs=$((resolvable_refs + 1))
            else
                unresolved_refs=$((unresolved_refs + 1))
                UNRESOLVED_MSGS+=("  · ${HIT_REL[$i]}:${HIT_LINE[$i]} — bare \`templates/$template_name\`\n    → unreachable from a project root; use \`.dev-team-agents/templates/$template_name\`")
            fi
        fi
        # A bare basename with no path (prose, or a label in this scanner
        # itself) is not a path reference: it is neither evidence of health
        # nor a broken link, so it is ignored entirely.
    done

    if [ "$resolvable_refs" -eq 0 ] && [ "$unresolved_refs" -eq 0 ]; then
        suggest_consumer "$template_name"
        ORPHAN_MSGS+=("  · $rel_template\n    → Suggested consumer: $SUGGESTED\n    → Add a reference using the installed path form: \`.dev-team-agents/templates/$template_name\`")
    elif [ "$resolvable_refs" -eq 0 ]; then
        # Referenced, but no reference that an agent can actually follow.
        suggest_consumer "$template_name"
        ORPHAN_MSGS+=("  · $rel_template — referenced, but no reference resolves at runtime\n    → Suggested consumer: $SUGGESTED\n    → Fix the reference(s) listed below to \`.dev-team-agents/templates/$template_name\`")
    fi
done

if [ "${#ORPHAN_MSGS[@]}" -eq 0 ] && [ "${#UNRESOLVED_MSGS[@]}" -eq 0 ]; then
    $QUIET || echo "orphan-template-scan: clean ✓"
    exit 0
fi

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo " ORPHAN TEMPLATE SCAN"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

if [ "${#ORPHAN_MSGS[@]}" -gt 0 ]; then
    echo ""
    echo " ACTION REQUIRED — Templates with no usable consumer reference:"
    for msg in "${ORPHAN_MSGS[@]}"; do
        printf "%b\n" "$msg"
    done
fi

if [ "${#UNRESOLVED_MSGS[@]}" -gt 0 ]; then
    echo ""
    echo " ACTION REQUIRED — Template references that do not resolve at runtime:"
    for msg in "${UNRESOLVED_MSGS[@]}"; do
        printf "%b\n" "$msg"
    done
    echo ""
    echo " Why: templates install to .dev-team-agents/templates/ and are never"
    echo " symlinked into .claude/, so a bare \`templates/…\` path resolves only"
    echo " inside this repository — not from the root of an installed project."
fi

echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
exit 0
