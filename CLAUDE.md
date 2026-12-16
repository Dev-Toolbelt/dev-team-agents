# CLAUDE.md — dev-team-agents
Instructions for working on this repository. These rules apply to Claude when authoring or modifying agents, skills, scripts, and documentation inside `dev-team-agents`.

---

## What This Repo Is

**Multi-agent development harness** — a harness for organizing AI agents in software development. Not just a bundle of agents: it is the layer that governs how those agents plan, execute, test, review, and record their work.

Stack-agnostic, project-aware. Installed at the project level (`.dev-team-agents/`) — not globally.

The canonical source (`agents/`, `commands/`, `skills/`, `scripts/hooks/`) is **provider-agnostic**. Claude Code is the default provider; opencode and OpenAI Codex CLI are supported via a render engine (`scripts/render-provider.sh`) that emits the provider-specific file tree per target project. See `docs/providers.md` for the tier → model id map and the per-provider install scripts.

This file is the single home of the contributor rules. `AGENTS.md` only points Codex and opencode contributors here: Codex never reads `CLAUDE.md`, and opencode reads it only when no `AGENTS.md` exists — and one always does, because `install-codex.sh` writes it. Never put a rule there.

### Provider Parity Rule

**Any change to provider-facing behavior is implemented and tested for every supported provider, never for Claude Code alone.** The supported set is `scripts/lib/devteam/providers.py:ALL_PROVIDERS` (today: `claude`, `opencode`, `codex`) — read it, do not restate it.

Provider-facing means anything a provider's install observes: `bind` / `sync` / `unbind` / `doctor` / `migrate`, the installers (`install-opencode.sh`, `install-codex.sh`, `install-provider.sh`, `update.sh`), the render engine, hook wiring, and the agents, commands and skills a provider receives.

- A plan for such a change lists each provider in scope. Excluding one is a decision: the plan names it and says why, and the PR template's parity checkbox records it.
- Tests iterate `ALL_PROVIDERS` rather than naming providers, and keep a per-provider fixture map that fails when a provider is added without a case — `tests/test_provider_ownership.py` is the pattern.
- A guarantee that `bind.py` enforces for Claude natively must be enforced for the delegated providers through their installers too. Claude being the identity case is not a reason for the others to skip a check (ADR-0022 is what that gap cost).

---

## Language

**All content in this repository must be written in English** — agents, skills, templates, comments, commit messages, and documentation — unless a specific piece of content is explicitly marked as an exception (e.g., a locale-specific example).

This applies to:
- Agent instructions and behavior descriptions
- Skill bodies and reference material
- Prompt and command templates
- Template files
- README.md, CLAUDE.md

### README Sync Rule

`README.pt-BR.md` is the Portuguese translation of `README.md`. **Any change made to `README.md` must also be reflected in `README.pt-BR.md`** in the same commit or PR. These two files must always be kept in sync. If you update one, update the other.

### Auto-Docs Rule

After completing any task that changes **observable behavior** — installation flow, update mechanism, script flags, `.claude/` directory structure, versioning strategy, or agent/skill naming — **automatically update `README.md`, `README.pt-BR.md`, and `CLAUDE.md`** before considering the task done. Do not wait to be asked. The update must happen in the same working session as the change that triggered it.

---

## Mandatory Plan Mode Before Any Execution

**Before executing any non-trivial task** (file creation, file modification, script changes, refactoring, agent authoring), you MUST:

1. Present a plan using the canonical format in `templates/plan-template.md` (installed projects: `.dev-team-agents/templates/plan-template.md`)
2. State explicitly: **"Awaiting your approval before proceeding."**
3. Only execute after the user approves

One-liner fixes (typo, single-line change, rename in one file) may proceed without a plan. Everything else requires a plan.

**Never execute and then explain.** Always plan first, execute second.

### Parallel Execution After Approval

When generating a plan, use the `Par.` column in the STEPS table to group steps that can run simultaneously:
- Assign the same letter (A, B, C…) to steps with no dependency on each other
- Use `—` for steps that must complete before the next can start
- After the user approves, explicitly instruct them: **send all prompts for the same Par. group in a single message** so the agents run in parallel

This reduces total wall-clock time significantly on multi-agent tasks.

### Mandatory Scoped Review Before Done

Every task that changes functionality in this repository ends with a review-and-fix pass, **run automatically, without asking**. It is skipped only for one-liner fixes (typo, single-line change, rename in one file) and for changes that touch no functionality (`docs/`, README, CHANGELOG, code comments, formatting). Edits to `agents/`, `commands/`, `skills/`, `templates/` and `CLAUDE.md` rules are functionality and are never exempt. This is a project-level rule, so it wins over the shipped Review Next-Step Gate per the Coexistence Rule — and the gate is never reached anyway: this pass satisfies its "a review already ran this session" skip condition. The Visual Check Gate and the commit/PR hand-off still follow.

