<!--
Reference data for setup-health-check fix-patterns.md § Auto-fix for a stale routing section.
Every line the `## dev-team-agents` block carried while its marker was
`devteam:routing v8`, with its `[placeholder]` values: the last v8 block, then
the earlier wording of the lines that changed without a marker bump. A line of a project's
section counts as unedited only when it appears here verbatim (a filled placeholder value
excepted). Not a template — never copy this into a project.
-->

```markdown
## dev-team-agents
<!-- devteam:routing v8 -->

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

**MANDATORY** (unless opted out, and skipping `INACTIVE_AGENTS`): spawn the agent whose scope matches for every implementation task — never write code in the main context. Independent scopes run in parallel. Each agent's description holds its full scope; the triggers below are the short form. On a layout-shaped task, ask the `interaction-patterns` skill § Layout Preview Gate first.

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

Earlier wording of v8 lines:

```markdown
A request to work autonomously, overnight or without being asked starts nothing by itself: ask question 6 of `autopilot` skill § Next-step Questions. Only the user's typed command or a chosen `Autopilot…` option arms a run (§ When It Applies).
```
