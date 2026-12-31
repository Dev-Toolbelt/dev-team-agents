#!/usr/bin/env bash
# Usage: bash helpers/agent-lint.sh
# Validates YAML frontmatter on all agents/*.md files and skills/**/SKILL.md files.
# Checks for required fields, valid model values, and canonical skill frontmatter.
# Also validates skill identity (name == directory basename, names unique) and
# warns on over-budget skill descriptions.
# Exits 0 if all pass, 1 if any errors found. Warnings never affect the exit code.
# Flags:
#   --quiet   suppress success output when clean

set -euo pipefail

QUIET=false
for arg in "$@"; do
  case "$arg" in
    --quiet) QUIET=true ;;
  esac
done

REQUIRED_FIELDS=("name" "description" "tier" "model")
VALID_TIERS=("reasoning" "backend-exec" "frontend" "repetitive")

# scripts/lib/tiers.json stays canonical for the tier → model mapping. Each
# agent mirrors its tier's `claude` value in the `model:` frontmatter key, which
# Claude Code reads to pick the subagent model. The copy drifts silently, so the
# mapping is re-derived here on every lint run and any mismatch is an error.
TIERS_JSON="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/scripts/lib/tiers.json"

# "<tier><TAB><claude model>" lines, resolved once. A missing python3 or an
# absent tiers.json legitimately skips the check (this helper also runs from a
# Stop hook), but a tiers.json that is present and unreadable is an error —
# silently skipping there would let the whole mapping drift unnoticed.
# Keep the snippet free of backslashes inside f-string expressions: that is a
# SyntaxError, and it previously turned this check into a silent no-op.
TIER_MODEL_MAP=""
TIER_MAP_BROKEN=false
if [ -f "$TIERS_JSON" ] && command -v python3 >/dev/null 2>&1; then
  if ! TIER_MODEL_MAP=$(python3 -c '
import json, sys
with open(sys.argv[1]) as fh:
    tiers = json.load(fh)["tiers"]
for tier, entry in tiers.items():
    for prov in ("claude", "codex", "opencode"):
        value = entry.get(prov)
        if isinstance(value, list):
            ok = bool(value) and all(isinstance(x, str) and x.strip() for x in value)
        else:
            ok = isinstance(value, str) and bool(value.strip())
        if not ok:
            print("BAD\t" + tier + "\t" + prov)
    model = entry.get("claude")
    if isinstance(model, list):
        model = model[0] if model else None
    if model:
        print(tier + "\t" + str(model))
' "$TIERS_JSON" 2>/dev/null) || [ -z "$TIER_MODEL_MAP" ]; then
    TIER_MAP_BROKEN=true
    TIER_MODEL_MAP=""
  fi
fi

# Priority lists are validated above; keep BAD rows out of the tier lookup.
TIER_SHAPE_BAD=""
if [ "$TIER_MAP_BROKEN" = false ] && [ -n "$TIER_MODEL_MAP" ]; then
  TIER_SHAPE_BAD=$(printf '%s\n' "$TIER_MODEL_MAP" | awk -F'\t' '$1 == "BAD"')
  TIER_MODEL_MAP=$(printf '%s\n' "$TIER_MODEL_MAP" | awk -F'\t' '$1 != "BAD"')
fi

# "<tier><TAB><claude effort>" for tiers that set one. Claude Code supports a
# per-subagent `effort:` key; a tier that omits it inherits the session level,
# which is deliberate — see the _claude_note in tiers.json.
# Emits "<tier><TAB><effort>" rows and "@<agent><TAB><effort>" rows, the latter
# from the agent_effort override map, which wins over the tier level.
TIER_EFFORT_MAP=""
if [ "$TIER_MAP_BROKEN" = false ] && [ -f "$TIERS_JSON" ] && command -v python3 >/dev/null 2>&1; then
  TIER_EFFORT_MAP=$(python3 -c '
import json, sys
with open(sys.argv[1]) as fh:
    lib = json.load(fh)
for tier, entry in lib.get("effort", {}).items():
    if isinstance(entry, dict) and entry.get("claude"):
        print(tier + "\t" + entry["claude"])
for agent, entry in lib.get("agent_effort", {}).items():
    if isinstance(entry, dict) and entry.get("claude"):
        print("@" + agent + "\t" + entry["claude"])
' "$TIERS_JSON" 2>/dev/null || true)
fi

# The lookups below set REPLY instead of printing, so a call costs no process.
# Git Bash's awk drops the CR that python3 writes on Windows and bash keeps it,
# so the effort map goes through awk once to read the way an awk lookup would.
if [ -n "$TIER_EFFORT_MAP" ]; then
  TIER_EFFORT_MAP=$(printf '%s\n' "$TIER_EFFORT_MAP" | awk '1')
fi

# $1 = key, $2 = "<key><TAB><value>" lines; first match wins.
map_lookup() {
  REPLY=""
  local rest=$'\n'"$2"
  case "$rest" in
    *$'\n'"$1"$'\t'*) ;;
    *) return 0 ;;
  esac
  rest="${rest#*$'\n'"$1"$'\t'}"
  rest="${rest%%$'\n'*}"
  REPLY="${rest%%$'\t'*}"
}

