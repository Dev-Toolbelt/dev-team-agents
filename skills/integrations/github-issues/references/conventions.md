# GitHub Issues — Conventions

Formats for everything the workflow writes to GitHub, and one worked example from scope to sprint close. Load it before writing an issue, milestone, label, branch, commit, PR or comment. Commands: `operations.md`.

## Labels

The fixed set, also in `assets/labels.json`. Colors are hex without `#`. No size, estimate or points label, ever.

| Label | Color | Description | When used |
|---|---|---|---|
| `type:feature` | `1D76DB` | New user-facing capability | Task whose sprint `**Type**` is Feature |
| `type:bug` | `D73A4A` | Something works differently than specified | Every bug issue; task whose `**Type**` is Fix |
| `type:chore` | `C5DEF5` | Maintenance with no user-facing change | Task whose `**Type**` is Chore: dependencies, config, refactor |
| `type:spike` | `D4C5F9` | Time-boxed investigation that ends in a decision | Task whose `**Type**` is Spike |
| `type:docs` | `0075CA` | Documentation only | Task that changes only docs |
| `type:epic` | `5319E7` | Groups the tasks of one epic as sub-issues | Every epic issue |
| `area:backend` | `C2E0C6` | Server-side code: API, services, jobs | Task for `backend-developer` |
| `area:frontend` | `C2E0C6` | UI code: pages, components, client state | Task for `frontend-developer` |
| `area:mobile` | `C2E0C6` | iOS, Android or cross-platform app code | Task for `mobile-developer` |
| `area:database` | `C2E0C6` | Schema, migrations, queries, indexes | Task for `database-specialist` |
| `area:devops` | `C2E0C6` | CI/CD, containers, infrastructure, deploy | Task for `devops-specialist` |
| `area:design` | `C2E0C6` | Design system, UX flows, visual specs | Task for `ui-ux-designer` |
| `area:security` | `C2E0C6` | Security fix or hardening | Security finding in a private repository; security task |
| `area:docs` | `C2E0C6` | Documentation, runbooks, changelogs | Task for `technical-writer` |
| `priority:high` | `B60205` | Do first: blocks users or other work | Bug S1 or S2; task the user marked urgent |
| `priority:medium` | `FBCA04` | Normal order | Bug S3 |
| `priority:low` | `0E8A16` | When time allows | Bug S4 |
| `status:blocked` | `D93F0B` | Waiting on another issue or an outside party | Set with the Blocked comment, removed when unblocked |
| `needs-triage` | `EDEDED` | Not yet labeled by type, area and priority | Set by the task and bug forms; removed by whoever triages |

- One `type:*` per issue. One or more `area:*` on a task (a full-stack task carries both `area:backend` and `area:frontend`); none on an epic.
- `priority:*` only when known: from the bug's severity or from the user. Never guessed.
- A full-stack sprint task splits into one issue per area when the sprint file splits it; otherwise one issue with two area labels.

## Issue Formats

Agent-written bodies use the same `### <Label>` headings an issue form produces, so issues from the CLI and from the browser read the same. The footer line is the identity marker (`SKILL.md` § Field mapping); a horizontal rule `---` sits above it. Doc links use the default branch: `https://github.com/<owner>/<repo>/blob/<default-branch>/<path>`.

### Task

Title: the task name from the sprint file, imperative, no prefix, no task ID. `Add CSV export endpoint for cost reports`.

```markdown
### Summary

<the task's Description from the sprint file, technical enough to start>

### Spec

[docs/specs/<feature>.md](https://github.com/<owner>/<repo>/blob/<default-branch>/docs/specs/<feature>.md)

### Covers scenarios

S1, S2

### Area

backend

### Depends on

#121

---
devteam: <scope-slug> · sprint-<n> · TASK-NNN
```

- **Spec** `none`: replace **Covers scenarios** with **Acceptance criteria**, copied from the sprint file as `- [ ]` lines. A task with a spec never gets acceptance criteria: its criteria are the linked scenarios.
- **Depends on**: issue numbers when the other task already has an issue, otherwise its `TASK-NNN`; `none` when empty.
- Labels: `type:*` from `**Type**`, `area:*` from `**Agent**`. Milestone: the sprint's.

### Epic

Title: `[Epic] <epic name from the epics doc>`. `[Epic] Cost report export`. No milestone: an epic can span sprints.

```markdown
### Goal

<one or two sentences: what the user can do when every child task is done>

### Spec links

- Scope overview: [docs/backlog/overview-<scope-slug>.md](https://github.com/<owner>/<repo>/blob/<default-branch>/docs/backlog/overview-<scope-slug>.md)
- Epics: [docs/backlog/epics-<scope-slug>.md](https://github.com/<owner>/<repo>/blob/<default-branch>/docs/backlog/epics-<scope-slug>.md)
- Spec: [docs/specs/<feature>.md](https://github.com/<owner>/<repo>/blob/<default-branch>/docs/specs/<feature>.md)

### Out of scope

- <what this epic does not deliver>

### Child tasks

Tracked as sub-issues.

---
devteam: <scope-slug> · epic-<k>
```

