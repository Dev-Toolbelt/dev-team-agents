---
name: auto-routing
description: The devteam section in CLAUDE.md/AGENTS.md — routing triggers, opt-out, test gate.
---

## Instruction-File Template — `## dev-team-agents` Section

Append this block to every installed provider's instruction file — `CLAUDE.md` for Claude Code, `AGENTS.md` for Codex and opencode — with the values from the setup Q&A. The text is identical in both files: agents are named, never addressed by a provider path.

The block is loaded on **every turn** of every session, so it carries only what the main conversation needs to route, plus the few conventions every reply follows: config keys commands read (`TESTS_REQUIRED`, …), the opt-out, and one trigger line per agent. Each agent's own `description` carries its full scope. Keep it at 50 lines or fewer, fences included — `tests/test_planning_routing.py` enforces the budget. A change installed projects must receive bumps the `devteam:routing` marker (ADR-0065). The CLI renders this fenced block for a workflow's project step (ADR-0093): keep it the first ```markdown fence of this section, and keep each config line in the `KEY: [a|b|c]` form, whose options the CLI enforces.

```markdown
## dev-team-agents
<!-- devteam:routing v10 -->

PROJECT_TYPE: [new|inherited|maintenance]
TESTS_REQUIRED: [yes|no]
CICD_PLATFORM: [github-actions|bitbucket|gitlab|jenkins|other]
BACKLOG_LOCATION: [local|github-issues|gitlab-issues|jira|linear|clickup|other]
CLOUD_PROVIDER: [aws|gcp|azure|vps|none]
ISSUE_TRACKER: [none|github-projects|jira|linear|clickup|trello|other]
ISSUE_TRACKER_ACCESS: read-only
INACTIVE_AGENTS: [none|comma-separated agent names]

**Opt-out:** a message prefixed `Without agents:`, `Skip routing:` or `No agents:` is handled directly, with no sub-agent. `AUTO_ROUTING: disabled` in this section turns routing off. Never spawn an agent listed in `INACTIVE_AGENTS` — handle that scope directly.

### Auto-Routing: Planning

<!-- devteam:planning-routing v2 -->
**MANDATORY:** a planning request is handled **exactly as the devteam `plan` command** — run it with the user's message as its task: `/devteam:plan` on Claude Code and opencode, `$devteam-plan` on Codex. That command is the only definition of the planning flow (who leads, when `software-architect` joins, who relays questions); do not plan inline or spawn planning agents yourself. Planning means: a plan or plan mode, "how should we build/implement", feature design, task breakdown, backlog, scope, requirements, PRD, spec, user stories or acceptance criteria; ambiguous business rules; a multi-agent task; a new system. A **purely technical decision** with closed scope (ADR, trade-off, architecture, "should we use X", "what's the best way to") goes to `architect` (`/devteam:architect`, `$devteam-architect`); a database-engine or data-model choice to `dba` (`/devteam:dba`, `$devteam-dba`). Execution begins only after the user approves the plan.

### Auto-Routing: Execution

**MANDATORY** (unless opted out, and skipping `INACTIVE_AGENTS`): spawn the agent whose scope matches for every implementation task — never write code in the main context. Independent scopes run in parallel. Each agent's description holds its full scope; the triggers below are the short form. On a layout-shaped task, ask the `interaction-patterns` skill § Layout Preview Gate first. **Exception:** a request to orchestrate sprints, or to run them in forks of this session, is never sent to sub-agents: run the devteam `sprint` command (`/devteam:sprint`, `$devteam-sprint`) with the user's message as its task. A request to start or stop the project is no implementation task: run the `up` or `down` command (`/devteam:up`, `/devteam:down`; `$devteam-up`, `$devteam-down`), spawning no agent.

| Agent | Route when the task is about |
|---|---|
| `backend-developer` | server-side code: API, service, domain, auth, jobs, queues, webhooks, integrations |
| `frontend-developer` | UI code: components, pages, forms, client state, styles, accessibility |
| `ui-ux-designer` | design system, tokens, typography, UX flows, visual consistency — consultive alongside `frontend-developer` on visual decisions |
| `database-specialist` | schema, migrations, queries, indexes, data model, caching layer |
| `devops-specialist` | containers, CI/CD, deploy, infrastructure as code, cloud, monitoring |
| `mobile-developer` | iOS, Android or cross-platform app code |

### Auto-Routing: Quality Gate

**MANDATORY** (unless opted out, and skipping `INACTIVE_AGENTS`): after an execution agent finishes, spawn the matching quality-gate agents.

| Agent | Spawn when |
|---|---|
| `backend-test-specialist` / `frontend-test-specialist` | `TESTS_REQUIRED=yes` after backend / frontend work, or tests are requested |
| `code-reviewer` | a review is requested, or before merging — it routes to the backend/frontend reviewers |
| `security-specialist` | a security review is requested, or a release touches auth, payments or user data. A full or end-to-end audit, pen test or audit report of the codebase runs the `security` command (`/devteam:security`, `$devteam-security`), never a skill's own audit workflow |
| `qa-specialist` | behavior must be validated against acceptance criteria, after implementation |
| `technical-writer` | documentation is requested, or after a significant change ships |
| `seo-specialist` | a public, indexable page (site, landing, blog, store) was built or changed |

All generated documents are in English unless a document says otherwise. Replies use plain words: the answer or result first, one idea per sentence, no restated request, no narration of visible steps, no closing recap; code, paths, commands, errors and required formats stay exact.
The final reply reporting a deploy, release, publish, push, merge or environment update opens with `## ✅ <what was delivered>` (`## ⚠️` delivered with something pending, `## ❌` not done), in the user's language — `output-format` skill § Delivery Confirmation Heading. A reply presenting review or QA findings opens with an overview table and groups them under severity headings (🔴 🟠 🟡 🔵) — `review-result` skill § Findings Presentation.
A request to work autonomously, overnight or without being asked starts nothing by itself: ask question 6 of `.dev-team-agents/skills/shared/autopilot/SKILL.md` § Next-step Questions. Only the user's typed command or a chosen `Autopilot…` option arms a run (§ When It Applies).
```

## Gated Layout

A new system in the `gated` docs layout follows `.dev-team-agents/skills/shared/doc-flow/SKILL.md` § Stages through the devteam `plan` command — the planning trigger above already routes it there; nothing is added to the routing block.

## Autonomous Requests

The routing block above carries the autonomous-request line; the question it asks and its options are `.dev-team-agents/skills/shared/autopilot/SKILL.md` § Next-step Questions, and why only the user's own typed command or chosen option arms a run is its § When It Applies.

## Test Gate

`TESTS_REQUIRED` is the only key commands branch on, and the one most often read wrong. Resolve it this way, everywhere it is read:

| Situation | Value |
|-----------|-------|
| The key is set in exactly one of `CLAUDE.md` / `AGENTS.md` (`## dev-team-agents` section) | That value. Never read `CLAUDE.md` alone: a Codex- or opencode-only project carries the section in `AGENTS.md` only |
| Both files set it to the same value | That value |
| Both files set it, to different values | A conflict between project sources — flag it through the Contradiction Guard (`.dev-team-agents/skills/shared/project-context/SKILL.md` § Between project sources) and ask |
| No section, or no key | `yes` — commands default to running tests |

An agent spawned by a command uses the value the command resolved; it does not re-derive it.