| Point | Rule |
|---|---|
| **Owner** | The main conversation (or outermost orchestrator). A sub-agent reports its touched paths and never starts the pass itself |
| **Plan** | Every plan for such a task ends with a `Scoped review` step, so approving the plan covers the in-scope fixes |
| **Scope** | When the plan is approved, save `git status --porcelain` and `git diff` to the scratchpad as the baseline; the scope is the current diff minus that baseline. Reviewer prompts name the touched files and hunks and say everything else is out of scope |
| **Reviewers** | This repo's own map, not the shipped classifier: `code-reviewer` always — when it classifies the diff as `BOTH`, spawn `backend-reviewer` and `frontend-reviewer` instead; `security-specialist` when `scripts/`, hooks, the CLI, credentials or installers are touched; `software-architect` when a canonical rule, provider-facing behavior or an ADR Trigger Rule case is touched; `qa-specialist` when a spec or acceptance criteria exist. Spawned in parallel under `skills/architecture/orchestration/SKILL.md` § Spawn Integrity — a reviewer that did not run means the task is not done |
| **Fix** | Apply in-scope BLOCKING and SUGGESTION findings without asking. A fix beyond the approved plan (new file, behavior change, anything provider-facing) goes through `AskUserQuestion`; NITs and out-of-scope items are listed |
| **Re-verify** | `helpers/agent-lint.sh`, `helpers/size-limits.sh`, `helpers/plugin-lint.sh` when `plugins/` changed, `helpers/orphan-skill-scan.sh` when `agents/` or `skills/` changed, `helpers/canonical-facts.py` when `agents/`, `skills/`, `commands/` or `templates/` changed, and tests per `skills/shared/scoped-test-execution/SKILL.md`. At most **one** re-review, limited to the fixed hunks; BLOCKING items it still finds are reported as open and asked about. This cap wins over the shipped Review Loop (`skills/shared/review-result/SKILL.md`) for this pass |
| **Done** | Only after the review returned and its fixes landed — wrap-up and the session-summary entry come after it. The close carries a table built from returned run banners and `review-result` markers: reviewer · findings · applied · left open. Zero findings is a valid result |

Commits and pushes still happen only when the user asks.

---

## Authoring Standards

- **Path budget:** every repo-relative path under the shipped trees (`versions.INSTALLED_ENTRIES`) stays within 120 characters, enforced by `tests/test_shipped_path_budget.py`, because the Windows store prefix plus the path must stay under MAX_PATH (260). Rationale: `docs/wiki/windows/python-tarfile-hits-max-path.md`

- **Authoring rules live in [`CLAUDE-md/authoring-standards.md`](CLAUDE-md/authoring-standards.md).** Load that file in full when the task edits `agents/`, `skills/`, `commands/`, `templates/` or `scripts/` — it owns the Agents, Skills, Templates and Scripts standards, the Quiz-first Rule, the Contradiction Guard, the Canonical Rule Homes table and Token Efficiency. Never restate those rules here, in an agent, a command or a skill.

### Skills (`skills/**/*.md`)

→ See [`CLAUDE-md/authoring-standards.md`](CLAUDE-md/authoring-standards.md) for the authoring rules kept out of this always-loaded file.

#### User-Invocable Skills

Skills that users trigger directly via slash command must be registered here:

| Skill | Path | Trigger |
|-------|------|---------|
| `skill-creator` | `skills/skill-creator/SKILL.md` | `/skill-creator` or "create/update a skill" |
| `agent-creator` | `.claude/skills/agent-creator/SKILL.md` — tracked in this repo, but `.claude/` is stripped from the package by `scripts/lib/strip-tarball.sh`, so it never reaches an installed project. Available to contributors working inside this repo only. | `/agent-creator` or "create/update an agent" |
| `repo-release-prep` | `.claude/skills/repo-release-prep/SKILL.md` — contributor-only, same fate as `agent-creator`: tracked here, stripped from the package. **Named apart from the shipped `release-prep` on purpose.** The two are different documents — this one is the 10-step runbook for tagging *this* repository (orphan scan, agent compliance, README sync, package exclusions, this very table), while `skills/shared/release-prep/SKILL.md` is the generic checklist a bound project gets. They shared the name `release-prep` until the collision blocked `devteam bind` on this repository, because bind will not write a framework skill's symlink over a real directory. | `/repo-release-prep` |
| `review` | `agents/code-reviewer.md` | `/review`, `/review backend`, `/review frontend`, `/review both` |

**Command-level skills** — loaded by `commands/*.md` files rather than by agents directly:

