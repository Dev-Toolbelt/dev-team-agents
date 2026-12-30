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

**Exception:** the entries, effects, guides and prompts under `skills/design/visual-reference-library/` (including `efeitos/`) and the tools in `helpers/efeitos/` are in Brazilian Portuguese, with titles and authors as the source shows them; the folder's `SKILL.md`, plans, commits and any agent, skill or command that uses them stay in English (ADR-0138).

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
| **Done** | Only after the review returned and its fixes landed — wrap-up and the session-summary entry come after it. The close carries a table built from returned reports and `review-result` markers: reviewer · findings · applied · left open. Zero findings is a valid result |

Commits and pushes still happen only when the user asks.

---

## Authoring Standards

- **Path budget:** every repo-relative path under the shipped trees (`versions.INSTALLED_ENTRIES`) stays within 120 characters, enforced by `tests/test_shipped_path_budget.py`, because the Windows store prefix plus the path must stay under MAX_PATH (260). Rationale: `docs/wiki/windows/python-tarfile-hits-max-path.md`

- **Authoring rules live in [`CLAUDE-md/authoring-standards.md`](CLAUDE-md/authoring-standards.md).** Load that file in full when the task edits `agents/`, `skills/`, `commands/`, `templates/` or `scripts/` — it owns the Agents, Skills, Templates and Scripts standards, the Quiz-first Rule, the Contradiction Guard, the Canonical Rule Homes table and Token Efficiency. Never restate those rules here, in an agent, a command or a skill.

### Skills (`skills/**/*.md`)

→ See [`CLAUDE-md/authoring-standards.md`](CLAUDE-md/authoring-standards.md) for the authoring rules kept out of this always-loaded file.

#### User-Invocable Skills

Skills that users trigger directly via slash command must be registered here. Table rows and rationale: [`CLAUDE-md/skill-registry.md`](CLAUDE-md/skill-registry.md).

| Skill | Path | Trigger |
|-------|------|---------|
| `skill-creator` | `skills/skill-creator/SKILL.md` | `/skill-creator` or "create/update a skill" |
| `agent-creator` | `.claude/skills/agent-creator/SKILL.md` — contributor-only, stripped from the package | `/agent-creator` or "create/update an agent" |
| `repo-release-prep` | `.claude/skills/repo-release-prep/SKILL.md` — contributor-only; named apart from the shipped `release-prep` | `/repo-release-prep` |
| `design-reference` | `.claude/skills/design-reference/SKILL.md` — contributor-only, stripped from the package | `/design-reference <references>` |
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

## User Preferences

→ See [`CLAUDE-md/preferences.md`](CLAUDE-md/preferences.md) for the preferences.json schema, language rules, and migration notes.

**`scripts/lib/preferences-defaults.json` is the single source of truth for the default schema.** Every mirror changes in the same commit; the mirror table is in [`CLAUDE-md/preferences-mirrors.md`](CLAUDE-md/preferences-mirrors.md). Defaults apply only to a file that does not exist. `telemetry`, `auto_update` and `branch_overlap_active` are `CONSENT_KEYS`: they are backfilled as `false` into a pre-existing file. `credentials.local.json` is never overwritten (ADR-0077). Credential references are portable; credential values are machine-local (ADR-0010).

### Machine-Local Records

`scripts/lib/devteam/paths.py:MACHINE_LOCAL_RECORDS` is the single source of truth for what a project's state belongs in the machine-local subtree. When adding a machine-local record, add its **basename** to that tuple and update every mirror in the same commit. When a review finds a record that should be machine-local but is not listed, add it the same way. `credentials.local.json` is machine-local by classification but lives in the project tree, never in the store. The full set, the mirror table and the `global-plugin-settings/` and `sprint-orchestrations/` rules are in [`CLAUDE-md/machine-local-records.md`](CLAUDE-md/machine-local-records.md).

---

## Notification System

→ See [`CLAUDE-md/notifications.md`](CLAUDE-md/notifications.md) for format, types, channels, native sounds, suppression, and context window estimation.

---

## User Data Directory

→ See [`CLAUDE-md/user-data.md`](CLAUDE-md/user-data.md) for directory structure, file purposes, gitignore rules, and package exclusions.

---

## Versioning

→ See [`CLAUDE-md/versioning.md`](CLAUDE-md/versioning.md) for the semantic versioning policy, including pre-release names for builds ahead of a release (`2.49.0-dev.1`, never an invented patch), the desktop app's own version line in `app/package.json`, and the signed `app-v*` metadata boundary for application updates.

The desktop app's integrated updater keeps its machine-local `automaticUpdates` opt-in separate from project `auto_update`. Signed release manifests and build-injected trust keys are required; unsigned or source builds **fail closed**. Contract: [`docs/development/integrated-updater-contract.md`](docs/development/integrated-updater-contract.md). Details: [`CLAUDE-md/integrated-updater.md`](CLAUDE-md/integrated-updater.md).

---

## Plugins

Plugins are optional, manifest-declared integrations (`plugins/<name>/plugin.json`). Installation stays separate from enablement and configuration. A plugin's MCP server and instruction block are written only by `scripts/lib/devteam/plugin_mcp.py` and `scripts/lib/devteam/plugin_instructions.py`: **never add per-provider MCP wiring to an installer** (ADR-0075). Details: [`CLAUDE-md/plugins.md`](CLAUDE-md/plugins.md).

---

## v3 — Global Store, Project Bind and the `devteam` CLI