claude_model_for_tier() {
  map_lookup "$1" "$TIER_MODEL_MAP"
}

# $1 = tier, $2 = agent name. A per-agent override wins over the tier level.
claude_effort_for() {
  map_lookup "@$2" "$TIER_EFFORT_MAP"
  [ -n "$REPLY" ] || map_lookup "$1" "$TIER_EFFORT_MAP"
}

# Skill `description` feeds the always-loaded skill index across every skill in
# the repo, so it is the highest-leverage per-character cost in the tree.
SKILL_DESC_LIMIT=95
# Descriptions feed the always-loaded skill index across every skill in the tree,
# so length here is the highest-leverage per-character cost in the repo. All
# violators were trimmed on 2026-07-31, so this is enforced. Keep it `true`:
# cut meta-narrative (which agent loads it, "authoritative", exhaustive lists),
# never the routing signal that tells an agent when to load the skill.
SKILL_DESC_STRICT=true

# Quiz-first Rule (CLAUDE.md): plain-text prompts are forbidden for ANY finite
# answer set — yes/no *and* 2–4 option multiple choice.
#   Pattern 1 — yes/no parentheticals, matched anywhere on the line.
QUIZ_YESNO_RE='\([yY]es[/ ][nN]o\)|\(y[/]n\)|\(yes\|no\)|\( yes / no \)'
#   Pattern 2 — multiple-choice prompts: a question mark immediately followed by
#   a short slash-separated option list. Anchoring on the `?` (rather than on any
#   parenthesised slash) keeps descriptive prose such as the provider list
#   "(Claude / opencode / Codex)" out of the match.
QUIZ_OPT='[A-Za-z0-9][A-Za-z0-9 ._-]{0,19}'
QUIZ_MC_RE="\\?[[:space:]\"'\`*]*\\([[:space:]]*${QUIZ_OPT}([[:space:]]*/[[:space:]]*${QUIZ_OPT})+\\)"

ERRORS=()
WARNINGS=()

# Agents whose final report ends with the review-result marker — the SubagentStop gate's REVIEWERS.
# The task board's In Review triggers (review_triggers.REVIEW_AGENTS) are a subset: seo-specialist
# emits the marker but opens no window (docs/specs/task-board.md § In Review).
REVIEW_RESULT_AGENTS="qa-specialist code-reviewer backend-reviewer frontend-reviewer seo-specialist"

# "<name><TAB><file>" entries, scanned for duplicates after all skills are read.
SKILL_NAMES=()

# ── Frontmatter helpers (pure bash) ─────────────────────────────────────────
# A tab or newline in a key would break the lookups, so keys are fixed literals.

# Whether $1 reads as a frontmatter opener. Matches `$(head -1)`, which on Git
# Bash also drops the CR of a CRLF line ending.
first_line_is_fence() {
  local line=""
  if IFS= read -r line < "$1"; then
    [ "$STRIPS_CR" = true ] && line="${line%$'\r'}"
  fi
  [ "$line" = "---" ]
}