| Skill | Used by |
|-------|---------|
| `current-context` | All `/devteam:*` commands — detects branch/worktree state before executing |
| `spawn-classifier` | `/devteam:plan` and multi-agent commands — decides conditional agent spawn |

#### User-Invocable Commands (`commands/*.md`)

Slash commands installed to `.claude/commands/devteam/` and invoked as `/devteam:<name>` (e.g. `/devteam:plan`). This keeps all devteam commands namespaced and separate from any project-specific commands. Each command spawns agents via the Task tool and restricts scope to the current git branch/worktree unless overridden by the user.

Commands are subject to the same authoring discipline as agents: **max ~200 lines each**, enforced by `helpers/size-limits.sh`, and the **Quiz-first Rule** below, enforced by `helpers/agent-lint.sh`. A command is a thin orchestration wrapper — it must never restate a skill it already loads.

→ See [`CLAUDE-md/commands.md`](CLAUDE-md/commands.md) for the full command → agents table, the conditional/test-gated spawn markers, the `current-context` and Plan-Gate exception lists, the command-tier mirror rule, the Claude-only frontmatter keys (`model:`, `argument-hint`, `description`), and the Code Reviewer router roles.

---

## File Structure

→ See [`CLAUDE-md/file-structure.md`](CLAUDE-md/file-structure.md) for the repository tree and the two `helpers` directories: root `helpers/` is dev-only and stripped from the package, `scripts/helpers/` ships. When a rule or script path references "helpers", state which of the two it means.

---

## User Preferences

→ See [`CLAUDE-md/preferences.md`](CLAUDE-md/preferences.md) for the preferences.json schema, language rules, and migration notes.

**`scripts/lib/preferences-defaults.json` is the single source of truth for the default schema.** Everything else is a mirror, and the set had already drifted five ways before it was reconciled (`qa_browser` missing from one, `telemetry` inverted in another, eight fields missing from a third). When you change a key, change every mirror in the same commit:

| Mirror | Why it cannot just read the JSON |
|--------|----------------------------------|
| `scripts/install.sh` — no-python3 fallback heredoc | No JSON parser available on that path |
| `CLAUDE-md/preferences.md` — schema block + field table | Documentation |
| `skills/shared/user-preferences/SKILL.md` — schema block + field table | Documentation read by agents |
| `docs/user-preferences.md` / `docs/user-preferences.pt-BR.md` — schema block, key table and effects table | Documentation |

`skills/shared/project-context/SKILL.md` and `skills/shared/setup-health-check/references/checks-list.md` **read the canonical file** instead of mirroring it — keep them that way.

**Defaults apply only to a file that does not exist.** `preferences.json` is created when absent and never rewritten: install merges with existing values winning, and the session-start backfill only adds missing keys. `credentials.local.json` is created from the template when absent, by `devteam bind`, `sync`, `update` and `doctor`, only when git ignores it, and never overwritten (ADR-0077); see [Credentials Reference](docs/credentials.local.md) for creation methods. **`telemetry`, `auto_update` and `branch_overlap_active` are `CONSENT_KEYS`** — all default to `true` in a fresh file, but are backfilled as `false` into a pre-existing one, because that file's owner never saw a prompt for a field added after they installed. The lists live in `scripts/install.sh` and `scripts/hooks/session-start.sh`; keep them in sync. The v3 cascade's own list (`scripts/lib/devteam/prefs.py`) holds only `telemetry` and `auto_update`: a v3 project resolves `branch_overlap_active` to `true` unless a layer sets it (ADR-0052).

### Machine-Local Records

**`scripts/lib/devteam/paths.py:MACHINE_LOCAL_RECORDS` is the single source of truth** for what a project's state belongs in the machine-local subtree. When adding a machine-local record, add its **basename** (case-insensitive) to that tuple and mirror it in every place it is mentioned:

| Mirror | Purpose |
|--------|---------|
| `scripts/lib/devteam/paths.py` — `MACHINE_LOCAL_RECORDS` | Canonical classifier, read by `is_machine_local_record(name)` |
| `CLAUDE-md/cli.md` — `data/machines/<machine-id>/projects/<id>/…` section | Documentation; enumerate what lives in the machine subtree |
| `CLAUDE-md/user-data.md` — § Under v3 layout 2 | Documentation; explain the migration and the rule for new files |
| `scripts/lib/devteam/paths.py` — docstring of `MACHINE_LOCAL_RECORDS` | Rationale for the list |

