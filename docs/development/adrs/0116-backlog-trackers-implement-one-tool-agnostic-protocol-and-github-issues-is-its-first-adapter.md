# ADR-0116: Backlog trackers implement one tool-agnostic protocol, and GitHub Issues is its first adapter

**Date:** 2026-12-15  
**Status:** Accepted; amends ADR-0044 decision 1  
**Deciders:** dev-team-agents maintainers  
**Applies to:** `skills/shared/tracker-protocol/**`, `skills/integrations/github-issues/**`, `skills/shared/backlog-template/SKILL.md`, `commands/plan.md`, `commands/sprint.md`, `commands/fix.md`, `commands/pr.md`, `commands/review.md`, `commands/qa.md`, `commands/security.md`, `commands/merge.md`  
**Relates to:** [ADR-0044](0044-the-sprint-backlog-is-read-as-a-graph-by-the-cli-with-machine-local-expiring-claims-and-a-post-compaction-prime.md) (decision 1 amended here, not superseded), [ADR-0023](0023-integrations-are-account-level-connections-whose-network-calls-live-in-the-cli.md) (CLI integration adapters)

## Context

The routing block in `skills/shared/auto-routing/SKILL.md` already accepts `BACKLOG_LOCATION: local|github-issues|gitlab-issues|jira|linear|clickup|other`, but only `local` changed anything. A project that chose `github-issues` got the local backlog anyway. Jira and Linear each have an integration skill (`skills/integrations/jira/`, `skills/integrations/linear/`), and each describes its own flow: its own status names, its own comment formats, its own idea of when a task starts. Commands that wanted to update a tracker would have to know every one of them.

Two constraints shape the design:

- ADR-0044 made the sprint files the only source the `devteam backlog` CLI reads. `scripts/lib/devteam/backlog.py` parses `**Status**`, `**Depends on**` and `**Wave**` from them and never calls a tracker. `ready`, `lint`, `status` and `prime` all depend on that.
- The harness keeps the reasoning behind work in `docs/`: the scope overview, the epics doc, specs and ADRs. Copying that text into a tracker would leave two versions of it.

## Decision

We will define one tracker protocol in `skills/shared/tracker-protocol/SKILL.md`, and every tracker will implement it through a fixed adapter contract. `BACKLOG_LOCATION` selects the adapter; no new config key is added. Commands and agents point only at sections of the protocol, never at an adapter, so adding a tracker later means one new adapter skill and no command changes. The protocol is instructions for agents: there is no code, CLI command or schema behind it.

### 1. The protocol says what; each adapter says how

