---
name: github-issues
description: GitHub Issues adapter for the tracker protocol — milestones, labels, sub-issues, gh calls.
disable-model-invocation: true
---

# GitHub Issues

Adapter for `.dev-team-agents/skills/shared/tracker-protocol/SKILL.md`. That skill defines the entities, statuses, events, conventions and consent; this one says how they work in GitHub Issues, through the user's authenticated `gh` CLI. Issues hold status, assignee and conversation; `docs/` keeps the why.

| Load | When |
|---|---|
| `references/operations.md` | Before any `gh` call: exact commands, flags, `--json` fields, shell safety, error handling |
| `references/conventions.md` | Before writing an issue, milestone, label, branch, PR or comment; holds the end-to-end example |
| `assets/` | § Setup: issue forms, PR template, `labels.json` |

Every remote write below follows the protocol's § Consent, and the command runs it (protocol § Events, Ownership). This skill adds only what is specific to GitHub.

---

## Detection & pre-flight

| Check | How in GitHub |
|---|---|
| Active when `BACKLOG_LOCATION` is | `github-issues` |
| Key forms recognized in a request (only while active) | `#123`, `owner/repo#123` or a `github.com/<owner>/<repo>/issues/<n>` URL. `owner/repo#123` adds `-R "<owner>/<repo>"` to every call |
| Tool or connection present | `gh --version`. Missing: the install path in `.dev-team-agents/skills/shared/setup-scan/SKILL.md` § GitHub Repository Provisioning |
| Signed in (never read or print a token) | `gh auth status`. Not signed in: an interactive step, paused per `.dev-team-agents/skills/shared/interaction-patterns/SKILL.md` § Command Run Plan so the user runs `gh auth login`. No token is ever read, printed or asked for |
| Signed-in identity (author check for markers and signals) | `gh api user --jq .login`, kept for the session |
| Project or repository reachable, with write access | `gh repo view --json nameWithOwner,hasIssuesEnabled,viewerPermission,visibility,defaultBranchRef`. `hasIssuesEnabled` `false`: stop and point at § Setup. `viewerPermission` `READ`: reads only, say once that writes are unavailable and offer none |
| Visibility (private to the team, or wider) | `visibility` from the same call. `PRIVATE` is private to the team; `PUBLIC` and `INTERNAL` are wider |
| Per-project identifiers and where they persist | None: the repository comes from `gh repo view`. The board is chosen per session (§ Capabilities/gaps) and not persisted |
| Failure message and manual fix | The `gh` message, the manual command, then the protocol's fix-and-retry or local-mode question. Error table: `references/operations.md` § Errors |

- Run the checks once per session and keep the results in working memory.
- Validate `owner` and `repo` as the **Values** paragraph of setup-scan § GitHub Repository Provisioning says, and follow `references/operations.md` § Rules for Every Command. Take the slug from `nameWithOwner`, never from parsing a URL.

---

## Entity mapping

| Protocol entity | How in GitHub |
|---|---|
| Epic | Issue labeled `type:epic`, titled `[Epic] <name>`, no milestone |
| Sprint | Milestone titled `<scope-slug> · Sprint <n>`; description = goal + sprint file path |
| Task | Issue with `type:*` and `area:*` labels, in its sprint's milestone |
| Task of type `bug` | Issue labeled `type:bug`, body in the bug form's structure, severity → `priority:*` |
| Task → Epic link | Sub-issue of the epic issue; fallback `- [ ] #N` task list in the epic body |
| Task → Sprint link | The issue's milestone |

The scope overview stays in `docs/`; every epic issue links to it.

---

## Field mapping

| Field | How in GitHub |
|---|---|
| Task `key` | Issue number, written `#121` |
| Task `title` | Issue title, the sprint file's task name |
| Task `type` | One `type:*` label: `type:feature`, `type:bug`, `type:chore`, `type:spike`, `type:docs` |
| Task `area` | One or more `area:*` labels |
| Task `priority` | `priority:high` / `priority:medium` / `priority:low`, only when known |
| Task `sprint` | Milestone |
| Task `epic` | Parent issue (sub-issue link) |
| Task `status` | Derived: § Status mapping |
| Task `depends_on` | `### Depends on` section of the body: `#N` per dependency, `TASK-NNN` while it has no issue |
| Task `spec` | `### Spec` section: a link on the default branch; `### Covers scenarios` lists the `S<n>` IDs. Never a copy of the scenarios |
| Task `assignee` | Issue assignee (`@me`), per the session answer |
| Sprint `name` | Milestone title |
| Sprint `goal` | Milestone description, line `Goal: …` |
| Sprint `started` / `finished` | Not stored in GitHub: the sprint file keeps them |
| Epic `name` / `goal` | Issue title after `[Epic] ` / `### Goal` section |
| Epic `spec` | `### Spec links` section: overview, epics doc, specs |
| Identity marker (local id, searched before create; hit reused only when authored by the signed-in user) | Last body line, below `---`: task `devteam: <scope-slug> · sprint-<n> · TASK-NNN`; epic `devteam: <scope-slug> · epic-<k>`; bug `devteam: bug`, plus ` · parent #N` and ` · spec:<feature>#S<n>` when they apply. A hit counts only when `author.login` equals the signed-in login. Milestones are matched by exact title across `state=all` |