The set today: **`state.json`, `bind-manifest.json`, `telemetry-queue.json`** (all in the store's machine-local folder), **`audit.log`, `notifications.jsonl`, `notifications-seen.json`** (ADR-0017), the **`task-board/`** directory of per-session task records (ADR-0018), **`integrations-status.json`** (the last integration connection test), **`entitlement.json`** (the signed account entitlement, ADR-0029), **`account-session.json`** (the non-secret half of the signed-in session, ADR-0029), **`command-usage.json`** (how often each devteam command was run on this machine, ADR-0030), **`global-skills-lock.json`** (source and content hash of each skill `devteam skills install` placed, ADR-0040), **`backlog-claims.json`** (which orchestrator on this machine holds which sprint task, until when, ADR-0044), **`repair-ledger.json`** (shell failures and the delta that fixed them on this machine, ADR-0051), the **`qa-sessions/`** directory of browser sessions `devteam qa auth` signed in for a release QA run (ADR-0054), **`workflow-run.json`** (the last workflow run of a project on this machine, ADR-0073), the **`tool-runs/`** directory of per-tool run records of standalone tools (ADR-0092), the **`autopilot-runs/`** directory of autopilot run records and decision logs (ADR-0089), **`run-history.jsonl`** (the append-only index of every workflow or tool run on this machine, in the store's machine folder) and the **`workflow-runs/`** directory of kept per-run records (ADR-0094), plus every dot-prefixed name (cache, ETag, marker file). **`credentials.local.json`** is a special case: machine-local by classification (ADR-0024) but lives in the project tree at `.dev-team-agents/credentials.local.json`, never in the store, and is ignored by the bind-managed `.gitignore` block. When a review or ADR discussion finds a record that should be machine-local but is not listed, add it to the tuple and update the mirrors in the same commit.

`global-plugin-settings/` is machine-local: explicit global plugin enablement and configuration
applies to bound projects on this machine. It is excluded from portable exports, so importing
preferences elsewhere cannot silently enable hooks or MCP servers on another host.

---

`sprint-orchestrations/` is part of that same machine-local set: it records native session identities,
scoped execution consent, worktree ownership and verified integration receipts. Its classifier
remains `paths.MACHINE_LOCAL_RECORDS`; never infer portability from the JSON filenames inside it.

## Notification System

→ See [`CLAUDE-md/notifications.md`](CLAUDE-md/notifications.md) for format, types, channels, native sounds, suppression, and context window estimation.

---

## User Data Directory

→ See [`CLAUDE-md/user-data.md`](CLAUDE-md/user-data.md) for directory structure, file purposes, gitignore rules, and package exclusions.

---

## Versioning

→ See [`CLAUDE-md/versioning.md`](CLAUDE-md/versioning.md) for the semantic versioning policy, including pre-release names for builds ahead of a release (`2.49.0-dev.1`, never an invented patch), the desktop app's own version line in `app/package.json`, and the signed `app-v*` metadata boundary for application updates.

The desktop app's integrated updater coordinates independent App, CLI, and core identities. Its
machine-local `automaticUpdates` opt-in is separate from project `auto_update`; signed release
manifests and build-injected trust keys are required, and unsigned/source builds fail closed. See
[`docs/development/integrated-updater-contract.md`](docs/development/integrated-updater-contract.md)
for the state, IPC, ordering, and release-channel contract. The updater UI uses the existing App
brand assets and semantic theme tokens through `app/src/components/AppDialog.tsx`, the reusable
modal for new dialogs and gradual migrations inside the main App. Background trust-only
restrictions stay quiet; explicit checks show localized guidance and collapsed diagnostics without
an ineffective retry. Dismissing the modal does not cancel the main-owned update attempt.

---

## Plugins

The global desktop Plugins tab reads global manifests from the store's current core; project
Plugins reads the project's selected core. `DEVTEAM_CLI_PATH` selects only the executable.
RTK and Context Mode use machine-local global settings, applied to current and future bound
projects after explicit enablement; CodeGraph remains project-scoped. Global mutation reports
must expose incomplete reconciliation, and installation UI must retain progress and final feedback.

A plugin is an optional integration whose manifest declares global or project scope in `plugins/<name>/plugin.json`. See `plugins/README.md` for the authoring guide and `docs/development/adrs/0019-plugins-as-manifest-declared-per-project-integrations.md` for the design.