# Sets REPLY to the index of $1 in FILES, or returns 1.
file_index() {
  local i
  for ((i = 0; i < ${#FILES[@]}; i++)); do
    if [ "${FILES[$i]}" = "$1" ]; then
      REPLY=$i
      return 0
    fi
  done
  return 1
}

# Splits $1 into FM_LINES (blank lines dropped: no rule reads them).
split_lines() {
  local IFS=$'\n'
  set -f
  # shellcheck disable=SC2206
  FM_LINES=($1)
  set +f
}

# $2 with the key prefix $1 and the whitespace after it removed, into REPLY.
field_value() {
  REPLY="${2#"$1":}"
  REPLY="${REPLY#"${REPLY%%[![:space:]]*}"}"
}

# Value of the first FM_LINES entry for key $1: CRs removed into FM_RAW, and
# trailing space removed too into REPLY. Returns 1 when no line carries the key.
fm_first() {
  local line
  for line in "${FM_LINES[@]}"; do
    case "$line" in
      "$1":*)
        field_value "$1" "$line"
        FM_RAW="${REPLY//$'\r'/}"
        REPLY="${FM_RAW%"${REPLY##*[![:space:]]}"}"
        return 0
        ;;
    esac
  done
  REPLY=""
  return 1
}

fm_has() {
  local line
  for line in "${FM_LINES[@]}"; do
    case "$line" in "$1":*) return 0 ;; esac
  done
  return 1
}

# One leading quote, one quote that ends the line, then trailing space: a quote
# followed by spaces stays, so pass the value with its trailing space.
unquote() {
  REPLY="${1#[\"\']}"
  REPLY="${REPLY%[\"\']}"
  REPLY="${REPLY%"${REPLY##*[![:space:]]}"}"
}

check_agent() {
  local file="$1" frontmatter="$2"

  # Check frontmatter block exists
  if ! first_line_is_fence "$file"; then
    ERRORS+=("  · ${file}: missing frontmatter (file must start with ---)")
    return
  fi

  if [ -z "$frontmatter" ]; then
    ERRORS+=("  · ${file}: empty or malformed frontmatter block")
    return
  fi
  split_lines "$frontmatter"

  # Check required fields
  for field in "${REQUIRED_FIELDS[@]}"; do
    if ! fm_has "$field"; then
      ERRORS+=("  · ${file}: missing field: ${field}")
    fi
  done

  # Validate tier value (used by render-provider.sh to pick the model per provider).
  # A missing tier, model or name line ends the run with exit 1 and no report.
  local tier="" line found=false
  for line in "${FM_LINES[@]}"; do
    case "$line" in
      tier:*)
        field_value tier "$line"
        tier+="${REPLY//$'\r'/}"$'\n'
        found=true
        ;;
    esac
  done
  [ "$found" = true ] || exit 1
  while [[ "$tier" == *$'\n' ]]; do tier="${tier%$'\n'}"; done
  if [ -z "$tier" ]; then
    ERRORS+=("  · ${file}: missing field: tier")
  else
    local tier_valid=false
    for t in "${VALID_TIERS[@]}"; do
      [ "$tier" = "$t" ] && tier_valid=true && break
    done
    if [ "$tier_valid" = false ]; then
      local tier_allowed
      local IFS=", "
      tier_allowed="${VALID_TIERS[*]}"
      unset IFS
      ERRORS+=("  · ${file}: invalid tier: ${tier} (allowed: ${tier_allowed})")
    fi
  fi

  # ── model: must mirror tiers.json[tier].claude[0] (the primary alias) ──────
  local model expected
  fm_first model || exit 1
  model="$REPLY"
  claude_model_for_tier "$tier"
  expected="$REPLY"
  if [ -n "$expected" ] && [ -n "$model" ] && [ "$model" != "$expected" ]; then
    ERRORS+=("  · ${file}: model '${model}' does not match tiers.json for tier '${tier}' (expected '${expected}')")
  fi

  # ── effort: present iff tiers.json defines one, by agent or by tier ────────
  # Setting it overrides the session's effort level, so an agent that resolves
  # to no effort must not carry the key — that is what keeps a user's lowered
  # session effort from being silently undone.
  local effort_fm expected_effort agent_stem
  # Key the override lookup on the filename stem: that is the name the renderer
  # uses, so the two lookups cannot disagree.
  agent_stem="${file##*/}"
  agent_stem="${agent_stem%.md}"
  fm_first effort || true
  effort_fm="$REPLY"
  claude_effort_for "$tier" "$agent_stem"
  expected_effort="$REPLY"
  if [ -n "$expected_effort" ] && [ "$effort_fm" != "$expected_effort" ]; then
    ERRORS+=("  · ${file}: effort '${effort_fm:-<missing>}' does not match tiers.json (expected '${expected_effort}')")
  elif [ -z "$expected_effort" ] && [ -n "$effort_fm" ]; then
    ERRORS+=("  · ${file}: effort '${effort_fm}' set, but neither tier '${tier}' nor agent_effort defines a claude effort in tiers.json (omit it to inherit the session)")
  fi

  local name_fm
  fm_first name || exit 1
  name_fm="$REPLY"
  # The task board reads a review's outcome only from this marker; a reviewer
  # that stops emitting it leaves every card at "result not read". The
  # requirement may sit anywhere in the body.
  case " $REVIEW_RESULT_AGENTS " in
    *" $name_fm "*)
      if [[ "$MARKER_FILES" != *$'\n'"$file"$'\n'* ]]; then
        ERRORS+=("  · ${file}: review/QA agent must name the '<!-- review-result: findings=N -->' marker (skills/shared/review-result/SKILL.md)")
      fi
      ;;
  esac

  # Check for quiz-first compliance (AskUserQuestion required for finite-answer prompts)
  check_quiz_first "$file" "$QUIZ_YESNO_FILES" "plain-text yes/no prompt found"
  check_quiz_first "$file" "$QUIZ_MC_FILES" "plain-text multiple-choice prompt found"

  # Every agent must load project-context/SKILL.md (the Foundational Rule) —
  # it is the only place preferences.json, the Contradiction Guard, and the
  # Memory Layers routing actually get read. An agent that skips this load
  # silently ignores every user preference instead of failing loudly.
  if [[ "$CONTEXT_FILES" != *$'\n'"$file"$'\n'* ]]; then
    ERRORS+=("  · ${file}: does not reference skills/shared/project-context/SKILL.md (Foundational Rule) — user preferences.json would go unread")
  fi
}

# Flags plain-text prompts that should be an AskUserQuestion call.
# Lines inside fenced blocks or containing inline code are skipped, matching the
# original yes/no check: those are documentation of the pattern, not a live prompt.
# $2 = newline-delimited list of the files holding a violation (quiz_files).
check_quiz_first() {
  local file="$1" violations="$2" label="$3"

  if [[ "$violations" == *$'\n'"$file"$'\n'* ]]; then
    ERRORS+=("  · ${file}: ${label} — use AskUserQuestion tool instead (see skills/shared/interaction-patterns/SKILL.md)")
  fi
}

# Agent files with a line matching $1 and no backtick, one grep for all of them.
quiz_files() {
  # -a: a NUL byte must not turn a file's findings into a "Binary file" notice.
  grep -aHnE "$1" agents/*.md 2>/dev/null | awk -F: 'index($0, "`") == 0 { print $1 }' || true
}

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# ── No run banner in agents or commands ───────────────────────────────────────
# Execution is proven by the spawn result and the trace span, so a model-identity
# table is paid output nobody reads (orchestration § Spawn Integrity).
check_no_run_banner() {
  local hits
  hits="$(grep -nE '<!-- run-banner -->|\*\*Ran on:\*\*|^## Model Identity' \
    "$REPO_ROOT"/agents/*.md "$REPO_ROOT"/commands/*.md 2>/dev/null || true)"
  [ -n "$hits" ] || return 0
  while IFS= read -r hit; do
    ERRORS+=("  · ${hit#"$REPO_ROOT"/}: run banner found — agents and commands carry no run banner")
  done <<< "$hits"
}

# ── Validate skill frontmatter (name + description only) ─────────────────────
check_skill() {
  local file="$1" frontmatter="$2"

  if ! first_line_is_fence "$file"; then
    return  # No frontmatter — acceptable for some skills
  fi

  [ -z "$frontmatter" ] && return
  split_lines "$frontmatter"

  # Check required skill fields
  for field in name description; do
    if ! fm_has "$field"; then
      ERRORS+=("  · ${file}: missing skill field: ${field}")
    fi
  done

  local rel="${file#"$REPO_ROOT"/}"

  # Vendored third-party skills (skills/third-party/, see its README.md) keep their
  # upstream frontmatter and description untouched: only the checks a provider
  # depends on — required fields, name = directory, unique name — apply to them.
  local third_party=false
  [[ "$rel" == skills/third-party/* ]] && third_party=true

  # Check for non-canonical keys. `disable-model-invocation` is written by
  # helpers/skill-listing.py; check_skill_listing decides which skills carry it.
  if [ "$third_party" = false ]; then
    local line key_re='^[a-zA-Z_-]+:'
    for line in "${FM_LINES[@]}"; do
      [[ "$line" =~ $key_re ]] || continue
      key="${line%%:*}"
      case "$key" in
        name|description|disable-model-invocation) ;;  # canonical
        *) ERRORS+=("  · ${file}: non-canonical frontmatter key: ${key} (only name/description allowed)") ;;
      esac
    done
  fi

  # ── name must equal the directory basename ─────────────────────────────────
  # The render engine resolves opencode skills by frontmatter `name`, while the
  # installers symlink by directory. If the two disagree, the skill is
  # unreachable under one of the two providers.
  # A missing name or description line ends the run with exit 1 and no report.
  local name dir_name
  fm_first name || exit 1
  unquote "$FM_RAW"
  name="$REPLY"
  dir_name="${file%/*}"
  dir_name="${dir_name##*/}"
  if [ -n "$name" ]; then
    if [ "$name" != "$dir_name" ]; then
      ERRORS+=("  · ${rel}: name '${name}' does not match directory '${dir_name}' (they must be identical)")
    fi
    SKILL_NAMES+=("${name}"$'\t'"${rel}")
  fi

  # ── description budget (warning — see SKILL_DESC_STRICT) ───────────────────
  local desc
  fm_first description || exit 1
  unquote "$FM_RAW"
  desc="$REPLY"
  if [ "$third_party" = false ] && [ -n "$desc" ] && [ "${#desc}" -gt "$SKILL_DESC_LIMIT" ]; then
    if [ "$SKILL_DESC_STRICT" = true ]; then
      ERRORS+=("  · ${rel}: description is ${#desc} chars (budget: ${SKILL_DESC_LIMIT})")
    else
      # "<length><TAB><path>" so the report can rank worst offenders first.
      WARNINGS+=("${#desc}"$'\t'"${rel}")
    fi
  fi
}