When the sub-issues API refuses, **Child tasks** holds a task list instead, one line per task: `- [ ] #121`.

### Bug

Title: what is wrong, as observed. `CSV export writes a header row for an empty report`. No `[Bug]` prefix: the `type:bug` label says it.

````markdown
Part of #123

### Summary

<one or two sentences>

### Steps to reproduce

1. <step>
2. <step>

### Expected behavior

<what the spec or the user expects; cite the scenario: spec:<feature>#S4>

### Actual behavior

<what happens>

### Environment

<local / staging / production, browser or OS, app version or commit>

### Severity

S2 — major (core flow broken, no workaround)

### Evidence

```shell
<log lines, request and response, stack trace; secrets and personal data removed>
```

---
devteam: bug · parent #123 · spec:<feature>#S4
````

- `Part of #N` is the first line only when the sub-issue link was refused.
- Footer parts after `devteam: bug` appear only when they apply.
- Labels: `type:bug` + the severity's priority.
- A security-relevant bug, found by QA, `/devteam:fix` or an audit, never uses this format: § Security Findings.

| Severity | Meaning | Label |
|---|---|---|
| S1 — critical | Outage or data loss | `priority:high` |
| S2 — major | A core flow is broken and there is no workaround | `priority:high` |
| S3 — minor | Broken, with a workaround | `priority:medium` |
| S4 — trivial | Cosmetic or wording | `priority:low` |

### Security Findings

| Repository | What is written |
|---|---|
| `PUBLIC` or `INTERNAL` | A draft security advisory (`operations.md` § Security Advisory Draft). When that is refused or declined, the finding stays in the local security report, the user is told to file the advisory or enable private vulnerability reporting, and a minimal issue is offered: title `Security issue`, labels `type:bug` + `area:security`, body below. Never the vulnerable path, payload, endpoint or steps |
| `PRIVATE` | A bug issue as above, with `area:security`. No payload or exploit steps: they stay in the local security report, which the issue links. Evidence redacted of secrets and personal data |

Every later event on an issue created for a finding in a `PUBLIC` or `INTERNAL` repository writes as little as the issue itself:

| Item | Rule |
|---|---|
| Start comment | `**Started**` and `**Branch**` only, no `**Plan**` bullets |
| Hand-off, Review and QA comments | None |
| Branch | `fix/<n>-security-fix`, never a description of the flaw |
| PR body | Only the link line (`Closes #N` or `Refs #N`) |
| Where the fix is written | Point the user at the advisory's temporary private fork, which they create from the draft advisory in the GitHub UI (once they filed it, when the draft was refused or declined). Nothing about the flaw reaches a public branch before the advisory is published |

Minimal issue body. It never says an advisory or a private report exists:

```markdown
### Summary

A security issue was found. Its details are withheld from this issue.

---
devteam: bug
```

## Milestones

| Field | Format | Example |
|---|---|---|
| Title | `<scope-slug> · Sprint <n>` (middle dot U+00B7 with one space each side) | `cost-reports · Sprint 1` |
| Description | Two lines: `Goal: <sprint goal>` and `Sprint file: <path relative to the repository root>` | see below |
| Due date | Only when the user stated a deadline; never derived from estimates | `2027-01-29T23:59:59Z` |

```text
Goal: Finance can download any cost report as a CSV file.
Sprint file: docs/backlog/sprints/cost-reports-sprint-1.md
```

## Branches, Commits and Pull Requests

| Item | Format | Example |
|---|---|---|
| Task branch | `{type}/{number}-{short-description}`, lowercase, validated per the protocol's § Conventions | `feat/121-export-costs-csv` |
| Bug branch | `fix/{number}-{short-description}` | `fix/130-prevent-empty-csv-header` |
| Security-finding branch (`PUBLIC` or `INTERNAL`) | `fix/{number}-security-fix` (§ Security Findings) | `fix/131-security-fix` |
| Sprint integration branch | Unchanged: `sprint/<scope-slug>-<n>` | `sprint/cost-reports-1` |
| Commit subject | Conventional Commits | `feat(reports): add CSV export endpoint` |
| Commit footer | `Refs #N`, one line per issue, after a blank line | `Refs #121` |
| PR title | Conventional Commits | `feat(reports): export cost report as CSV` |
| PR body | `Closes #N` per completed issue, `Refs #N` per partial one, under **Linked issues** | see below |