The CLI surface is `devteam plugin {list,show,install,enable,disable,config,run}`, with `--path` and `--json` flags. `plugin install <name> --requirement <binary>` repairs a pinned requirement (ADR-0106; see `CLAUDE-md/cli.md`). Project settings live in `.dev-team-agents/plugin-settings/<name>.json` (committed); `plugin global` manages machine-local global settings. Hooks are dispatched by `scripts/hooks/pre-tool-use/02d-plugins.sh` and `scripts/hooks/stop/99a-plugins.sh`. A manifest's `category`, `tags`, `links`, `compatibility`, and optional managed `install` reference drive the desktop catalog; RTK and Context Mode are optional Token efficiency integrations, while CodeGraph is Code intelligence. Installation is explicit and separate from enablement/configuration. A manifest's `mcp` field declares one MCP server; `scripts/lib/devteam/plugin_mcp.py` is its only writer and reconciles it in every bound provider's config on `bind`, `sync`, `unbind`, `plugin enable`/`disable` and `plugin install` of an already-enabled plugin — never add per-provider MCP wiring to an installer (ADR-0075). A manifest's `instructions` field names a short Markdown file; `scripts/lib/devteam/plugin_instructions.py` is its only writer and keeps it fenced between `<!-- devteam:plugin <name> -->` markers in each bound provider's `CLAUDE.md` / `AGENTS.md` at the same points, and enabling a retired plugin's replacement drops the old routing key and quarantines its settings (ADR-0083).

---

## v3 — Global Store, Project Bind and the `devteam` CLI

One installation per machine, many bound projects: the canonical tree lives in a versioned **core**
store, durable state lives in a separate **data** store, and each project carries only a committed
`project.json` (identity, `layout`, `context_paths`, optional `docker.compose_files`) plus excluded, regenerable bind artifacts. An
update writes one version and `devteam sync --all` re-points every project that is not pinned.

**`data/` is split by what a record says** (ADR-0013): what the user authored or decided is portable
and stays at the top of the store; what this machine observed or built — the registry, the bind
manifests, `state.json`, locks, caches and credential *values* — lives under
`data/machines/<machine-id>/`. `paths.is_machine_local_record()` is the single answer to which side a
record belongs on; never re-derive that rule at a call site. No synchronisation exists or is implied.

**Credential references are portable; values are machine-local** (ADR-0010): `data/credentials/` holds the
**references** (purpose, scope, which backend holds the value — no secret data), reviewed and diffed in git;
`data/machines/<machine-id>/secrets/` or the OS keychain holds the **values** themselves, never exported or
shared. This split keeps the references reviewable while values stay on the machine that set them. Reading a
value is audited (who, when, which key) in a machine-local append-only log.

A project's memory moves into the store only when the user runs **`devteam upgrade`** — `bind`,
`sync`, `update` and `migrate` report a stale `layout` and change nothing. Preferences cascade in
three personal layers and are resolved on write into `.dev-team-agents/resolved/preferences.json`,
which is the one file agents read; `context_paths` is committed topology, not a preference.

The CLI is python3 (`scripts/cli/devteam`, implementation in `scripts/lib/devteam/`); hooks stay
bash. Contributors working in that tree are bound by the **No-Destruction Rule** — canonical home
and its one named CLI exception in `skills/shared/setup-health-check/SKILL.md` — and by the rule
that **every store mutation is locked and written atomically**.

The CLI's `--json` output is the desktop app's public API (ADR-0011); an output shape change is a
breaking change. GitHub project preparation uses the gated local-write `devteam integration prepare`
operation documented in
[`CLAUDE-md/cli.md`](CLAUDE-md/cli.md) and ADR-0102. It prepares local Git before persisting a
binding, requires only read access to the existing GitHub repository, and never creates a GitHub
repository, commits, pushes, creates a merge commit, rebases or replaces an existing origin.
The contract is swept across every subcommand by `tests/test_json_contract.py`,
discovering commands from the real parser rather than a hardcoded list.

Project cost estimates, their coverage states and the bounded desktop projection are defined in
[`docs/specs/project-cost-metrics-contract.md`](docs/specs/project-cost-metrics-contract.md) and
recorded by ADR-0088; keep provider-specific capture additive to that contract. A paired UTC trend
range filters only the chart projection; full-history KPIs and rankings retain their population.

→ See [`CLAUDE-md/cli.md`](CLAUDE-md/cli.md) for the store layout, bind modes, the command table,
the `--json` contract and exit codes, and the contributor rules.
The compatibility gate classifies `backlog status` as read-only and `sprint-run manifest` as
store-neutral: the latter persists machine-local consent metadata without granting execution.
**Accounts** ([ADR-0029](docs/development/adrs/0029-mandatory-accounts-owned-by-the-cli-licensed-through-a-signed-offline-entitlement.md)): a signed-in account gates the CLI, `warn` then `enforce`; see [`CLAUDE-md/cli.md`](CLAUDE-md/cli.md) § Account.

---

## Immutability Contract

These files are installed at a fixed path (`.dev-team-agents/`) and replaced entirely on every update. Users are warned not to modify them directly. When authoring changes:

- Maintain backward compatibility where possible
- If a breaking change is unavoidable, document it in the PR description and README release notes
- Never remove a skill or agent without a deprecation cycle (one minor version with a warning)