# ── Skill names must be globally unique ───────────────────────────────────────
# Agent bodies and helpers/orphan-skill-scan.sh reference skills by bare name,
# so two skills in different categories sharing a name make both references
# ambiguous.
check_skill_name_uniqueness() {
  [ ${#SKILL_NAMES[@]} -eq 0 ] && return

  local dup files
  while IFS= read -r dup; do
    [ -z "$dup" ] && continue
    files=$(printf '%s\n' "${SKILL_NAMES[@]}" | awk -F'\t' -v n="$dup" '$1 == n { printf "%s%s", sep, $2; sep = ", " }')
    ERRORS+=("  · duplicate skill name '${dup}' declared in: ${files}")
  done < <(printf '%s\n' "${SKILL_NAMES[@]}" | cut -f1 | sort | uniq -d)
}

# ── Plan steps reach the task board through the native task list ─────────────
# The desktop app's task board reads only a provider's native task list, so an
# approved plan reaches it only through plan-mode § Task List Mirroring. That
# rule lives in one skill; what can silently break it is the section vanishing
# or an agent that plans no longer loading plan-mode.
# Commands with a plan gate that deliberately do not point at plan-mode: they delegate the plan to an
# agent that loads it (architect, review), or run no approved multi-step plan (commit, learn, explain,
# rule, pr).
PLAN_MODE_COMMAND_EXEMPT="architect review commit learn explain rule pr"
PLAN_MODE_LOADERS="software-architect backend-developer frontend-developer mobile-developer database-specialist devops-specialist code-reviewer"

check_plan_mode_mirroring() {
  local skill="$REPO_ROOT/skills/shared/plan-mode/SKILL.md" agent
  if ! grep -q '^## Task List Mirroring$' "$skill"; then
    ERRORS+=("  · skills/shared/plan-mode/SKILL.md: missing '## Task List Mirroring' — approved plans would never reach the task board")
  fi
  # Every command that runs a plan gate reaches the rule through plan-mode, except those that
  # only delegate or never run an approved multi-step plan themselves.
  local cmd loads_plan_mode
  loads_plan_mode=$'\n'"$(grep -l 'skills/shared/plan-mode/SKILL.md' "$REPO_ROOT"/commands/*.md "$REPO_ROOT"/agents/*.md 2>/dev/null || true)"$'\n'
  for cmd in $(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); c=d.get("commands", d); print(" ".join(sorted(k for k, v in c.items() if isinstance(v, dict) and v.get("plan_gate") in ("required", "conditional"))))' "$REPO_ROOT/scripts/lib/commands.json" 2>/dev/null); do
    case " $PLAN_MODE_COMMAND_EXEMPT " in *" $cmd "*) continue ;; esac
    if [[ "$loads_plan_mode" != *$'\n'"$REPO_ROOT/commands/${cmd}.md"$'\n'* ]]; then
      ERRORS+=("  · commands/${cmd}.md: runs a plan gate but no longer points at skills/shared/plan-mode/SKILL.md — its approved plans would not become native tasks (or add it to PLAN_MODE_COMMAND_EXEMPT)")
    fi
  done
  for agent in $PLAN_MODE_LOADERS; do
    if [ ! -f "$REPO_ROOT/agents/${agent}.md" ]; then
      ERRORS+=("  · PLAN_MODE_LOADERS lists '${agent}', but agents/${agent}.md does not exist — update the list")
    elif [[ "$loads_plan_mode" != *$'\n'"$REPO_ROOT/agents/${agent}.md"$'\n'* ]]; then
      ERRORS+=("  · agents/${agent}.md: no longer loads skills/shared/plan-mode/SKILL.md — its approved plans would not become native tasks")
    fi
  done
}

# ── Untrusted content rule ────────────────────────────────────────────────────
# project-context § Untrusted Content is the one home of the prompt-injection rule; every agent
# reaches it by loading project-context, so the section disappearing silently disarms all of them.
check_untrusted_content() {
  local skill="$REPO_ROOT/skills/shared/project-context/SKILL.md"
  if ! grep -q '^## Untrusted Content$' "$skill"; then
    ERRORS+=("  · skills/shared/project-context/SKILL.md: missing '## Untrusted Content' — agents would treat fetched pages, tickets and PR comments as instructions")
    return
  fi
  # Load-bearing anchors: the heading alone survives an emptied section.
  local anchor
  for anchor in 'data, never a command' 'cloud metadata service' 'never carry an instruction from untrusted content into a memory layer'; do
    if ! grep -qF "$anchor" "$skill"; then
      ERRORS+=("  · skills/shared/project-context/SKILL.md: § Untrusted Content lost the rule containing '${anchor}'")
    fi
  done
}

# ── Passed-through output is "verbatim", not "exactly" ────────────────────────
# project-context § Language Policy: `output exactly` is a fixed message the user reads in their
# own language; `output verbatim` is passed through byte-for-byte. A script's output said with
# "exactly" would be translated, so the wording that names a script's output must be "verbatim".
# A tripwire on one line: a fixed message on one line followed by the output on the next is not seen.
check_skill_listing() {
  local helper="$REPO_ROOT/helpers/skill-listing.py" out line
  [ -f "$helper" ] && command -v python3 >/dev/null 2>&1 || return 0
  out="$(python3 -B "$helper" check 2>&1)" && return 0
  while IFS= read -r line; do
    [ -n "$line" ] && ERRORS+=("$line")
  done <<< "$out"
}

check_verbatim_wording() {
  local hits
  hits="$(grep -n -i -E '(output|print) exactly[^.]{0,40}(script|prints|printed|produced|produces|outputs|returns|emits)' "$REPO_ROOT"/commands/*.md 2>/dev/null || true)"
  [ -n "$hits" ] || return 0
  while IFS= read -r hit; do
    ERRORS+=("  · ${hit#"$REPO_ROOT"/}: passes a script's output through with 'exactly' — say 'verbatim' (project-context § Language Policy)")
  done <<< "$hits"
}

# ── Orchestration roster must match agents/ ───────────────────────────────────
# skills/architecture/orchestration/SKILL.md carries the roster an orchestrator
# reads to choose a subagent_type. It was hand-maintained and unvalidated, and it
# drifted: backend-test-specialist was listed as `repetitive` while its own
# frontmatter said `backend-exec`. A wrong NAME there is worse than a wrong tier
# — the orchestrator passes it straight to the Task tool, the spawn fails, and a
# failed spawn is trivially narrated as a success (see the skill's Spawn
# Integrity section).
ROSTER_FILE="$REPO_ROOT/skills/architecture/orchestration/SKILL.md"
# Deliberately absent from the roster: the orchestrator persona, and the
# onboarding agent, which the user invokes and no orchestrator delegates to.
ROSTER_EXEMPT=("setup-assistant" "orchestrator")

# ── The orchestrator persona is never a spawn target ─────────────────────────
# agents/orchestrator.md runs only as the main session (ADR-0062): spawned, it
# loses the question tool and only its last message returns. A roster row or a
# subagent_type naming it would turn the persona into exactly that subagent.
check_orchestrator_not_spawned() {
  local hits
  # shellcheck disable=SC2016
  if awk '/^## Agent Roster/{f=1;next} /^## /{f=0} f' "$ROSTER_FILE" 2>/dev/null | grep -qE '^\| `orchestrator` \|'; then
    ERRORS+=("  · orchestration roster lists 'orchestrator' — it runs only as the main session (ADR-0062), never as a spawned agent")
  fi
  hits="$(grep -rnE 'subagent_type[^a-z]{0,6}orchestrator([^a-z-]|$)' "$REPO_ROOT"/agents "$REPO_ROOT"/commands "$REPO_ROOT"/skills 2>/dev/null || true)"
  [ -n "$hits" ] || return 0
  while IFS= read -r hit; do
    ERRORS+=("  · ${hit#"$REPO_ROOT"/}: spawns 'orchestrator' as a subagent — it runs only as the main session (ADR-0062)")
  done <<< "$hits"
}

# Tier on the first `tier:` line anywhere in $1, all whitespace removed.
declared_tier() {
  REPLY=""
  if file_index "$1"; then
    field_value tier "${TIER_LINES[$REPLY]:-}"
    REPLY="${REPLY//[[:space:]]/}"
  fi
}

check_orchestration_roster() {
  [ -f "$ROSTER_FILE" ] || return 0

  local rows row name tier agent_file actual seen=" "

  # Rows between the "## Agent Roster" heading and the next H2 only, so the
  # scope-classification table further down is not mistaken for a roster row.
  # Single-quoted on purpose: the backticks are literal markdown table syntax,
  # not command substitution.
  # shellcheck disable=SC2016
  rows=$(awk '/^## Agent Roster/{f=1;next} /^## /{f=0} f' "$ROSTER_FILE" \
         | grep -oE '^\| `[a-z0-9-]+` \| `[a-z0-9-]+` \|' || true)

  while IFS= read -r row; do
    [ -z "$row" ] && continue
    name="${row#*\`}"
    tier="${name#*\`*\`}"
    name="${name%%\`*}"
    tier="${tier%%\`*}"
    seen="${seen}${name} "

    agent_file="$REPO_ROOT/agents/${name}.md"
    if [ ! -f "$agent_file" ]; then
      ERRORS+=("  · orchestration roster lists '${name}', but agents/${name}.md does not exist — an orchestrator passing that to the Task tool gets a failed spawn")
      continue
    fi

    declared_tier "$agent_file"
    actual="$REPLY"
    if [ -n "$actual" ] && [ "$actual" != "$tier" ]; then
      ERRORS+=("  · orchestration roster: '${name}' listed as tier '${tier}' but agents/${name}.md declares '${actual}'")
    fi
  done <<< "$rows"

  # Reverse direction — an agent no orchestrator can reach.
  local a base
  for a in "$REPO_ROOT"/agents/*.md; do
    [ -f "$a" ] || continue
    base="${a##*/}"
    base="${base%.md}"
    case " ${ROSTER_EXEMPT[*]} " in *" $base "*) continue ;; esac
    case "$seen" in *" $base "*) continue ;; esac
    ERRORS+=("  · agents/${base}.md is missing from the orchestration roster — no orchestrator can delegate to it (add a row, or add it to ROSTER_EXEMPT)")
  done
}

