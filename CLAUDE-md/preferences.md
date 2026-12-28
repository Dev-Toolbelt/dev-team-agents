<!-- last-updated: 2026-10-01 -->
## User Preferences

On a v2 install that is not bound yet, all user-level preferences are stored in `.dev-team-agents/user-data/preferences.json` (gitignored). In a bound project the cascade (defaults → global → the store's project layer) replaces it and `devteam bind` imports the file into the project layer, moving it to quarantine — see `CLAUDE-md/cli.md` § Layout, memory and preferences. The file is created by `install.sh` on first install and validated/migrated by the health check. The authoritative static default schema lives in `scripts/lib/preferences-defaults.json` — the single source of truth read by both `install.sh` (on install/update) and the `session-start.sh` health-check backfill (on every session).

### Schema

```json
{
  "language": "pt-BR",
  "context_window_percent_warning": 55,
  "context_window_percent_limit": 65,
  "suppress_notifications": false,
  "session_summary_max_days": 30,
  "session_summary_max_entries": 30,
  "docs_stale_after_days": 30,
  "auto_update": true,
  "update_check_interval_hours": 24,
  "model_max_tokens": 0,
  "session_no_commit_turns": 8,
  "telemetry": true,
  "worktree_active": false,
  "worktree_base_branch": null,
  "worktree_commit_action": "ask",
  "auto_learn_before_commit": true,
  "worktree_path": ".worktrees",
  "worktree_docker_isolate": true,
  "sprint_execution_strategy": "native-forks",
  "sprint_max_parallel": 3,
  "sprint_progress_mode": "quiet",
  "qa_browser": null,
  "review_gate_mode": "auto",
  "ci_cd_detected": null,
  "recall_active": true,
  "check_active": true,
  "repair_hints_active": true,
  "branch_overlap_active": true,
  "orchestrator_default": true
}
```

**These are the values a preferences.json gets when it does not exist yet.** They are never applied to a file that already exists: `install.sh` merges with existing values winning, and the backfill only adds absent keys. `credentials.local.json` is created from the template when absent, by `devteam bind`, `sync`, `update` and `doctor`, only when git ignores it, and never overwritten (ADR-0077); see [Credentials Reference](../docs/credentials.local.md) for creation methods.

**Consent keys — `telemetry`, `auto_update` and `branch_overlap_active`.** All are `true` in the schema, which is the value a *fresh* file gets (for `telemetry`, still subject to the install prompt below). None is ever written as `true` into a preferences.json that already exists: that file's owner never saw a prompt for a field added after they installed, so an absent key means "no". `install.sh` and the session-start backfill write `false` in that case. `branch_overlap_active` is a consent key for that backfill only: the v3 cascade (`scripts/lib/devteam/prefs.py` `CONSENT_KEYS`) lists just `telemetry` and `auto_update`, so a v3 project resolves it to `true` unless a layer sets it (ADR-0052).

### Retiring a key

When a key is no longer read by any code, retire it rather than only deleting it: files written before the change still hold the key, and without the retirement steps the CLI would report it as an unknown key in every one of them. Follow this checklist:

1. **Remove from `scripts/lib/preferences-defaults.json`** — the canonical schema
2. **Remove from all mirrors** listed in CLAUDE.md § User Preferences (the install.sh heredoc, this file, `skills/shared/user-preferences/SKILL.md`, `README.md` worktree table if listed)
3. **Add to `RETIRED_KEYS` in `scripts/lib/devteam/prefs.py`** — resolution skips it with no error, `prefs set` refuses it, `prefs unset` still removes it, a v2 import lists it as ignored
4. **Add to `RETIRED_KEYS` in `app/src/renderer/preferences/schema.ts`** — the app never lists it, even from older CLIs
5. **Drop from `PREFERENCE_RULES` in `app/src/shared/preferenceRules.ts`** — app/test/preferences.test.ts enforces that app fields and rules match defaults exactly
6. **Do NOT delete from existing `preferences.json` files** — the No-Destruction Rule forbids it

Existing preferences.json files keep the key forever; the backfill does not reintroduce it.

**Example:** `transcript_multiplier` retired 2026-10-01.

| Field | Default | Purpose | Consumed at (read → applied) |
|-------|---------|---------|-------------------------------|
| `language` | `"pt-BR"` | BCP 47 language tag for agent conversation with the user. The installer prompts for it on first install; this is the value used when nobody answers | `skills/shared/project-context/SKILL.md` (agent-executed) |
| `context_window_percent_warning` | `55` | % at which agents emit a `warning` notification | `scripts/hooks/stop/04-notifier.sh` |
| `context_window_percent_limit` | `65` | % at which agents emit a `critical` notification | `scripts/hooks/stop/04-notifier.sh` |
| `suppress_notifications` | `false` | `false` / `true` / `["info"]` — suppress notification types | `scripts/hooks/stop/04-notifier.sh`, `scripts/hooks/session-start.sh`, `scripts/hooks/lib/update-check.sh` (update notices, via `session-start.sh`) |
| `session_summary_max_days` | `30` | Days before session-summary entries are trimmed | `skills/shared/project-context/SKILL.md` (agent-executed) |
| `session_summary_max_entries` | `30` | Maximum number of session-summary entries | `skills/shared/project-context/SKILL.md` (agent-executed) |
| `docs_stale_after_days` | `30` | Days before `session-summary.md` (session start) and `project.md` (the health check) are flagged as stale | `scripts/hooks/session-start.sh`, `skills/shared/notifier/SKILL.md` |
| `auto_update` | `true` on a fresh file, `false` on backfill | Auto-update when a new version is detected. No effect in a v3-bound project: the hook notifies either way, and a click on the notice opens the app's update banner (ADR-0071, ADR-0078). Consent key — see the note above the table | `scripts/hooks/lib/update-check.sh` (`uc_auto_update_enabled`), gates the update check in `scripts/hooks/session-start.sh` |
| `update_check_interval_hours` | `24` | Hours between update checks | `scripts/hooks/lib/update-check.sh` |
| `model_max_tokens` | `0` | Context window used to compute the context percentage from transcript tokens. `0` or `null` = auto: the window the provider reports, else `scripts/lib/model-context.json`, else 200000 (`scripts/lib/devteam/model_context.py`). Any positive number pins it | `scripts/hooks/stop/04-notifier.sh` |
| `session_no_commit_turns` | `8` | Turn count after which a `warning` fires if the session has real work (dirty working tree) but HEAD hasn't moved since `session-start.sh` recorded it. Fires at most once per session | `scripts/hooks/stop/04-notifier.sh` |
| `telemetry` | written by consent, not by the schema | Anonymous usage telemetry. On first install `install.sh` **overwrites** the schema value with the user's answer, and it is `false` unless the user actively accepted — see "Telemetry consent" below. Set to `false` at any time to opt out. No personal data is ever collected — see `PRIVACY.md` | `scripts/lib/telemetry-guard.sh` (`_telemetry_enabled`), consumed by `scripts/hooks/pre-tool-use/02b-telemetry.sh`, `scripts/hooks/stop/05-telemetry.sh`, `scripts/helpers/telemetry-send.sh` |
| `worktree_active` | `false` | When `true`, coding agents default to a git worktree per task without asking. See [worktree cascade](#worktree-defaults) | CLAUDE.md worktree decision cascade + `## Worktree Isolation` section in every coding agent (agent-executed) |
| `worktree_base_branch` | `null` | Base branch for new worktrees. `null` = auto-detect (`origin/HEAD` → current branch). Project `CLAUDE.md`/config overrides | `skills/shared/worktree/SKILL.md`, `skills/shared/worktree/references/branch-flow.md` (agent-executed) |
| `worktree_commit_action` | `"ask"` | Default `/devteam:commit` behavior inside an active worktree: `ask`, `finalize`, `rebase`, or `commit-only`. Lets Codex skip the interactive chooser when a fixed action is preferred | `commands/commit.md` (agent-executed) |
| `auto_learn_before_commit` | `true` | When `true`, `/devteam:commit` Step 2.7 runs `/devteam:learn --embedded` silently before grouping the commits — no plan, no approval — so the docs it writes land in the same commit run. Set to `false` to skip it by default (equivalent to always passing `--skip-learn`) | `commands/commit.md` (agent-executed) |
| `worktree_path` | `".worktrees"` | Directory where worktrees are created (`<path>/<context>/<title>`) | `skills/shared/worktree/SKILL.md` (agent-executed) |
| `worktree_docker_isolate` | `true` | When `worktree_active` and the project uses Docker Compose, spin up an isolated compose stack per worktree. Gated: no effect unless both conditions hold | `skills/shared/worktree/SKILL.md`, `skills/shared/worktree/references/docker-isolation.md` (agent-executed) |
| `sprint_execution_strategy` | `"native-forks"` | Default for requests that select several sprints (`/devteam:sprint <scope> --all`, several numbers, or plain language): `native-forks` runs one session fork per sprint and asks once before the first fork while forks cannot yet run on Autopilot; `worktree` keeps the current `--all` behavior. A single sprint runs in the session unless `--orchestrate` asks for a fork. Neither value starts an unattended run or authorizes a merge | `commands/sprint.md`, `skills/shared/sprint-orchestration/SKILL.md` (agent-executed) |
| `sprint_max_parallel` | `3` | Maximum concurrent ready, non-conflicting sprints in native orchestration; values are `1`–`16` and actual host/resource capacity can lower the result | `skills/shared/sprint-orchestration/SKILL.md` (attended, agent-executed), `scripts/lib/devteam/sprint_orchestration.py` (unattended Codex) |
| `sprint_progress_mode` | `"quiet"` | `quiet` keeps routine native orchestration progress out of root chat; `verbose` also reports routine transitions. Decisions, actionable failures and final results remain visible in both modes | `skills/shared/sprint-orchestration/SKILL.md` (agent-executed) |
| `qa_browser` | `null` | Preferred browser when the in-app Claude browser is unavailable — used by `qa-specialist` browser testing and by the Visual Check Gate. `null` = ask on first use and offer to save the choice here | `skills/shared/interaction-patterns/SKILL.md` § Visual Check Gate → Browser Choice |
| `review_gate_mode` | `"auto"` | What the Review Next-Step Gate does when a flow that changed code finishes: `ask` (show the gate), `auto` (run the recommended review without asking; `/devteam:sprint` also applies task findings without asking), or `skip` (go straight to the commit/PR hand-off). Absent or unknown means `ask`. A review a command runs as a mandatory phase is not affected | `skills/shared/interaction-patterns/SKILL.md` § Review Next-Step Gate (agent-executed) |
| `ci_cd_detected` | `null` | Cached result of the GitHub Actions detection (`.github/workflows/*.yml`/`.yaml` present). `null` = not yet checked; `true`/`false` once checked. A cached `true` is trusted as-is; a cached `false` is always rechecked (cheap, and workflows get added over time) | `skills/shared/github-actions/SKILL.md` (agent-executed) |
| `recall_active` | `true` | Per-prompt recall pointers from the ADR, wiki and reuse retrieval indexes (ADR-0048). Not an opt-out: the hook ignores `false` (ADR-0048, amended 2026-11-29); the key is hidden in the desktop app | the per-prompt recall hook (`scripts/hooks/`) |
| `check_active` | `true` | The `devteam check` pre-flight that compares the branch diff with base-branch decisions in `/devteam:pr` and `/devteam:push` (ADR-0049). `false` turns it off | `commands/pr.md`, `commands/push.md`, `devteam check` |
| `repair_hints_active` | `true` | Repair hints surfaced from the machine-local repair ledger after repeated command failures (ADR-0051). `false` turns it off | the repair-ledger hint hook |
| `branch_overlap_active` | `true` on a fresh file, `false` on backfill | Warnings about overlapping edits on teammates' unmerged branches (ADR-0052). `false` turns it off. Consent key — it fetches from the remote | the branch-overlap check |
| `orchestrator_default` | `true` | Makes the `orchestrator` persona the Claude Code session default (ADR-0062): `devteam bind`/`sync` write `"agent": "orchestrator"` into the git-ignored `.claude/settings.local.json`, only when `agent` is absent there; `false` removes it only while it still holds that value. Not a consent key. opencode and Codex have no default: use `/devteam:orchestrate` (or opencode's agent switcher) | `devteam bind`/`sync`, `install.sh` |

> **Fallback safety**: all scripts that read `preferences.json` use hardcoded defaults for every key. If the file is missing, malformed, or a key is removed, scripts fall back to the defaults above without error. Never leave a key out — the schema above is the authoritative default set.
>
> **Keep the "Consumed at" column current.** It exists so a new field's wiring can be verified by reading this table instead of grepping the repo — the same gap-check done when this column was added found every field already wired, but with no single place recording that. When you add a preferences field, add its consumer(s) here in the same change; when you move a consumer, update this row instead of leaving it stale.

> **Exception — the `telemetry` read path fails closed.** `scripts/lib/telemetry-guard.sh` is the single definition of the gate (`_telemetry_enabled`), sourced by `scripts/helpers/telemetry-send.sh`, `stop/05-telemetry.sh` and `pre-tool-use/02b-telemetry.sh`. It returns "disabled" for a missing file, an unreadable file, a **missing `telemetry` key**, or no `python3` to read it with — consent that was never recorded is not consent. Never flip that to `true`, and never let a consumer that cannot source the guard fall back to sending.
>
> **The read path and the backfill now agree.** They used to disagree: `preferences-defaults.json` carries `"telemetry": true`, so a legacy file missing the key read as *disabled*, and then the next session start backfilled the schema value and silently flipped it to *enabled*. The fix was not to change the schema value — a fresh install should still default to enabled, subject to the prompt — but to make the backfill consent-aware. `telemetry`, `auto_update` and `branch_overlap_active` are `CONSENT_KEYS` in both `install.sh` and `scripts/hooks/session-start.sh`: when the key is absent from an **existing** `preferences.json`, `false` is written, not the schema default. Keep the two lists in sync, and do not add a key to either without deciding whether an absent value means "no".

### Telemetry consent

`install.sh` decides the value on **first install only** (no existing `preferences.json`); on every re-install and update an existing value is preserved untouched.

| Situation at install time | `telemetry` written |
|---|---|
| A controlling terminal is reachable (`/dev/tty` opens) and the user answers Enter/`y` | `true` |
| …and the user answers `n` | `false` |
| …and nobody answers within 60s, or stdin hits EOF | `false` — silence is not consent |
| `DEVTEAM_NONINTERACTIVE=1` (CI, image builds, provisioning) | `false`, no prompt |
| No terminal reachable at all | `false`, with a printed note explaining how to enable it later |

The reachability test is "can we open `/dev/tty`", **not** `[ -t 0 ]`. The documented install path is `curl … | bash`, where stdin is a pipe and `[ -t 0 ]` is false even with a human watching — which is how the prompt used to be skipped while the value was preset to `true`.

### Worktree defaults

`worktree_*` keys set the **default** worktree behavior; the per-session file `.dev-team-agents/.worktree-session` overrides them. Coding agents resolve the decision in this order:

| Precedence | Source | Behavior |
|---|---|---|
| 1 (highest) | `.dev-team-agents/.worktree-session` present | Follow the stored per-session decision silently |
| 2 | `worktree_active` present in `preferences.json` | Use it **without asking**; write the session file so the rest of the session is consistent |
| 3 (fallback) | key absent (legacy install) | Ask the user once (original behavior) |

### Health-check backfill

On every session start, `scripts/hooks/session-start.sh` compares `preferences.json` against `scripts/lib/preferences-defaults.json` and writes any **missing** key with its default value. Existing user values are never overwritten; the write is a no-op when the file is already complete. This self-heals installs that predate a new key.

**Consent keys are the exception.** `telemetry`, `auto_update` and `branch_overlap_active` are backfilled as `false`, never as the schema's `true`. The file already existing means its owner never saw a prompt for a field added later, so the backfill must not decide for them. Nothing else is special-cased.

### Sprint orchestration defaults

The three `sprint_*` keys are behavior preferences, not consent. They do not start Autopilot,
approve local integration, grant push or PR access, or bypass provider capability checks. An
attended orchestrated request needs the user's request and a yes per merge. Only an unattended
Codex run requires a fresh scoped authorization, and its children receive only the admission that
flow establishes. `native-forks` is the default for a multi-sprint request. A stored `worktree` value keeps its current behavior; changing the default does not rewrite it. `native-forks` falls back only through
the explicit runtime flow when a provider cannot create forks.

### Language Rule

| Output | Language |
|--------|---------|
| Documents (ADRs, session-summary, changelogs, code comments) | **Always English** |
| Plans presented for user approval | **`language` field from `preferences.json`** — plans are conversation items, not documents |
| Conversation with the user (responses, questions, notifications) | **`language` field from `preferences.json`** — fallback to English |

### Migration

The legacy `.auto-update` flag file is automatically migrated to `preferences.json → auto_update` by `install.sh` and the health check.