**Compatibility regime per surface.** Each surface has one rule for how it may change, and the rule lives in one place — this table only points at it:

| Surface | Regime | Canonical home |
|---------|--------|----------------|
| User state — `preferences.json`, project memory, files in a bound project | Never destroyed; defaults fill only what is absent; a structure move needs consent | `skills/shared/setup-health-check/SKILL.md` § No-Destruction Rule · § User Preferences above · ADR-0012 |
| CLI `--json` output and store schemas | Additive freely; a removal ships a `deprecated` list one release first | ADR-0014 |
| Shipped agents, skills and commands | One minor version with a warning before removal | This section |

---

## Agent Memory System

Three mechanisms work together to minimize context loss between sessions. All three are enforced automatically after installation.

### Session Summary Rule

Interactive compaction is a separate per-event checkpoint. It is independent of Git state and
date, and uses the six-field native block (`Objective`, `Stopped at`, `Files involved`, `What
changed`, `Failures and why`, `Next step`). The pre-compact hook prepares a pending cycle; the
provider continuation persists it after compaction. Retries are idempotent and concurrent sessions
are locked. An invalid block is recorded as incomplete and the next context load uses the newest
complete checkpoint from the current branch only. Unattended workflow sessions remain exempt.
Codex remote-v2 first attempts one bounded auxiliary Codex generation from redacted public messages,
with tools, hooks, MCP servers and web search disabled. The extra call fails open; an unavailable or
invalid result falls back to native capture and may remain incomplete rather than claiming success.

**At the end of any session where files were created or modified**, write a new entry at the top of the session summary file. Read `.dev-team-agents/memory-dir` (a one-line pointer) to find the absolute path; on layout 1 it resolves to `.dev-team-agents/user-data/session-summary.md`, and on layout 2 to `data/projects/<project_id>/session-summary.md` in the global store. Write the entry in the format:

```
## YYYY-MM-DD HH:MM:SS | [brief task title]
**Done**: what was implemented or changed

**Decisions**: key choices made and why

**Next**: what remains or is recommended next

---
```

- One entry per session per task; append to the same entry if continuing the same task the same day
- **Always write in English** — even if the conversation with the user is in another language
- This file is read at agent startup via `skills/shared/project-context/SKILL.md`
- The `Stop` dispatcher (`scripts/hooks/stop.sh`) runs `scripts/hooks/stop/01-session-summary.sh`, which detects when this is missing and prompts you. An unattended workflow session (`DEVTEAM_UNATTENDED_RUN=1`, ADR-0073) is the exception: there the dispatcher runs only its `00-` bookkeeping tier and never blocks, and `pre-compact.sh` does not wait for a summary
- **A push is also a finalization signal, not only session end.** `/devteam:push`, and the push that `/devteam:pr` triggers via `gh pr create`, run the same detection the `Stop` hook uses (dirty working tree, staged changes, or a commit made today — see `scripts/hooks/lib/session-summary-detect.sh`) right after the push succeeds, and write today's entry then if it is missing, instead of waiting for the session to end.

**Multi-agent sessions**: when multiple agents work in the same session, each agent **appends** its contribution to today's entry — never overwrites. Use the agent name as a sub-heading:

```
## YYYY-MM-DD HH:MM:SS | [task title]
### backend-developer
**Done**: ...

**Decisions**: ...

**Next**: ...

### frontend-developer
**Done**: ...

**Decisions**: ...

**Next**: ...

---
```

If no entry exists for today yet, create one with the agent name as the first sub-heading.

**Rotation**: after writing a new entry, trim entries older than 30 days from the file. Keep the file under 30 entries total.

### ADR Trigger Rule

Write an ADR when a decision is:
- Hard to reverse (database engine, auth strategy, API design)
- Affects multiple components or agents
- Has non-obvious reasoning that future agents would question

**Create an ADR by running:**

```bash
bash .dev-team-agents/scripts/new-adr.sh "title of the decision"
```

The script prints existing ADR titles and auto-numbers the file — see `skills/shared/adr/SKILL.md` § Check Before Creating before running it, so a decision doesn't get a second, duplicate ADR. Fill in the generated template and change the status from `Proposed` to `Accepted`.

**Automated gap detection.** `scripts/hooks/stop/03e-adr-gap-check.sh` is a heuristic, non-blocking safety net for this rule: it warns when a session touched a dependency manifest, a schema migration, or a provider config file but added no new file under `docs/development/adrs/`. It never decides whether an ADR is actually warranted — that judgment stays with the triggers above — it only prevents the signal from being silently missed. It warns **once per distinct set of signals** (signature kept as `.adr-gap-warned` in the machine-local state dir): a Stop exit 2 makes Claude Code continue the turn, so a warning nothing in the turn can clear would otherwise repeat after every reply.

