---
description: Validate and repair the dev-team-agents installation
argument-hint: [providers] [--fix] [--json]
model: haiku
---

You are running the **`/devteam:health-check`** command. Load `.dev-team-agents/skills/shared/setup-health-check/SKILL.md` — it contains the 15 check categories, fix patterns, and output format. Load `.dev-team-agents/skills/shared/output-format/SKILL.md` for the platform-agnostic output standard (pure markdown, no box-drawing Unicode, no decorative symbols). Apply it to ALL output produced by this command.

---

## Step 0 — Detect providers

Detect **every** provider installed in the project — its primary config file, not merely its directory (a `.claude/` holding only `docs/` or `settings.local.json` is not a Claude install). A project can carry more than one, and each one installed is checked:

```bash
PROVIDERS=""
[ -f .claude/settings.json ] && PROVIDERS="$PROVIDERS claude"
for f in .opencode/opencode.json .opencode/opencode.jsonc opencode.json opencode.jsonc; do
  [ -f "$f" ] && { PROVIDERS="$PROVIDERS opencode"; break; }
done
[ -f .codex/hooks.json ] && PROVIDERS="$PROVIDERS codex"
echo "PROVIDERS:${PROVIDERS:- unknown}"
```

Store the list as `<providers>`. The provider running this command is not "the active one" — a provider in the list is in scope even when another is driving the check. If the list is `unknown`, output exactly:

```
Health check scope limited: no known provider config found
(.claude/settings.json, .opencode/opencode.json, .codex/hooks.json).
Running provider-agnostic checks only.
```

---

## Step 1 — Run health check categories

Start with `checks-list.md` § **Before Category 1** — it resolves where this project keeps its state, preferences and memory, and in a v3-bound project (`.dev-team-agents/project.json` exists) it routes categories 1–3 and 7–11 to the `devteam` CLI instead of the v2 paths.

Run the 15 health check categories from `setup-health-check/references/checks-list.md` **in order**, following the same flow:

1. Symlinks
2. Scripts & Executability
3. User Data & Legacy Paths
4. settings.json / provider config
5. CodeGraph (skip if not enabled)
6. CLAUDE.md / AGENTS.md
7. .gitignore
8. User Preferences
9. Notifier
10. Credentials
11. Memory Artifacts
12. Python Prerequisite
13. Helper Tools — missing tools are installed by `devteam tools install` without asking (ADR-0060)
14. Docs Layout — `development` is reported once with the opt-in migration, never as an error; `site` is reported as OK with no migration; `gated` is validated
15. Docker — report only (engine reachability and orphan count); never stops or cleans

For **Category 4**, run the check once for **each** provider in `<providers>`:

- **claude**: check `.claude/settings.json` as documented in `checks-list.md` — hook dispatchers, `includeCoAuthoredBy`, no stale direct hook paths
- **opencode**: check `.opencode/opencode.json` — the `devteam:*` command entries are present under the `command` key, the plugin is at `.opencode/plugins/dev-team-agents.ts`. **Also verify agent model/variant mapping**: each `.opencode/agents/*.md` file must have `model:` and `variant:` in its frontmatter matching the tier-based resolution from `.dev-team-agents/scripts/lib/tiers.json`. If any agent is missing these fields, re-render by running `bash .dev-team-agents/scripts/install-opencode.sh` as auto-fix.
- **codex**: check `.codex/hooks.json` — the 4 managed hook entries (SessionStart, PreToolUse, Stop, PreCompact) are present and point to valid script paths; check `.codex/skills/` for generated `devteam-*` skill dirs with `SKILL.md` and `name: "devteam-*"` frontmatter; flag any leftover `devteam-*.md` prompt aliases under `.codex/prompts/`; verify `AGENTS.md` contains the managed Codex session-banner echo rule marker; verify agent model/effort mapping in `.codex/agents/*.toml` against `.dev-team-agents/scripts/lib/tiers.json` (including `agent_effort` overrides); and verify the rendered Codex command skills carry the new command-specific structured-choice policy markers, using direct conversational fallback for operational commands and `/plan` retry only for plan-first commands.

---

## Step 2 — Apply auto-fixes

For each category result:
- `✅ OK` — no action
- `⚠️ WARN` — apply fix silently (additive changes only), except a finding the Resolution Rule marks *asked*
- `🔧 FIX` — show diff for `settings.json` changes and ask confirmation; apply all others silently

Follow the fix patterns from `setup-health-check/references/fix-patterns.md`, and close every finding under the skill's § Resolution Rule — fixed, asked, or handed over, never left as a remark.

---

## Step 3 — Report summary

Present the results using the output-format standard (no box-drawing, no decorative symbols):

```
## Health Check — dev-team-agents

### Providers
[every provider in <providers>]

### Results
| Category | Status |
|---|---|
| Symlinks | ✅ OK |
| Scripts | ⚠️ WARN (1 script not executable — fixed) |
| ... | ... |
| Notifier | ✅ OK |

### Actions taken
- [chmod +x .dev-team-agents/scripts/hooks/stop.sh]
- [settings.json — consolidated stale hooks into dispatcher]
- ...

### Recommendations
- [if any items require user action]
```

If all categories pass with no warnings or fixes:

```
Health Check: all categories passed. dev-team-agents is healthy.
```

---

## Step 4 — Record the run

Regardless of outcome, write today's date so `session-start.sh` stops warning that this project's health check is overdue:

```bash
bash -c '
ROOT=""
GIT_COMMON_DIR="$(git rev-parse --git-common-dir 2>/dev/null)"
[ -n "$GIT_COMMON_DIR" ] && ROOT="$(cd "$GIT_COMMON_DIR/.." 2>/dev/null && pwd)"
[ -n "$ROOT" ] || ROOT="$PWD"
# devteam_state_dir honours an inherited STATE_FILE/USER_DATA_DIR as an override; drop them so
# the pointer, which session-start.sh reads, decides.
unset STATE_FILE USER_DATA_DIR
for LIB in "$ROOT/.dev-team-agents/scripts/hooks/lib/data-dirs.sh" "$ROOT/scripts/hooks/lib/data-dirs.sh"; do
  [ -f "$LIB" ] && . "$LIB" && break
done
if command -v devteam_state_dir >/dev/null 2>&1; then
  STATE_DIR="$(devteam_state_dir "$ROOT")"
else
  STATE_DIR="$ROOT/.dev-team-agents/user-data"
  . "$ROOT/.dev-team-agents/scripts/lib/state.sh"
fi
mkdir -p "$STATE_DIR"
state_set last_health_check "$(date +%Y-%m-%d)" "$STATE_DIR/state.json"
'
```

In a bound project `STATE_DIR` is the machine-local directory the `state-dir` pointer names — the one `session-start.sh` reads — not `.dev-team-agents/user-data/`.
```