Label set, body formats and milestone format: `references/conventions.md`. Search commands: `references/operations.md` § Find by marker.

---

## Status mapping

No status label on the happy path: issue and PR state carry it.

| Status | Set it | Read it |
|---|---|---|
| `todo` | Create the issue | Open, no start evidence, no PR evidence |
| `in_progress` | Post the Start comment (+ assignee per the session answer) | Open, start evidence (§ Reconciliation) |
| `in_review` | Open a PR whose body has `Closes #N` | Open, PR evidence (§ Reconciliation) |
| `blocked` | Add `status:blocked` + the Blocked comment; on unblock remove the label and post the Unblocked comment | `status:blocked` label |
| `done` | Merge the PR into the default branch: GitHub closes the issue. Never closed by hand | Closed, `stateReason` `COMPLETED` |
| `cancelled` | Reason comment, then close as not planned, on the user's request only (`references/operations.md` § Close) | Closed, `stateReason` `NOT_PLANNED` or `DUPLICATE` |

---

## Event implementation

| Event | How in GitHub | Remote writes (each confirmed) |
|---|---|---|
| `plan` | Pre-flight; list labels and milestones (`state=all`); search markers and reuse only hits authored by the signed-in user, listing any other hit; detect linked boards (§ Capabilities/gaps). Show one table (kind · title · labels · milestone · parent · board), options create all / pick / create nothing. A reused issue whose milestone differs from its sprint's shows both milestones in its row, and re-milestoning it (`references/operations.md` § Issues › Edit) is part of the same yes. Create milestones, then epics, then tasks in their milestone, then sub-issue links (`references/operations.md` § Issues). Keep a `TASK-NNN → #N` map in memory: search indexing lags behind creation. Report created · reused · skipped; the command writes `**Sprint key**` and `**Issue**` back | Missing labels, milestones, issues, sub-issue links, board adds, re-milestoned reused issues: one batch yes |
| `start` | Branch, decided by the command before any spawn per the protocol's `start` row: a sprint's `BRANCH` as is; else the active non-base branch `current-context` resolved; else the command creates `{type}/{key-slug}-{short-description}` locally (`git checkout -b` or `.dev-team-agents/skills/shared/worktree/SKILL.md`), validated per protocol § Conventions, and passes it as `BRANCH`. Never `gh issue develop` (it creates a remote ref). Start comment with the UTC time and the branch used. `/devteam:fix` given no issue offers to open a `type:bug` issue first | Start comment; assignee. One yes for every start of a batch |
| `open_pr` | `Closes #N` lines from the branch number and the `**Issue**` fields of the finished tasks. A PR into a non-default branch uses `Refs #N`. After `gh pr create`, offer the Hand-off comment with a `**PR**` line | Hand-off comments of the PR: one yes |
| `review` | Review comment on each issue the PR links | Review comments of the PR: one yes |
| `qa` | QA comment on the task. FAIL: one bug issue per failing scenario, as a sub-issue of the task (fallback `Part of #N` as the body's first line), footer with `spec:<feature>#S<n>` | QA comments and bug issues of the run: one yes |
| `done` | GitHub closes the issue on merge. `/devteam:merge` reads each linked issue after merging and the command writes `[x]` + `Finished`; a merge in the GitHub UI is picked up by the next reconcile | none |
| `block` / `cancel` | Block: label + Blocked comment; local note `(blocked: see #N)`. Cancel: the reason as a comment, then close as not planned (`references/operations.md` § Close); local `[x] Done (cancelled: <reason>)` | Label, comment; close |
| `close_sprint` | List the milestone's open issues. Keep those whose marker is authored by the signed-in user; list the rest as not touched. Leave out those awaiting merge (open, local `[x]`). Ask per batch: leave open (the next `/devteam:plan` picks it up) / cancel (reason comment, close as not planned). Open count 0: ask to close the milestone; otherwise it stays open and the close is offered at the next reconcile that finds it at 0. Report closed and open counts | Closes; milestone close |
| `security_finding` | `PUBLIC` or `INTERNAL`: no vulnerability detail in any issue; offer a draft repository security advisory (`references/operations.md` § Security Advisory Draft). Refused (`403`) or declined: the finding stays in the local security report, the user is told to file the advisory in the GitHub UI or enable private vulnerability reporting, and the minimal issue is offered. The issue this creates on `PUBLIC` or `INTERNAL` follows `references/conventions.md` § Security Findings for every later event (no Plan bullets, no Hand-off, Review or QA comment, branch `fix/<n>-security-fix`, PR body with only the link line); the fix itself is written in the advisory's temporary private fork. `PRIVATE`: a `type:bug` issue with `area:security`, no payload or exploit steps, linking the local report (`references/conventions.md` § Security Findings) | Advisory or issue |
| Reconcile (`/devteam:sprint` Step 2) | Per task with an `**Issue**`: `gh issue view N --json state,stateReason,closedAt,labels` plus the reads of § Reconciliation. The local result is the protocol's § Local Mirror table | none: read only |

### Reconciliation

One row per reconcile signal; the protocol's § Local Mirror table decides the local result.

| Signal | How read in GitHub |
|---|---|
| Closed as completed, and its close time | `state` `CLOSED`, `stateReason` `COMPLETED`; `closedAt` converted to local time (`references/operations.md` § Reconciliation Reads) |
| Closed as not planned or duplicate | `stateReason` `NOT_PLANNED` or `DUPLICATE`, written `not planned` / `duplicate` |
| Blocked marker | `status:blocked` label |
| Start evidence (signed-in user or project member only) | A comment whose body starts with `**Started**:`, authored by the signed-in login or with `authorAssociation` `OWNER`, `MEMBER` or `COLLABORATOR` |
| PR evidence (branch of the project's own repository only) | An open PR linked to the issue whose head repository owner is the repository owner (`references/operations.md` § Linked Pull Requests) |
| `Refs <key>` commit on the sprint branch | `git log --grep` on the sprint branch, no network (`references/operations.md` § Reconciliation Reads) |

---

## Key format & branch slug

| Item | How in GitHub |
|---|---|
| Key shape | `#<number>`; `owner/repo#<number>` for another repository |
| `{key-slug}` in the branch name (lowercase, protocol § Conventions validation) | The number without `#`, also for `owner/repo#<number>` |
| Branch example (`{type}/{key-slug}-{short-description}`) | `feat/121-export-costs-csv`, `fix/130-prevent-empty-csv-header` |
| `Closes <key>` / `Refs <key>` form the tool recognizes | `Closes #121` (also `Fixes`, `Resolves`), acting only when the PR merges into the default branch. `Refs #121` links without closing. Commit footer `Refs #121` |

---

## Capabilities/gaps

| Gap | Fallback |
|---|---|
| Closing keywords act only on a merge into the default branch, so a task finished on a sprint branch stays open | The awaiting-merge row of the protocol's reconcile table; the sprint's integration PR carries the `Closes #N` lines |
| No status field without a board | Status derived from issue and PR state (§ Status mapping) |
| Sub-issues API refused (`404`, `422`: unavailable, already parented, other repository, limit) | Task list `- [ ] #N` in the epic body; `Part of #N` in a bug body |
| Projects v2 board is optional and needs extra token scopes | At `plan`, list the boards linked to the repository (`references/operations.md` § Projects v2) and ask once per session which one, if any, to use. With one: add items on `plan`, rely on the board's built-in workflows (closed → Done, merged → Done), move Status by hand only on a yes. The listing needs `read:project` and adds need `project`: without them say once, continue on milestones and labels, and offer `gh auth refresh -s project` as an interactive step |
| `viewerPermission` `READ` | Reads only; every write is reported as unavailable |
| No time fields on issues or milestones | Times stay in the sprint file; a milestone due date only when the user states a deadline |
| Search lags behind creation | The in-memory `TASK-NNN → #N` map during a run |
| `PUBLIC` or `INTERNAL` repository and a vulnerability | Draft security advisory; needs `ADMIN` or the security manager role. Otherwise the finding stays in the local report and the user files it (§ Event implementation, `security_finding`) |

---

## Setup

Runs after `.dev-team-agents/skills/shared/setup-scan/SKILL.md` § GitHub Repository Provisioning, which owns the repository itself (create, enable issues, first push).

| Item to provision | How in GitHub | Confirmation |
|---|---|---|
| Labels | Create the missing ones from `assets/labels.json` (`references/operations.md` § Labels). An existing label is skipped and reported, never `--force` | Its own (remote write) |
| Issue forms | Copy `assets/ISSUE_TEMPLATE/*.yml` to `.github/ISSUE_TEMPLATE/`, only files that do not exist. In the copied `config.yml`, replace `<owner>/<repo>` in the vulnerability link with the validated `nameWithOwner` | One, shared with the PR template (local copies) |
| PR template | Copy `assets/pull_request_template.md` to `.github/pull_request_template.md` only when the project has no PR template. A project's own template always wins | Shared with the issue forms |
| Board | Never created or recorded by setup; chosen per session at `plan` (§ Capabilities/gaps) | — |

Forms and the PR template are local files; they reach GitHub through the normal commit and push flow.