**Governed-path reminder.** `scripts/hooks/stop/03h-adr-scope-check.sh` covers the opposite gap: an Accepted ADR may list the paths it governs in an `**Applies to:**` header line (`skills/shared/adr/SKILL.md` § Applies To), and a session that touches one of them without touching the ADR is told once to re-read it (ADR-0039). Add the line when you write an ADR that constrains specific files.

### Learn Trigger Rule

`/devteam:learn` should not be treated as an end-of-session-only command — any point where work is about to leave the current session's context is a finalization signal worth checking. The canonical nudge implementation is `commands/merge.md` § Step 4 (checks `.dev-team-agents/.learn-last-run` against current `HEAD`, asks via `AskUserQuestion`; on Yes it runs the learn flow inline — see that step). The following commands carry the same check at their own closing point — patch all of them together if the mechanism ever changes:

| Command | Finalization point |
|---------|--------------------|
| `/devteam:merge` | Just before merging the working branch into the target, so learn commits ride into it (canonical implementation) |
| `/devteam:pr` | After `gh pr create` succeeds |
| `/devteam:refactor` | Session close, alongside the session-summary step |
| `/devteam:audit` | After the report is written, even on **Report only** |
| `/devteam:sprint` | Sprint close (Step 6), from the integration worktree, before the PR hand-off |

Not every finalization point has a mechanical nudge — some triggers (recurring findings across sessions, a bug that took many iterations to isolate, a first-time integration with an external service) are real signals but have no persistent cross-session store to detect them from today. Do not invent one ad hoc inside a single command; that is a harness-level feature, not a per-command patch.

### Correction Pattern Rule

When the user corrects the same agent behavior **2 or more times in the same session** — pushing back on the same workflow choice, format, or default — that is a standing preference, not a one-off note for that task. Do not just comply silently a second time. Before continuing:

1. State the pattern you noticed in one sentence ("You've asked twice this session not to spawn a worktree — want this to be the default going forward?").
2. Check whether it maps to an existing field in `preferences.json` (see `skills/shared/user-preferences/SKILL.md` § Schema and Defaults) — most behavioral preferences already have one (`worktree_active`, `worktree_commit_action`, `qa_browser`, `language`, etc.).
3. Ask via `AskUserQuestion` whether to persist it. **Never write to `preferences.json` without this confirmation** — a correction scoped to the current task is not consent to change a standing default.
4. If confirmed, update the field and confirm the new value back to the user.

If the correction does not map to any existing field, do not invent a new preferences.json key on the spot — say so, and suggest the user phrase it as an explicit instruction for this session instead.

This rule does not replace the Session Summary Rule above — a corrected preference is still worth a line in **Decisions** if it shaped the session's work, even after being persisted to `preferences.json`.

### Stop Hook (Automated Enforcement)

`install.sh` registers `scripts/hooks/stop.sh` as the `Stop` dispatcher in `.claude/settings.json`, running every sub-script in `scripts/hooks/stop/` in order — including `01-session-summary.sh`, which detects missing session-summary entries and prompts for one. No manual setup is required.

→ See [`CLAUDE-md/hooks.md`](CLAUDE-md/hooks.md) for the Stop and PreToolUse sub-script conventions, the Session Start Banner echo rule, and the full hook files map.

---

<!-- dev-team-agents: commit-rule -->
## Commit Rule

When making a git commit for any task:

1. **Load `skills/shared/conventional-commits/SKILL.md`** before writing the commit message
2. **Defer to the project's own pattern first**: run `git log --oneline -10` and check whether the existing history follows Conventional Commits or a different format (e.g., GitHub-style `[feature]`, plain imperative, Jira ticket prefix). If a project-specific pattern is clearly in use, follow it instead.
3. **Never include Claude attribution**: no `Co-Authored-By: Claude`, no `🤖 Generated with Claude Code`, no AI tooling references in commit messages, PR titles, or PR bodies.
4. **Show the Work Summary Table** from the loaded skill's § Work Summary Table before presenting the commit plan — whether the commit is planned or executed directly.

---

## Push & CI Monitoring Rule

Before any push or merge the user asks for — by command or in plain language — run the **Dirty-Tree Pre-flight** (`skills/shared/git-workflow/SKILL.md`): uncommitted changes go through the `/devteam:commit` flow automatically, then the push or merge runs.

When the user **explicitly asks to push** (a commit alone does not count) — including via `/devteam:push` — and the GitHub CLI is configured (`gh auth status` succeeds):