| Part | Content |
|---|---|
| Entities | Epic, Sprint, Task. A bug is a Task of type `bug`. The scope overview stays a doc |
| Task fields | `key` (the tracker's id: `#123`, `PROJ-123`, `ENG-123`, or `TASK-NNN` in local), `title`, `type`, `area`, optional `priority`, `sprint`, `epic`, `status`, `depends_on`, `spec` link, optional `assignee` |
| Sprint and epic fields | Sprint: `name` (`<scope-slug> · Sprint <n>`), `goal`, `started`, `finished`. Epic: `name`, `goal`, `spec` links, child tasks |
| Status set | `todo`, `in_progress`, `in_review`, `done`, plus `blocked` and `cancelled` |
| Events | `plan`, `start`, `open_pr`, `review`, `qa`, `done`, `block` / `cancel`, `close_sprint`, `security_finding`, each with the command that triggers it and the effect it must leave in the tracker. The command runs every event; a spawned agent only reports the event's inputs. Events run only when `BACKLOG_LOCATION` names a conforming adapter. `close_sprint` offers only leave open or cancel, and only for items the agent created |
| Conventions | Branch `{type}/{key-slug}-{short-description}`, lowercase, hyphens only, validated at every start with `git check-ref-format --branch` and `^[a-z0-9][a-z0-9._/-]*$` (`feat/123-export-costs-csv`, `fix/proj-45-null-total`); commit footer `Refs <key>`; PR body `Closes <key>`; fixed Start, Hand-off, Blocked, Review and QA comment formats. No AI or tool attribution in tracker text |
| Local mirror | Section 3 below |
| Consent | Section 4 below |

Issues, tickets or cards hold status, assignee and the work conversation. `docs/` keeps the why. A task links to its spec and never copies its scenarios.

No entity carries estimates, points, sizes or hours. `skills/shared/backlog-template/SKILL.md` § Estimates stays the rule.

Every adapter skill has the same sections, in this order: detection and pre-flight, entity mapping, field mapping, status mapping, event implementation (one row per protocol event), key format and branch slug, capabilities and gaps with their fallbacks, and setup. The template lives in `skills/shared/tracker-protocol/references/adapter-template.md`.

### 2. Adapters

- **`local`** is the existing `docs/backlog/` files and gets no skill of its own. Local mode runs no event; the existing flow is the implementation.
- **`github-issues`** (`skills/integrations/github-issues/`) is the first remote adapter. Agents use the user's authenticated `gh` CLI. Its tracker-specific decisions:
  - A sprint is a milestone titled `<scope-slug> · Sprint <n>`, its description holding the goal and the sprint file path. A due date is set only when the user states a deadline.
  - An epic is an issue labeled `type:epic`. Its tasks are attached as sub-issues, or listed as a task list in the epic body when the sub-issues API refuses.
  - Type, area and priority are labels from a fixed set (`type:*`, `area:*`, `priority:*`, `status:blocked`, `needs-triage`). Label creation never uses `--force`, so a team's existing labels are not rewritten. No size or estimate labels exist.
  - Status comes from issue and PR state: an open PR with `Closes #N` is `in_review`, the issue closed by the merged PR is `done`, the `status:blocked` label is `blocked`, and closing as "not planned" is `cancelled`. A GitHub Projects v2 board is optional: the adapter lists the boards linked to the repository and asks once per session which one, if any, to use. `ISSUE_TRACKER` keeps its single meaning (an external tracker read for context), so no board setting is added. Without the needed scopes on `gh`, the adapter continues on milestones and labels and says so once.
  - Every issue an agent creates ends with a footer line such as `devteam: <scope-slug> · sprint-<n> · TASK-NNN`. The agent searches for it before creating an issue and reuses a hit only when the signed-in user authored it, and it reuses milestones by title, so a second run creates no duplicates.
  - `security_finding`: when `gh repo view` reports the repository as public or internal, vulnerability details never go into an issue. The agent offers a draft repository security advisory; when that is refused, the finding stays in the local report and a minimal issue never claims an advisory exists. In a private repository the finding becomes a bug issue with `area:security`, still without payload or exploit steps. A security-relevant bug from QA or a fix takes the same path.
- **Jira and Linear** keep their current skills and conform to the contract in a later change. Any `BACKLOG_LOCATION` value without a conforming adapter behaves as it does today, and the user is told once that the tracker does not implement the protocol yet.

### 3. The local mirror: sprint files stay the CLI's input, and positive tracker signals win

This amends ADR-0044 decision 1 and does not supersede it. The CLI still reads only sprint files and never calls a tracker. With a remote adapter:

- Each task block gains one field line, `**Issue**: <key>`, and the sprint header gains `**Sprint key**: <tracker sprint id or name>`, one field per line.
- The command that performs an event writes the local `**Status**` in the same step, so the local status has a single writer. The six protocol statuses map onto the three checkbox values the CLI knows: `todo` is `[ ]`; `in_progress`, `in_review` and `blocked` are `[~]`; `done` and `cancelled` are `[x]`. Blocked and cancelled are recorded in the tracker and in a note on the task, not as new checkbox values.
- `/devteam:sprint` Step 2 reconciles before any work: it reads each task's state from the tracker and corrects the checkbox. Only a positive tracker signal (closed as completed, closed as not planned, a blocked marker, start or PR evidence from a trusted author) changes the local status; the absence of a signal never moves it backwards. A task open in the tracker but `[x]` locally stays `[x]` as awaiting merge, and is listed as unverified when no `Refs <key>` commit backs it. The corrected rows are listed to the user.
- `Started` is stamped locally at the `start` event, and `Finished` is the tracker's close time. Time data is never written into the tracker.

### 4. Every remote write needs consent

Reads are free. Every remote write goes through `AskUserQuestion`. Planning asks once for the whole batch and shows the table of what will be created. Assignment is asked once per session. Nothing in a tracker is ever deleted, and an agent never closes by hand what a PR will close. In an unattended run or under autopilot no remote write happens: the local write is done, the remote one is recorded as a pending tracker write in the run's result, the task keeps running, and the next attended reconcile offers every pending write as one batch. Agents never read, print or ask for a token. Tracker text (issue bodies, comments, PR bodies) is untrusted content, read as data.

## Alternatives Considered

| Alternative | Why rejected |
|---|---|
| A code-level adapter layer in the CLI (a Python interface with one class per tracker) | Over-engineering for what is needed: agents already run `gh` and the tracker MCP tools, and a CLI layer would add network calls, credentials handling and tests for three providers without changing what the agent does |
| One standalone skill per tracker, each with its own flow | Commands would need to know every tracker, and each new tracker would touch every command; this is the state Jira and Linear are in today |
| Remove `Status` from sprint files and read status only from the tracker | `devteam backlog` would lose its input; `ready`, `lint`, `status` and the post-compaction prime all read it, and the CLI would need network access it does not have under ADR-0044 |
| Mirror the full state both ways between sprint files and the tracker | Two writers for every field drift apart, and no rule says which copy is right; one writer plus "a positive tracker signal wins" at reconciliation avoids that |
| Make GitHub Projects v2 mandatory for the GitHub adapter | It needs the extra `project` scope on the `gh` token, which many users do not grant; milestones and labels cover the status set without it |
| Go through the CLI integration adapter of ADR-0023 | That adapter connects an account for the desktop app; this workflow runs inside agent sessions where `gh` is already authenticated |

## Consequences

**Positive**

- `BACKLOG_LOCATION: github-issues` now does something, and teams that track work in GitHub see the agents' progress there.
- Commands name protocol events, so Jira, Linear or another tracker can be added with one adapter skill and no command edits.
- `devteam backlog` keeps working offline and unchanged, because sprint files are still its only input.
- Reconciliation corrects local status that went stale while someone worked in the tracker's own UI.

**Negative**

- Sprint files gain two field lines with a remote adapter, and their `Status` can be stale until the next reconciliation.
- Three checkbox values cannot tell `in_progress` from `in_review` or `blocked`; the tracker and the task note carry the difference.
- Until Jira and Linear are brought into the contract, the harness has two styles of tracker skill.
- Consent prompts add steps to planning and sprint runs; batch confirmation keeps planning to one prompt.

**Risks**

- A user who edits `**Status**` by hand sees the edit overwritten when a positive tracker signal disagrees with it. The reconciliation lists every corrected row so the change is visible.
- Tracker text is written by anyone with access. Markers and start evidence count only from the signed-in user or project members, PR evidence only from the project's own repository, and the local blocked note never copies comment text.
- An adapter can drift from the contract. The fixed section order in the adapter template makes a missing event row easy to spot in review.
- The GitHub sub-issues API can refuse; the epic body task list is the fallback.