One installation per machine, many bound projects. Durable state lives in the data store; `data/` is split by what a record says (ADR-0013), and credential **values** never leave the machine that set them (ADR-0010). Every store mutation is locked and written atomically. The No-Destruction Rule governs user state. The CLI `--json` output is the desktop app's public API (ADR-0011), so an output shape change is breaking. Store layout, bind modes, the accounts gate and the cost-metrics contract are in [`CLAUDE-md/v3-store.md`](CLAUDE-md/v3-store.md).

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

**At the end of any session where files were created or modified**, record it with `devteam memory add` (JSON on stdin: `title` required, plus `done`, `decisions`, `next`, optional `agent`). The CLI adds the date and branch; the `Stop` hook adds the session anchor. Fallback: edit the file at `.dev-team-agents/memory-dir` per `skills/shared/project-context/references/session-summary-write-rules.md`. Entry format:

```
## YYYY-MM-DD HH:MM:SS | [brief task title]
**Done**: what was implemented or changed

**Decisions**: key choices made and why

**Next**: what remains or is recommended next

---
```

- One entry per session per task, always in English. Multi-agent sessions **append** their own sub-heading and never overwrite. Rotation runs on the next write through the memory module; on the fallback path trim past the cap by hand per `skills/shared/project-context/references/session-summary-write-rules.md`.
- The interactive compaction checkpoint, the `Stop` hook behaviour, the push finalization signal and the multi-agent format are in [`CLAUDE-md/agent-memory.md`](CLAUDE-md/agent-memory.md).

### ADR Trigger Rule

Write an ADR when a decision is hard to reverse or settles a real trade-off, and its reasoning is not obvious from the result. The full threshold is `skills/shared/adr/SKILL.md` § When to Write an ADR.

**Create an ADR by running:**

```bash
bash .dev-team-agents/scripts/new-adr.sh "title of the decision"
```

The script prints existing ADR titles and auto-numbers the file — see `skills/shared/adr/SKILL.md` § Check Before Creating before running it, so a decision doesn't get a second, duplicate ADR. Fill in the generated template and change the status from `Proposed` to `Accepted`.

**Gap detection** (`03e-adr-gap-check.sh`) and the **governed-path reminder** (`03h-adr-scope-check.sh`, ADR-0039) are heuristic hooks; the decision stays with the triggers above. See [`CLAUDE-md/agent-memory.md`](CLAUDE-md/agent-memory.md).

### Learn Trigger Rule

Any point where work is about to leave the session's context is a finalization signal for `/devteam:learn`. The mechanical nudge lives in `commands/merge.md` § Step 4 and is repeated at the closing point of `pr`, `refactor`, `audit` and `sprint`; patch them together. Do not invent a per-command nudge ad hoc. Table: [`CLAUDE-md/agent-memory.md`](CLAUDE-md/agent-memory.md).

### Correction Pattern Rule

When the user corrects the same agent behavior **2 or more times in the same session**, state the pattern in one sentence, check for an existing `preferences.json` field, and ask via `AskUserQuestion` before persisting anything. **Never write `preferences.json` without that confirmation.** Steps: [`CLAUDE-md/agent-memory.md`](CLAUDE-md/agent-memory.md).

### Codex Autopilot verification

For changes to Autopilot consent, test prompt submission, the asynchronous question acknowledgment and the shell claim together. Follow `skills/shared/autopilot/SKILL.md` § Codex Desktop for local recovery. Report dispatcher tests and live Desktop checkpoints separately.

### Stop Hook (Automated Enforcement)

`install.sh` registers `scripts/hooks/stop.sh` as the `Stop` dispatcher, which runs every sub-script in `scripts/hooks/stop/`. Conventions: [`CLAUDE-md/hooks.md`](CLAUDE-md/hooks.md).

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

Before any push or merge the user asks for, run the Dirty-Tree Pre-flight (`skills/shared/git-workflow/SKILL.md`). When the user explicitly asks to push and `gh` is configured, load `skills/shared/github-actions/SKILL.md`. If the repo has workflow files, ask first via `AskUserQuestion` whether to watch CI and auto-fix. The fix loop is capped at **3** diagnose → fix → re-push attempts. **Never disable or skip a workflow, and never weaken a test to force green.** Full procedure, and the local macOS gate that runs before a push to `main` or a release tag: [`CLAUDE-md/push-and-ci.md`](CLAUDE-md/push-and-ci.md).

---

## Orphan Skill Self-Check Rule

After any session that creates or modifies files in `agents/` or `skills/`, run `bash helpers/orphan-skill-scan.sh` and resolve every ACTION REQUIRED line before the task is done. The scanner **never deletes**, and a line-deleting fix must not be reintroduced. Status meanings and the Stop-hook safety net: [`CLAUDE-md/orphan-skill-scan.md`](CLAUDE-md/orphan-skill-scan.md).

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
When this session is compacted, include one concise checkpoint in the native compact summary, in English, with exactly these markers and headings:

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

Use only facts from this conversation and write `Not recorded` for unavailable ones; never infer a failure cause. Decisions that affect later work go under `What changed`. No full transcripts or command output, no credentials, tokens or secret-looking values. This is not a request to write project files during compaction.

<!-- devteam:plugin context-mode -->
# Context Mode

This project has the Context Mode MCP server and its local index. Use its tools when they improve retrieval or save re-reading sources. It does not intercept tools or provide cross-session continuity.
<!-- /devteam:plugin context-mode -->

<!-- devteam:plugin rtk -->
# RTK

This project's RTK hook may shorten Bash output before you see it; it runs no global setup, proxy, pipelines or Pro features. Plugin status shows availability, and disabling the plugin stops rewriting immediately.
<!-- /devteam:plugin rtk -->
