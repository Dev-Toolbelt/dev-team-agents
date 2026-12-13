---
status: approved
touches: [backend]
depends_on: []
---

## Spec — Sprint orchestration

Runtime execution is capability-gated.

## Behavior

The main conversation coordinates the sprint dependency graph and stays quiet during routine work. It asks for a decision when execution scope or integration authority is missing, reports material blockers, and gives the final result. Native task progress and named child threads carry routine state.

One chooser authorizes the bounded execution manifest. The default option permits local-only child commits and parent fast-forward integration after quality gates. The alternate option asks before each local integration. Neither option permits a remote action.

Independent ready sprints receive separate native child threads and worktrees up to the approved concurrency. A dependent sprint becomes eligible only after every prerequisite's reviewed commit is integrated into the current base. Completion in the child is insufficient.

## Acceptance Criteria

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

## Native capability evidence

Verified on Codex Desktop on 2026-12-12:

- A native worktree fork returned a queued client ID. `wait_threads` could remain `unconfirmed` in an errored result, and Codex does not send PostToolUse for errored tools.
- `read_thread` returned the child ID and generated worktree. The child's rollout first line contained the same ID, the parent ID in `forked_from_id`, and that worktree.
- The generated worktree initially lacked the untracked Codex hook/config projection. It must be bound before the child's first turn.
- A same-directory fork returned a synchronous child ID, but `attach_worktree` did not relocate the child's cwd or Git top-level, including on the next turn. It is not an execution handoff.
- A native worktree with a local test hook file written before the first child turn still emitted no observed project SessionStart or PreToolUse hook in the tested runtime. This probe did not run the full project bind. Admission fails closed on missing hook receipt. See [the native smoke record](../development/sprint-fork-native-smoke.md).
- `request_user_input_async` returned before the final user choice. The tested surface has no verified deferred final-answer hook path, so schema-level parsing support is not an end-to-end consent claim.

Native sidebar grouping and titles are a projection of durable state. Exact visual nesting and arbitrary blocked/review statuses are not contractual.
