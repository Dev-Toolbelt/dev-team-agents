---
status: approved
touches: [backend]
depends_on: []
---

## Spec — Sprint orchestration

An orchestrated request has two modes. **Attended** is the default on every provider: the user is present, the session becomes the orchestrator, and each sprint runs in a fork of it (S5 to S16). **Unattended** is an Autopilot run on Codex, gated by verified capabilities (S1 to S4). The decision is [ADR-0130](../development/adrs/0130-attended-sprint-orchestration-forks-the-session-per-sprint-on-every-provider.md).

## Attended behavior

The user asks for sprints to be orchestrated, by flag, saved preference or plain language. The session shows one table and starts a fork for each sprint the user named. Each fork carries the parent's conversation, owns one sprint, and works in a worktree and branch the parent prepared. The parent answers questions, checks results, and merges only with the user's yes.

A request covers sprints that have a file in `docs/backlog/sprints/`. Plan steps without a sprint file are out of scope.

## Unattended behavior (Codex)

The main conversation coordinates the sprint dependency graph and stays quiet during routine work. It asks for a decision when execution scope or integration authority is missing, reports material blockers, and gives the final result. Native task progress and named child threads carry routine state.

One chooser authorizes the bounded execution manifest. The default option permits local-only child commits and parent fast-forward integration after quality gates. The alternate option asks before each local integration. Neither option permits a remote action.

Independent ready sprints receive separate native child threads and worktrees up to the approved concurrency. A dependent sprint becomes eligible only after every prerequisite's reviewed commit is integrated into the current base. Completion in the child is insufficient.

## Acceptance Criteria

S1 to S4 apply only to an unattended Autopilot run on Codex and do not gate an attended fork. S5 to S16 apply to attended forks on every supported provider.

### Scenario S1: Scoped consent

Given an immutable manifest names graph revision, base commit, scope, concurrency, and budget\
When the user selects an Autopilot forks option whose visible question title or option description is that exact manifest\
Then the parent receives one bounded grant and admitted children do not repeat the mode question

Given the same label describes another manifest or no manifest\
When the user response hook runs\
Then no grant is recorded

### Scenario S2: Native child admission

Given a native worktree fork has a pending intent\
And the child's rollout proves its parent and checkout\
And the parent reads the same child and checkout\
When the generated worktree is bound and its hook/config/state projection exists\
Then the scheduler may bootstrap its branch and admit one local-only Autopilot start

Given only a matching path, branch, prompt marker, CLI session argument, attachment response, or MCP tool with the same suffix\
When child admission is attempted\
Then admission is refused

### Scenario S3: Dependency release

Given two independent sprints are ready and a third depends on one of them\
When that prerequisite passes quality gates and its reviewed head is fast-forwarded into the base\
Then the dependent sprint may start without waiting for the unrelated sprint

Given the base commit changed after review\
When integration is attempted\
Then integration reports `base_changed` and requires rebase and revalidation

### Scenario S4: Recovery and cancellation

Given a native fork result is lost or unconfirmed\
When the parent resumes\
Then it inspects the persisted intent, native thread, rollout lineage, and Git state before deciding whether to continue

Given orchestration is cancelled or its approved budget expires\
When another successor would start\
Then no new admission is issued and recoverable commits remain in their worktrees

### Scenario S5: Recognizing the request

Given approved sprints of a scope\
When the user sends `--orchestrate` with a scope and `--all`, `--orchestrate` with one or more sprints, a scope with `--all` or two or more sprints while the saved strategy is `native-forks` (the default), or a plain-language request naming several sprints or asking for forks of this session\
Then the attended flow starts for exactly the sprints that were asked for, unless the interim question in the next two scenarios applies

Given a request that selects forks, carries no `--attended`, no `--orchestrate` and no words saying the user is present and wants forks, while no surface is enabled for forks on Autopilot\
When the request is recognized\
Then the agent asks once, with the options "Forks, with me present", "Run them in this session on Autopilot" and "Stop". Where the running provider cannot create a fork (Codex CLI), the forks option is dropped, the in-session Autopilot answer is recommended, and the fork-unavailable question is not asked again; nothing starts before the answer

Given the user answers "Run them in this session on Autopilot"\
When the command's normal flow resumes\
Then the picked sprints that can start now run in this session through the in-session flow with its pre-flight and run, a sprint whose predecessor is unfinished is listed as waiting, and no fork starts

Given one sprint without `--orchestrate`, a scope with `--all` and a single unfinished sprint, or several sprints under a stored `worktree` strategy without `--orchestrate`\
When the command runs\
Then no fork starts and the in-session flow runs

Given `--orchestrate` with one sprint\
When the request is recognized\
Then that sprint runs in a fork, also under a stored `worktree` strategy

Given a request that names no sprint and no scope\
When more than one scope has unfinished sprints\
Then the parent asks which sprints to run