`{type}` is the Conventional Commits type: `feat`, `fix`, `docs`, `chore`, `refactor`, `perf`, `test`, `build`, `ci`. Mapping from the sprint `**Type**`: Feature → `feat`, Fix → `fix`, Chore → `chore` (or `refactor`, `build`, `ci` when more precise), Spike → `chore`, docs-only → `docs`.

Commit:

```text
feat(reports): add CSV export endpoint

Stream rows so large reports do not load into memory.

Refs #121
```

PR body, filled from `assets/pull_request_template.md`:

```markdown
## Summary

Finance can download any cost report as a CSV file from the report page.

## Linked issues

Closes #121
Closes #122
Closes #123

## Changes

- `GET /reports/{id}/export.csv` streams the report as CSV
- Export CSV button on the cost report page
- Empty reports export headers only

## How to test

1. Open a cost report with at least one line and select **Export CSV**.
2. Open the file in a spreadsheet: one row per cost line, totals match the page.
3. Repeat with an empty report: the file has the header row only.

## Screenshots

<before and after of the report page toolbar>

## Checklist

- [x] Definition of Done met
- [x] Tests added or updated
- [x] Docs updated for changed behavior
- [x] No secrets, credentials or personal data in the diff
```

`Closes` acts only when the PR merges into the default branch. A PR into `sprint/<scope-slug>-<n>` uses `Refs #N`.

## Comment Formats

The fields of each comment are set by `.dev-team-agents/skills/shared/tracker-protocol/SKILL.md` § Conventions; this section is their GitHub rendering. Plain Markdown, bold field names, one field per line, no greeting or sign-off. Times are UTC in comments; the sprint file keeps local time.

### Start

Posted when work on the task begins; the command stamps local `Started` and flips `[~]` in the same step.

```markdown
**Started**: 2026-12-15 14:20 UTC
**Branch**: `feat/121-export-costs-csv`
**Plan**:
- Add the export endpoint and a streaming CSV serializer
- Cover S1 and S2 with integration tests
```

One to three plan bullets, none on a security-finding issue in a `PUBLIC` or `INTERNAL` repository (§ Security Findings). `**Branch**` is the branch the command decided before the spawn and passed as `BRANCH`. The `**Started**:` prefix at the start of the body is what reconciliation looks for: keep it first.

### Progress and Hand-off

At a stop point (session end with work left), or after `/devteam:pr` with the PR line first.

```markdown
**PR**: https://github.com/acme/billing/pull/131
**Done**: Export endpoint streams the report as CSV; S1 and S2 pass.
**Decisions**: Semicolon separator kept out: the spec fixes comma (S2).
**Blockers**: none
**Next**: Review of #131.
```

Omit **Decisions** and **Blockers** when there are none; omit **PR** outside the hand-off.

### Blocked and Unblocked

Posted with the `status:blocked` label, and when removing it.

```markdown
**Blocked by**: #118
**Why**: The export needs the currency column that #118 adds.
```

```markdown
**Unblocked**: #118 is closed.
```

An outside blocker names the party and what is awaited: `**Blocked by**: finance team, CSV column order sign-off`.

### Review Outcome

After `/devteam:review`, on each linked issue. The PR comment itself follows `.dev-team-agents/skills/shared/pr-review/SKILL.md` § PR Comment Gate.

```markdown
**Review**: CHANGES REQUESTED
**Findings**: 3 (1 BLOCKING, 2 SUGGESTION)
**PR**: https://github.com/acme/billing/pull/131
```

### QA Verdict

After `/devteam:qa`, on the task issue.

```markdown
**QA**: FAIL
**Scenarios checked**: S1, S2, S3, S4
**Bugs opened**: #130
```

On PASS, **Bugs opened** is `none`.

## Status Walkthrough

The mapping lives in `SKILL.md` § Status mapping. How one issue moves through it, with what each step writes:

| Step | Issue | Local task block |
|---|---|---|
| Planned | Open, milestone set, no comment | `[ ] Pending`, `**Issue**: #121` |
| Started | Start comment, assignee if agreed | `[~] In progress`, `Started` stamped |
| PR open | Linked by `Closes #121` | `[~] In progress` |
| PR merged | Closed by GitHub, `COMPLETED` | `[x] Done`, `Finished` from `closedAt` |
| Blocked at any point | `status:blocked` + Blocked comment | `[~] In progress (blocked: see #121)` |
| Cancelled on request | Closed as not planned, with a comment | `[x] Done (cancelled: out of scope)` |

## Worked Example: Export Cost Report as CSV

Project `acme/billing`, default branch `main`, `BACKLOG_LOCATION: github-issues`, no board.

### 1. Scope and docs

`/devteam:plan "Finance wants to export cost reports as CSV"`. product-analyst writes:

- `docs/backlog/overview-cost-reports.md`
- `docs/backlog/epics-cost-reports.md` with `## Epic 1 — Cost report export`
- `docs/specs/cost-report-csv-export.md` with scenarios S1–S4
- `docs/backlog/sprints/cost-reports-sprint-1.md` with TASK-001, TASK-002, TASK-003

### 2. One batch confirmation

Pre-flight passes (`WRITE`, `PRIVATE`, signed in as the user). No marker hits, no milestone with that title. Missing labels: none. The agent shows:

| # | Kind | Title | Labels | Milestone | Parent |
|---|---|---|---|---|---|
| 1 | Milestone | `cost-reports · Sprint 1` | — | — | — |
| 2 | Epic | `[Epic] Cost report export` | `type:epic` | — | — |
| 3 | Task | Add CSV export endpoint for cost reports | `type:feature`, `area:backend` | `cost-reports · Sprint 1` | row 2 |
| 4 | Task | Add Export CSV button to the cost report page | `type:feature`, `area:frontend` | `cost-reports · Sprint 1` | row 2 |
| 5 | Task | Export headers only for an empty cost report | `type:feature`, `area:backend` | `cost-reports · Sprint 1` | row 2 |

Options: **Create all** / **Pick** / **Don't create**. The user picks **Create all**, then answers **Yes** to "Assign these issues to you?".

### 3. Created

| Item | Result |
|---|---|
| Milestone | `cost-reports · Sprint 1` (number 7) |
| Epic | #120, footer `devteam: cost-reports · epic-1` |
| TASK-001 | #121, footer `devteam: cost-reports · sprint-1 · TASK-001`, covers S1, S2 |
| TASK-002 | #122, covers S3, depends on #121 |
| TASK-003 | #123, covers S4 |
| Sub-issues | #121, #122, #123 linked under #120 |

Sprint file after write-back:

```markdown
# Sprint 1 — CSV export

**Goal**: Finance can download any cost report as a CSV file.
**Sprint key**: cost-reports · Sprint 1
**Started**: —
...

### TASK-001 — Add CSV export endpoint for cost reports
**Epic**: Epic 1
**Issue**: #121
**Type**: Feature
**Agent**: backend-developer
**Wave**: A
**Spec**: `docs/specs/cost-report-csv-export.md`
**Covers**: S1, S2
**Depends on**: none
**Status**: [ ] Pending
**Started**: —
**Finished**: —
**Time spent**: —
```

### 4. Sprint start

`/devteam:sprint`. Step 2 reconciles: all three issues open, no start comment, local `[ ]` — no divergence. TASK-001 starts:

- start comment on #121 (one yes for the batch), assignee `@me` per the session answer
- the command writes local `[~] In progress`, `**Started**: 2026-12-15 11:20` (local time)
- task branch `feat/121-export-costs-csv` from `sprint/cost-reports-1`

### 5. Commits

```text
feat(reports): add CSV export endpoint

Refs #121
```

```text
test(reports): cover CSV export scenarios S1 and S2

Refs #121
```

TASK-002 and TASK-003 run the same way on `feat/122-add-export-csv-button` and `feat/123-export-empty-report-headers`.

### 6. QA finds a bug

`/devteam:qa` fails S4 on #123. The user accepts the bug issue: #130 `CSV export writes a header row twice for an empty report`, `type:bug` + `priority:medium` (S3), sub-issue of #123, footer `devteam: bug · parent #123 · spec:cost-report-csv-export#S4`. The fix runs on `fix/130-prevent-empty-csv-header` with commits ending `Refs #130`; QA passes and the QA comment goes on #123.

### 7. Pull request

At sprint close the integration PR `feat(reports): export cost report as CSV` goes from `sprint/cost-reports-1` into `main` with:

```markdown
Closes #121
Closes #122
Closes #123
Closes #130
```

After creating it, the agent offers the hand-off comment on each issue. Review returns APPROVED; the review-outcome comment goes on each linked issue on a yes.

### 8. Merge

The PR merges. GitHub closes #121, #122, #123 and #130 as `COMPLETED`. The agent closes nothing by hand.

### 9. Sprint close

Next reconciliation:

| Task | Issue | Local before → after |
|---|---|---|
| TASK-001 | #121 closed 2026-12-18 16:05 UTC | `[x]` → `[x]`, `Finished: 2026-12-18 13:05` |
| TASK-002 | #122 closed | `[x]` → `[x]` |
| TASK-003 | #123 closed | `[x]` → `[x]` |

Milestone `cost-reports · Sprint 1` has 0 open issues. The agent asks to close it; on yes it is closed. Report: 4 closed, 0 open. The sprint index row gets `Finished`, `Time spent` and `Done` per the backlog's time-tracking rules.
