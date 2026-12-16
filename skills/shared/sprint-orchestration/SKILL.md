---
name: sprint-orchestration
description: Codex root orchestration of sprint DAGs through native forked threads.
disable-model-invocation: true
---

# Native Sprint Orchestration

This is the canonical flow for `/devteam:sprint --orchestrate --all <scope>` on Codex Desktop.
The root conversation coordinates the project-wide sprint DAG. Each admitted child thread owns
exactly one sprint and runs that sprint's existing implementation and quality flow.

Load `references/cli-protocol.md` before operating the scheduler. It is the executable contract
for every `devteam sprint-run` transition, resume, error and idempotency key.

The existing `/devteam:sprint` flow remains the fallback on providers or Codex surfaces without
the native tools below. A fallback is always shown and chosen by the user; it is never adopted
silently after a native request.

## Invariants

- The root conversation is the only global scheduler, dependency owner and base-branch merger.
- A child owns one sprint, one native thread, one worktree, one branch and one Autopilot `run_id`.
- The root is never armed as an Autopilot run. Its bounded consent cannot authorize root work.
- Children receive local-commit authority only. Push, PR, deploy and release are never implied.
- Graph readiness is structural. A successor starts only after every reviewed predecessor commit
  is verified integrated into the current base.
- Prompt text, a path, branch, `--session`, or a sole live run is never admission authority.

## 1. Native capability and scope pre-flight

Before creating state or a fork, verify the current surface provides:

- `fork_thread` with `environment: {type: "worktree"}`;
- `wait_threads` and `read_thread`;
- `set_thread_title` and `send_message_to_thread`;
- installed Codex hooks and the internal `devteam sprint-run` adapter.

The structured-choice tool must return a completed answer in a hook-observable tool result. The
current `request_user_input_async` returns before the answer, and its deferred answer receipt is not
yet proven; when it is the only choice tool, report one root capability blocker before creating a
manifest. Do not ask an unsupported async question and do not infer consent from later chat text.

The pre-flight requires an observed hook capability receipt, not only hook config files. The
current native smoke check proves child identity and isolated cwd, but some runtimes do not emit
the required SessionStart/PreToolUse events. Missing proof is one root blocker: do not fork
implementation work, prompt a child, or weaken admission. Offer one structured root choice: use
the existing single-session worktree flow, stop, or another user-described approach.

`attach_worktree` does not relocate a thread's execution cwd. Never use its UI success as checkout
or admission proof. Sidebar section tools are optional presentation capabilities.

Resolve the base branch without hardcoding it. Run the exact `devteam backlog graph` command in the
CLI protocol; stop on graph errors. Capture `approval_revision`, base branch and base `HEAD`.

Read `.dev-team-agents/resolved/preferences.json`, using these defaults for absent/invalid values:

- `sprint_max_parallel=3`, valid only from 1 through 16;
- `sprint_progress_mode=quiet`, valid values `quiet|verbose`.

The command route already resolved `sprint_execution_strategy`; no preference grants consent.
Present the approved scope's direct dependency chain, conflicts, first frontier, base snapshot and
effective concurrency cap inside the single execution choice below. Do not add a separate plan
quiz when the backlog or approved plan already authorizes that exact scope. If scope is missing or
materially changed, stop for that real business decision before offering execution.

## 2. One combined root execution consent

Create the immutable manifest before asking. Its returned `chooser_text` must be the exact visible
question title on Codex, with these exact string options (no invented description field):

1. **Autopilot forks — local commits; merge locally after quality gates**
2. **Autopilot forks — local commits; ask before each merge**
3. **Cancel**

Use only a synchronous structured-choice result whose answer receipt is observable by the consent
hook. Legacy providers that support object options put the same `chooser_text` in each Autopilot
option description. Follow the exact schemas in the CLI protocol.

The grant is bounded to this root, scope, approval revision, base branch and base head. Both
Autopilot choices grant children local commits only (`authorizations: []`). The first allows each
reviewed sprint to merge locally after its gate; the second pauses for a root decision before each
merge. Neither allows push, PR, deploy or release.

Immediately run `devteam sprint-run prepare` as `references/cli-protocol.md` specifies. Never pass
parent session ids, child session ids or grant ids from prompt text. Its JSON record is the source
of truth for the orchestration id, base snapshot, graph revision, sprint states and operations.

## 3. Native fork and admission

Fill only the capacity returned by `sprint-run ready`. For each selected sprint:

1. Persist one fork intent before calling the native tool. The hook owns the identity chain.
2. Call `fork_thread` once with a worktree environment. A queued `clientThreadId` is not admission.
3. Capture successful fork observation. A failed/unconfirmed `wait_threads` response is discovery
   only; reconcile with `read_thread` and never create a duplicate fork for the same intent.
4. Resolve the generated checkout without starting implementation. Verify it shares the parent's
   Git common-dir. Run the supported linked-worktree bind/registry flow with the existing project
   identity; never overwrite registry identity. Verify `.codex/hooks.json`, `.codex/config.toml`
   and `.dev-team-agents/state-dir`, plus an observed hook receipt. Missing proof blocks the sprint.
5. Send only a read-only bootstrap when needed. SessionStart reads the bounded first regular-file
   line at the provider transcript path and verifies `session_meta`: hook id equals child id,
   `forked_from_id` equals the parent, and cwd equals the checkout.
6. Capture successful parent `read_thread(child)` with the same id/cwd. The fork observation,
   lineage and read may arrive in any order, but all three must reconcile before `sprint-run attach`.
7. Bootstrap the detached checkout onto its exclusive sprint branch at the recorded base head.
   Run `sprint-run admit` only after the adapter verifies thread, worktree, branch and start head.
8. Record a start intent, title the thread `Sprint <n> — <theme>`, then send the verified sprint
   scope and command. The approved orchestration permits messaging only its recorded children.

Do not hand off implementation or start child Autopilot until identity, hook and checkout proofs
complete. The child's first `devteam autopilot start` skips its plan, strategy and mode chooser only
when the PreToolUse session id, checkout snapshot and one-shot admission all match. A failure blocks
the sprint and is reported to the root; the child never falls back to attended questions. Record
the real child `run_id`; never mark it active before that record exists.

## 4. Event-driven supervision and integration

Use bounded `wait_threads` inside the active root task. Do not timer-poll or end with a promise to
monitor when no wait/host wakeup is pending. Never schedule an automation unless the user asks.
On an event, read the bounded result and reconcile it with the scheduler record and Git. Reported
success is insufficient: require exact reviewed head, required code/QA/security gates, scoped tests,
clean worktree and recorded quality evidence.

Before integration, refresh the base and approval revision. If the base advanced, follow the normal
rebase rule and repeat affected checks. Every integration consumes the matching trusted parent
claim; the selected mode determines whether a new user merge decision is needed. Merge only the
reviewed head, record the integrated commit, recompute readiness and fill capacity immediately.

An unresolved finding, spec drift, failed admission, worktree mismatch or conflict blocks that
sprint and descendants. Continue independent ready sprints. Apply recoverable in-scope fixes
through the responsible child; ask only when a real user decision remains.

## 5. Quiet root and native live state

With `sprint_progress_mode=quiet`:

- suppress routine root progress prose, per-step/round tables and unchanged narration;
- persist every transition in `sprint-run`;
- mirror only root phases in native `update_plan` (only one item may be `in_progress`);
- let each child mirror its sprint tasks in that child's native task list;
- speak only for decisions, actionable blockers, explicit status, required fallback or final result.

With `verbose`, report only meaningful dispatch, quality, integration and blocker transitions. It
does not permit polling narration or unsolicited per-step tables. Host notices, safety prompts and
tool errors are never suppressed.

Create at most one sidebar section owned by the orchestration record. Persist or reconcile its
native section id and move only recorded parent/child thread ids. On resume, inspect recent sections
and exact membership before creating one. Never reuse a same-named unrelated section, reorder
unrelated threads or change global grouping/sorting. UI projection failure never changes authority.

## 6. Resume and finish

On resume, load `sprint-run status` before creating anything. Reconcile stored thread, worktree,
branch, run id, reviewed head and integrated commit with native tools and Git. Reuse valid resources
and operation keys; never duplicate a fork, run or merge. Runtime status/timestamp edits may change
`revision` but not `approval_revision`; semantic approval or base drift requires revalidation.

The parent Stop hook continues only when the exact live parent grant has immediately dispatchable
or terminal reconciliation work. It stays stopped while children are active, caps repeated
no-progress continuations, and re-primes the same bounded state after compaction or resume.

Finish only when every in-scope sprint is integrated, explicitly blocked or cancelled. The final response
lists integrated sprints/commits, quality evidence, blocked/cancelled work and remaining decisions. Keep child
history available; archive only when the user explicitly selected that behavior.