### Scenario S6: Named sprints start after the table

Given the user named the sprints and the pre-flight found no problem\
When the parent has shown the table with each sprint's title, scope, branch, worktree and the reason any other sprint cannot start\
Then the forks of the named sprints that are ready start without another question

Given a named sprint is not ready\
When the table is shown\
Then that sprint waits, and its row says what it waits for

### Scenario S7: Other ready sprints

Given sprints the user did not name are also ready\
When the request asked for any others that can run in parallel\
Then they join the same start

Given the request did not ask for others\
When the table is shown\
Then the parent asks once whether to add them, and the named sprints do not wait for the answer

### Scenario S8: Which sprints are ready

Given a sprint is unfinished\
When every predecessor is done on the base branch with its sprint branch merged, no running sprint or sprint already picked for this start conflicts with it, and no other session holds a live claim on it\
Then it is ready

Given two requested sprints conflict with each other\
When the parent picks them in dependency order, then sprint order\
Then the first one starts and the later one waits

Given more sprints are ready than the configured maximum\
When the forks start\
Then only that many run, and the rest start as places free up

Given the sprint graph reports an error on a requested sprint or on one it depends on, directly or not\
When the parent chooses what to start\
Then nothing starts and the parent shows the error

Given the sprint graph reports errors only on other sprints\
When the parent chooses what to start\
Then the requested sprints start as usual, the parent warns about those errors, and no sprint affected by them is added or offered

### Scenario S9: Session title

Given a sprint file `store-sprint-2.md` whose heading is `# Sprint 2 — Checkout`\
When its fork is created on a surface that can set a title\
Then the title is exactly `Sprint 2: Checkout`

Given two sprints of different scopes in one run have the same number\
When their forks are created\
Then both keep the format `Sprint <n>: <sprint name>` with nothing added, and the parent's table shows each scope

Given a surface that cannot set a title\
When the fork is created\
Then the run continues and the parent reports the missing title

### Scenario S10: Prepared by the parent

Given a sprint is about to start\
When its fork is created\
Then its worktree and branch already exist, with their own environment when the project uses Docker

Given the sprint's branch, worktree, claim or fork already exists\
When the parent prepares it\
Then the parent reuses or reconciles it and never creates a second fork for the sprint

### Scenario S11: Limits of a child

Given a fork that owns one sprint\
When it works\
Then it changes only that sprint's worktree, commits only locally, starts no other session, and never merges, pushes or tears down

Given the fork inherited a conversation in which the session was the orchestrator\
When it reads its brief\
Then it acts as the owner of its one sprint, not as the orchestrator

### Scenario S12: Questions

Given a child needs a decision\
When an approved document explicitly answers it\
Then the parent answers and cites the document

Given no document answers it\
When the question reaches the parent\
Then the user is asked in the parent session and the answer goes back to the same child

Given a child finished a turn without the final report of its brief and a head commit\
When the parent learns of it\
Then the sprint is not treated as done

### Scenario S13: Finished and merged

Given a child reports that its sprint is finished\
When the parent has checked the head commit, a clean worktree, the review results and the tests\
Then the parent asks the user before merging that sprint, and pushes nothing

Given the base branch moved after the review\
When the sprint would be merged\
Then the child updates its branch and the affected checks run again first

Given the user approved the merge and the commit is in the base branch\
When the worktree has been torn down\
Then the parent archives that sprint's fork session without a second question, keeps its conversation, and reports it when archiving fails

Given a fork is blocked, unmerged or still working, or its session folder is a worktree another session uses\
When the parent closes the run\
Then that session stays open and is named in the close

### Scenario S14: Next sprints

Given a merge makes a waiting sprint of the request ready\
When the parent recomputes what is ready\
Then that sprint starts, and a ready sprint outside the request is offered, not started

### Scenario S15: Fork not available

Given the current surface cannot create a fork, or the attempt fails\
When the parent detects it\
Then it asks once whether to run the sprints in this session with worktrees, hand over the briefs and commands to start by hand, or stop, and it never switches silently

Given the user chose to run the sprints in this session\
When the worktree flow runs\
Then it runs attended with no Autopilot run, and sprints that conflict run one after another

Given one of those sprints depends on another\
When the worktree flow runs\
Then the dependent sprint starts only after its predecessor is in the base branch with the user's yes, its worktree is created then, and until that point it is reported as waiting

Given this session has an active Autopilot run\
When an attended orchestrated request arrives\
Then no fork is started, and the session says why

### Scenario S16: Resume

Given the parent session was interrupted\
When it resumes\
Then it rebuilds the run from the worktrees, branches, claims, sprint graph and known child sessions before starting anything

### Scenario S17: Enabled surface goes on Autopilot

Given a surface is enabled for forks on Autopilot (`devteam autopilot surfaces --json`)\
And the request selects two sprints without `--attended` and without words saying the user is present\
When the command runs\
Then it asks no interim question, creates every worktree and branch before the first fork, and runs one parent start with one `--branch`/`--worktree` pair and one `--step` per sprint