1. **Load `skills/shared/github-actions/SKILL.md`** and follow it.
2. If the repo has workflow files (`.github/workflows/*`, cached in `preferences.json` as `ci_cd_detected`), **ask the user first** with a dynamic quiz (`AskUserQuestion`): watch CI and auto-fix (recommended), push only, or other. Only proceed to watching if they opt in.
3. If watching, watch the triggered run and, on failure, run the capped **diagnose → fix → re-push** loop (max 3 attempts), reporting a **one-line summary** to the user each cycle.
4. Stop and hand back to the user when the run is green, the 3-attempt cap is reached, or the failure is not auto-fixable (missing secret, infra, required approval). Never disable/skip a workflow or weaken a test to force green.

If `gh` is not configured or there are no workflow files, push normally and skip both the quiz and the monitoring loop. The same quiz gates the push that happens when opening a PR via `/devteam:pr`.

---

## Orphan Skill Self-Check Rule

**After any session where files in `agents/` or `skills/` were created or modified**, run:

```bash
bash helpers/orphan-skill-scan.sh
```

Read the output and act on it before considering the task done:

- **AUTO-FIXED** lines: a broken skill path was **repaired in place** — the scanner located the skill unambiguously by basename and repointed the reference at its new location. Nothing is deleted. Verify the new path is the one you intended (a move between categories is the usual cause).
- **ACTION REQUIRED — Broken references that could not be resolved**: the scanner could not find a matching skill by basename, so it left the reference alone and reported it. Fix or remove the reference yourself.
- **ACTION REQUIRED — Skills with no agent reference**: a skill has no agent reference. Add a load reference in the suggested agent file, following that agent's existing skill-loading pattern (full path or backtick name form, whichever is already used).
- **ACTION REQUIRED — Reference files no skill points to**: a `*.md` under a skill's `references/` or `sections/` is reachable from nowhere. Add a pointer from the owning `SKILL.md` (or a sibling reference), or fold the content into the file that owns the topic.

> The scanner **never deletes**. Its earlier auto-fix ran `sed "/$ref/d"`, which removed the whole line containing the broken reference — on a routing-table row that took the detection signals with it, silently, on every Stop. Do not reintroduce a line-deleting fix.

User-invocable skills (registered in the "User-Invocable Skills" table above) are excluded from this check — they are triggered by humans, not loaded by agents.

The `Stop` hook (`.claude/settings.json`) runs `orphan-skill-scan.sh --quiet` automatically at the end of every session as a safety net.

---

## Setup Trigger

When the user writes any prompt matching the intent of setting up the project with dev-team-agents — such as:

- "Help me set up this project with dev-team-agents"
- "Configure dev-team-agents for this project"
- "Set up the agent team for this project"
- "Initialize dev-team-agents here"

**Immediately invoke the `setup-assistant` agent.** Do not ask clarifying questions first, do not run any commands, do not read files yourself — hand off directly to `setup-assistant`, which is designed to gather all context and drive the full setup flow.

`/devteam:setup` (`commands/setup.md`) is the explicit slash-command entry point for the same flow: it detects `FIRST_RUN` vs `REFRESH` from the presence of `docs/project.md`, reports the mode, and spawns `setup-assistant` with that mode as context.

---

## Coexistence Rule (Core Principle)

`dev-team-agents` is the base layer. Any rule in the target project's CLAUDE.md, README.md, AGENTS.md, or `.agents/` always takes precedence over these base standards. Agents must load and respect project context before acting on any task. This principle must be reinforced in every agent and command.

<!-- dev-team-agents: pre-compact-auto-summary -->
# Pre-compact Session Checkpoint
Whenever this session is compacted, include one concise, marked checkpoint in the native compact
summary before context is discarded. Write it in English using exactly these headings:

```markdown
<!-- devteam-session-checkpoint -->
Objective: ...
Stopped at: ...
Files involved: ...
What changed: ...
Failures and why: ...
Next step: ...
<!-- /devteam-session-checkpoint -->
```

Use only facts from the current conversation. Put decisions that affect later work under `What
changed`. Write `Not recorded` for a fact that is unavailable; never infer a failure cause, copy a
full transcript or command output, or include credentials, tokens or secret-looking values. This
checkpoint is compact context, not a request to write project files during compaction.

<!-- devteam:plugin context-mode -->
# Context Mode

Context Mode runs as this project's managed MCP server and maintains its local index in the project. Use its MCP tools when they improve retrieval or reduce repeated source reading. This plugin does not intercept tools or claim cross-session continuity.
<!-- /devteam:plugin context-mode -->

<!-- devteam:plugin rtk -->
# RTK

RTK runs only through this project's plugin hook. It may shorten Bash command output before the agent sees it. Use the plugin status to confirm availability and disable the plugin to stop rewriting immediately. This integration does not run RTK's global setup, proxy, pipelines, or Pro features.
<!-- /devteam:plugin rtk -->