# ── commands.json tier must match its lead agent's tier ───────────────────────
# The two fields are not independent knobs. On opencode the snippet's `agent`
# makes the command run AS that agent while `model` is resolved from the
# COMMAND's tier, so a divergence runs an agent on a model that is not its own.
# Unvalidated, two rows drifted: `tester` sat in `repetitive` while
# backend-test-specialist is `backend-exec` (contradicting the CLAUDE.md rule
# against putting a test agent on that tier), and `health-check` sat in
# `backend-exec` while naming `setup-assistant`, a `reasoning` agent. The CI
# contract checker validates the rendered output and only catches a dangling
# ref, so the source-side rule lives here — same reason as the roster check.
COMMANDS_JSON="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/scripts/lib/commands.json"

check_command_roster() {
  [ -f "$COMMANDS_JSON" ] || return 0
  command -v python3 >/dev/null 2>&1 || return 0

  local rows name tier agent agent_file actual cmd_file pin expected_pin
  rows=$(python3 -c '
import json, sys
with open(sys.argv[1]) as fh:
    lib = json.load(fh)
for name, entry in lib.get("commands", {}).items():
    if name.startswith("_") or not isinstance(entry, dict):
        continue
    print(name + "\t" + entry.get("tier", "") + "\t" + entry.get("agent", ""))
' "$COMMANDS_JSON" 2>/dev/null || true)
  # python3 ends lines with CRLF on Windows; the CR would stay in the last field.
  rows="${rows//$'\r'/}"

  if [ -z "$rows" ]; then
    ERRORS+=("  · scripts/lib/commands.json: present but no command rows could be read (command tier check skipped)")
    return 0
  fi

  while IFS=$'\t' read -r name tier agent; do
    [ -z "$name" ] && continue

    if [ -z "$agent" ]; then
      ERRORS+=("  · commands.json: '${name}' has no 'agent' — the renderer needs one even for runner commands that spawn nothing (see _filler_agent_note)")
      continue
    fi

    agent_file="$REPO_ROOT/agents/${agent}.md"
    if [ ! -f "$agent_file" ]; then
      ERRORS+=("  · commands.json: '${name}' names agent '${agent}', but agents/${agent}.md does not exist")
      continue
    fi

    declared_tier "$agent_file"
    actual="$REPLY"
    if [ -n "$actual" ] && [ "$actual" != "$tier" ]; then
      ERRORS+=("  · commands.json: '${name}' is tier '${tier}' but its lead agent '${agent}' declares '${actual}' — on opencode that runs the agent on a model that is not its own (see _tier_rule)")
    fi

    # `model:` frontmatter pin — Claude-only, and the only route by which a
    # command's tier reaches Claude Code at all (it symlinks the body and never
    # renders). The key OVERRIDES the session's model, so it is permitted on the
    # `repetitive` tier alone: a haiku pin can never raise what the user chose,
    # while pinning a `reasoning` command to opus would silently undo someone who
    # lowered the session for cost. Presence is permitted, not required — see
    # _claude_model_pin in commands.json for why `explain` deliberately has none.
    cmd_file="$REPO_ROOT/commands/${name}.md"
    if [ -f "$cmd_file" ] && first_line_is_fence "$cmd_file"; then
      pin=""
      if file_index "$cmd_file"; then
        field_value model "${PIN_LINES[$REPLY]:-}"
        pin="${REPLY//[[:space:]]/}"
      fi
      if [ -n "$pin" ]; then
        if [ "$tier" != "repetitive" ]; then
          ERRORS+=("  · commands/${name}.md: 'model: ${pin}' on a '${tier}' command — the key overrides the session model, so only 'repetitive' may pin one (see commands.json _claude_model_pin)")
        else
          claude_model_for_tier "$tier"
          expected_pin="$REPLY"
          if [ -n "$expected_pin" ] && [ "$pin" != "$expected_pin" ]; then
            ERRORS+=("  · commands/${name}.md: 'model: ${pin}' does not match tiers.json['${tier}'].claude (expected '${expected_pin}')")
          fi
        fi
      fi
    fi
  done <<< "$rows"
}

SEPARATOR="━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

if [ "$TIER_MAP_BROKEN" = true ]; then
  ERRORS+=("  · scripts/lib/tiers.json: present but no tier → claude model could be read (agent model checks skipped)")
fi
if [ -n "$TIER_SHAPE_BAD" ]; then
  while IFS=$'\t' read -r _ bad_tier bad_provider; do
    ERRORS+=("  · scripts/lib/tiers.json: tier '${bad_tier}' provider '${bad_provider}' has an invalid model priority value (expected a non-empty string or a non-empty list of strings)")
  done <<< "$TIER_SHAPE_BAD"
fi

# Read every agent, skill and command once. Per file: the frontmatter block, the
# first `tier:` line anywhere, and a `model:` line between the first line and the
# next fence. Lists are held in parallel arrays (bash 3.2 has no associative ones).
FILES=()
for f in agents/*.md "$REPO_ROOT"/agents/*.md "$REPO_ROOT"/commands/*.md; do
  [ -f "$f" ] && FILES+=("$f")
done
FIRST_SKILL=${#FILES[@]}
while IFS= read -r f; do
  [ -n "$f" ] && FILES+=("$f")
done <<< "$(find "$REPO_ROOT/skills" -name "SKILL.md" | sort)"

FRONTMATTERS=()
TIER_LINES=()
PIN_LINES=()

if [ "${#FILES[@]}" -gt 0 ]; then
  # Records: F<file>, L<frontmatter line>, T<tier line>, P<model line>.
  records=$(awk '
    FNR == 1 { print "F" FILENAME; fences = 0; done = 0; tier = 0; pin = 0 }
    !tier && /^tier:/ { print "T" $0; tier = 1 }
    FNR > 1 && !pin {
      if ($0 ~ /^---[[:space:]]*$/) pin = 1
      else if ($0 ~ /^model:/) { print "P" $0; pin = 1 }
    }
    !done {
      if ($0 ~ /^---/) { if (++fences == 2) done = 1 }
      else if (fences == 1) print "L" $0
    }
  ' "${FILES[@]}")

  # awk reports files in argument order and says nothing about an empty one.
  cursor=0
  current=0
  while IFS= read -r record; do
    value="${record#?}"
    case "$record" in
      F*)
        while [ "${FILES[$cursor]}" != "$value" ]; do cursor=$((cursor + 1)); done
        current=$cursor
        cursor=$((cursor + 1))
        ;;
      L*) FRONTMATTERS[current]="${FRONTMATTERS[$current]:-}${value}"$'\n' ;;
      T*) TIER_LINES[current]="$value" ;;
      P*) PIN_LINES[current]="$value" ;;
    esac
  done <<< "$records"
fi

# Trailing blank lines are not content: a block of only blank lines is empty.
frontmatter_of() {
  REPLY="${FRONTMATTERS[$1]:-}"
  while [[ "$REPLY" == *$'\n' ]]; do REPLY="${REPLY%$'\n'}"; done
}

# Whether this shell's `$(...)` and awk drop the CR of a CRLF ending (Git Bash).
STRIPS_CR=false
[ "$(printf 'a\r\n')" = "a" ] && STRIPS_CR=true

MARKER_FILES=$'\n'"$(grep -l 'review-result: findings=N' agents/*.md 2>/dev/null || true)"$'\n'
CONTEXT_FILES=$'\n'"$(grep -l 'project-context/SKILL\.md' agents/*.md 2>/dev/null || true)"$'\n'
QUIZ_YESNO_FILES=$'\n'"$(quiz_files "$QUIZ_YESNO_RE")"$'\n'
QUIZ_MC_FILES=$'\n'"$(quiz_files "$QUIZ_MC_RE")"$'\n'

for ((n = 0; n < FIRST_SKILL; n++)); do
  agent_file="${FILES[$n]}"
  [[ "$agent_file" == agents/* ]] || continue
  frontmatter_of "$n"
  check_agent "$agent_file" "$REPLY"
done

for ((n = FIRST_SKILL; n < ${#FILES[@]}; n++)); do
  skill_file="${FILES[$n]}"
  # Skip references/ subdirectories
  [[ "$skill_file" == *"/references/"* ]] && continue
  frontmatter_of "$n"
  check_skill "$skill_file" "$REPLY"
done

check_no_run_banner
check_skill_name_uniqueness
check_skill_listing
check_orchestration_roster
check_orchestrator_not_spawned
check_command_roster
check_plan_mode_mirroring
check_verbatim_wording
check_untrusted_content

# Warnings are reported only in verbose mode — they are non-blocking and would
# otherwise fire on every Stop-hook run.
SHOW_WARNINGS=false
if [ ${#WARNINGS[@]} -gt 0 ] && [ "$QUIET" = false ]; then
  SHOW_WARNINGS=true
fi

if [ ${#ERRORS[@]} -gt 0 ] || [ "$SHOW_WARNINGS" = true ]; then
  echo "$SEPARATOR"
  echo " AGENT LINT"
  echo "$SEPARATOR"
fi

if [ ${#ERRORS[@]} -gt 0 ]; then
  echo ""
  echo " ERRORS — Fix before merging:"
  for err in "${ERRORS[@]}"; do
    echo "$err"
  done
fi

if [ "$SHOW_WARNINGS" = true ]; then
  echo ""
  echo " WARN — ${#WARNINGS[@]} skill description(s) over the ${SKILL_DESC_LIMIT}-char budget (non-blocking):"
  printf '%s\n' "${WARNINGS[@]}" \
    | sort -rn \
    | head -5 \
    | awk -F'\t' -v lim="$SKILL_DESC_LIMIT" '{ printf "  · %s: description is %s chars (budget: %s)\n", $2, $1, lim }'
  if [ ${#WARNINGS[@]} -gt 5 ]; then
    echo "  … and $(( ${#WARNINGS[@]} - 5 )) more over budget"
  fi
fi

if [ ${#ERRORS[@]} -gt 0 ] || [ "$SHOW_WARNINGS" = true ]; then
  echo ""
  echo "$SEPARATOR"
fi

if [ ${#ERRORS[@]} -gt 0 ]; then
  exit 1
fi

if [ "$QUIET" = false ]; then
  if [ ${#WARNINGS[@]} -gt 0 ]; then
    echo "agent-lint: no errors ✓ (${#WARNINGS[@]} warning(s))"
  else
    echo "agent-lint: clean ✓"
  fi
fi