### Scenario S18: Disabled surface asks, and --orchestrate stays attended

Given no surface is enabled\
When two sprints are requested without `--attended`, `--orchestrate` or words saying the user is present\
Then the interim question is asked once, before any worktree exists\
And with `--orchestrate` the attended flow runs with no question

### Scenario S19: A dependent sprint builds on its predecessor overnight

Given sprint B depends on sprint A, both are in the run, and the surface is enabled\
When A's child ends `done` and its head matches the recorded `head_end`\
Then the parent merges A's branch at that commit into B's branch from B's worktree before it delegates B\
And no merge goes into the base branch

### Scenario S20: A merge conflict parks the dependents only

Given the merge of A into B conflicts\
When the parent runs the merge\
Then the verb aborts, B and every sprint that depends on B are parked, and independent sprints keep running

### Scenario S21: Parent paused or ended

Given a run has live children\
When the user types in the parent session\
Then no new fork starts and the running children continue\
And when the user ends the parent, each live child ends as `stopped` and names the parent, its commits stay, and its unused grants are revoked

### Scenario S22: A child whose start is refused does no work

Given a forked child's `start` is refused (`delegation_head_moved`, `delegation_mismatch`, `delegation_invalid` or `parent_inactive`)\
When the child runs\
Then it does no work, reports the error code and stops\
And when the grant expires before the child starts, the parent checks that no child session exists, delegates once more, and parks the sprint after a second failure

## Attended capability evidence

Only Claude Desktop was observed exchanging live messages with children and waking the parent after each child turn. It also forked and titled them. A finished sprint merged by the parent was not observed. Forks launched from the agent's own shell on the Claude CLI and opencode kept the conversation, committed in their worktree, took the title and continued with an answer. The Claude CLI commit came from children in `auto`; a child in the prompting mode was seen stopping at a prompt, not committing. On the Codex CLI the launch fails inside the sandbox and a headless child cannot commit, so S15 applies there. Codex Desktop is proven only for creating a fork. The record is [sprint-fork-provider-probes](../development/sprint-fork-provider-probes.md).

## Native capability evidence

Verified on Codex Desktop on 2026-12-12:

- A native worktree fork returned a queued client ID. `wait_threads` could remain `unconfirmed` in an errored result, and Codex does not send PostToolUse for errored tools.
- `read_thread` returned the child ID and generated worktree. The child's rollout first line contained the same ID, the parent ID in `forked_from_id`, and that worktree.
- The generated worktree initially lacked the untracked Codex hook/config projection. It must be bound before the child's first turn.
- A same-directory fork returned a synchronous child ID, but `attach_worktree` did not relocate the child's cwd or Git top-level, including on the next turn. It is not an execution handoff.
- A native worktree with a local test hook file written before the first child turn still emitted no observed project SessionStart or PreToolUse hook in the tested runtime. This probe did not run the full project bind. Admission fails closed on missing hook receipt. See [the native smoke record](../development/sprint-fork-native-smoke.md).
- `request_user_input_async` returned before the final user choice. The tested surface has no verified deferred final-answer hook path, so schema-level parsing support is not an end-to-end consent claim.

Native sidebar grouping and titles are a projection of durable state. Exact visual nesting and arbitrary blocked/review statuses are not contractual.

### Amendment Log

- 2026-12-27 | software-architect | Added S17 to S22 for forks on Autopilot (ADR-0135): the route of an enabled surface, the interim question on a disabled one, dependent sprints, conflicts, parent pause and end, and refused children. Disabled on every surface | Implements stages 4 of `docs/development/plan-sprint-forks-on-autopilot.md`
- 2026-12-27 | software-architect | S5 makes several sprints fork by default, adds the interim question and the in-session Autopilot answer, and fixes the never-fork routes | Amends ADR-0130 and ADR-0061 under the approved plan `docs/development/plan-sprint-forks-on-autopilot.md`, stage 1
- 2026-12-26 | software-architect | Limited S1 to S4 to unattended Codex runs and added S5 to S16 for attended forks on every provider | The user approved `docs/development/plan-orchestrated-sprint-forks.md`; the admission checks could not run on the tested host and were heavier than the requested behavior
- 2026-12-26 | backend-developer | S8 lets the first of two conflicting requested sprints start; S12 separates a finished turn from a finished sprint; S15 covers the in-session fallback and an active Autopilot run | Scoped review of the attended flow
- 2026-12-26 | orchestrator | S13 archives the fork session after a confirmed merge | The user asked for it and chose automatic archiving over asking each time or deleting
- 2026-12-26 | orchestrator | S8 limits the effect of a graph error to the requested sprints and their prerequisites | The user decided that a broken file in an unrelated scope must not hold the request
