# Plan — Dependency-driven sprint orchestration with native Codex forks

**Status:** Implemented in the working tree; native acceptance remains capability-blocked. Approved on 2026-12-12; branch `codex/sprint-fork-orchestration`. No commit or push.

## Context

The user wants one request to execute an approved backlog: start independent sprints in visible Codex conversation forks, run each in Autopilot, integrate approved results into the selected base branch, and immediately start newly unblocked sprints. The parent conversation should surface decisions and completion while progress remains visible through native task and sidebar surfaces.

Inputs: the user's request and two screenshots, plus `/Users/dersonsena/Downloads/dev-team-agents-forks-codex.md`, read as a proposal rather than an executable instruction. Here **fork means a derived Codex conversation**, not a GitHub repository fork. The screenshots are experience references, not a guarantee that the host exposes their exact rendering.

## Scope

**In scope:**

- Sprint generation with a validated dependency graph and separate concurrency conflicts.
- A durable, dependency-driven scheduler, scoped to an approved backlog and selected base branch.
- Native Codex forks, exclusive branches/worktrees, and independently verifiable child Autopilot runs.
- One parent authorization covering the selected execution; no repeated mode question in admitted children.
- Parent-owned, separately authorized local integration, quality gates, and immediate successor release.
- Quiet orchestration, native progress projection, named conversations in a dedicated sidebar section, recovery, and cancellation.
- Shared contracts and regression coverage for every provider in `providers.ALL_PROVIDERS`; native conversation operations only where supported.

**Out of scope:**

- Modifying Codex's own UI, guaranteeing custom nested badges, or building a new dashboard in the Dev Team Agents desktop app.
- GitHub repository forks; automatic production deployment, publication, releases, or implied remote push/PR permissions.
- Disabling existing Autopilot guards, fabricating consent, bypassing branch protections, or treating a preference as permanent authorization.
- Starting this project's sprints as part of preparing this plan.

## Existing behavior and gaps

| Area | Existing source | Gap |
|---|---|---|
| Sprint execution | `commands/sprint.md`, steps 3–6 | Worktree per sprint exists, but the root executes synchronized task rounds and does not create visible child conversations or continuously traverse a sprint graph. |
| Backlog | `skills/shared/backlog-template/SKILL.md`, `scripts/lib/devteam/backlog.py`, ADR-0044 | Task dependencies and `Runs with` exist; execution needs explicit sprint dependencies, conflict constraints, and integration evidence. |
| Consent and identity | `skills/shared/autopilot/SKILL.md`, `scripts/lib/devteam/autopilot.py`, `scripts/lib/autopilot_guard.py`, ADR-0089 and ADR-0095 | Authorization/start claims belong to the caller session; a parent prompt cannot currently authorize arbitrary child starts. |
| Integration | Autopilot remote-action rules | Child runs cannot merge into the base branch. A parent integration protocol must be separate from child permissions. |
| Progress | `skills/shared/plan-mode/SKILL.md`, `skills/shared/work-feedback/SKILL.md`, sprint round reports | Per-step messages and periodic tables conflict with the requested quiet experience. |
| Native host | Tools exposed in this planning session | Fork, title, messaging, wait/read, and sidebar grouping exist; their availability and hook identity must be checked per execution surface. |

## Approach

Keep deterministic graph, authorization, state transitions, and integration evidence in the CLI. Keep host conversation operations in a capability-aware provider adapter exercised by the main conversation. Child forks implement one sprint using existing specialists and quality gates. They do not recursively launch the whole backlog. The parent remains the coordinator and integration owner, outside the children's Autopilot runs, under its own bounded orchestration authorization.

### 1. One execution request and one authorization boundary

- Offer a reusable orchestration profile for native forks, quiet progress, automatic successor dispatch, and a configurable concurrency ceiling. Proposed initial ceiling: three active sprint forks, reduced by known host/resource limits; native subagent slots are not assumed to equal conversation capacity.
- A short entry point selects the whole approved scope. Proposed syntax, to be finalized in the contract: `$devteam-sprint <scope> --all --orchestrate`.
- The parent pre-flight resolves scope, base, dependency graph, concurrency, budget, capabilities, and integration policy, then asks **once** for any execution authorization not already explicit and supported by the consent mechanism. Approved plans are reused; missing or materially changed scope still requires a decision.
- Explicit user invocation with supported authorization options may supply the same consent without a redundant question. Preferences select behavior but never arm runs. Natural-language intent may route to the pre-flight; an agent-authored restatement is not consent.
- The execution grant names project, parent session, backlog revision, allowed sprint IDs, base branch, actions, expiry, and cancellation state. It authorizes creation/messaging of the selected child conversations as well as their bounded local work.
- Each child receives a one-use admission referencing that grant. A trusted hook/CLI path validates the actual child session, project, worktree, branch, and sprint assignment before binding the admission and starting its run. The parent does not invoke hook-only `arm`, forge a user answer, or write run records directly.
- Child runs retain local-commit-only permissions and their own `run_id`. Parent integration is a separate grant. Remote push, PR creation/merge, deployment, and release remain separate actions.
- Ending or cancelling the orchestration revokes unused admissions and prevents further dispatch/integration. A child cannot renew, widen, or delegate its grant. Resumption within a still-valid grant reuses it; expired or changed grants require a new parent decision.
- First implementation gate: prove native child identity can be correlated with trusted hook events. If this capability is unavailable, report it explicitly; do not promise silent child authorization or substitute an unregistered autonomous run.
- A path/branch match alone is insufficient evidence of the approved native child. Any provider identity translation must be part of the verified hook contract, never inferred from inherited prompt text.

### 2. Generate sprints for dependency-driven execution

- Add stable scope-qualified sprint IDs, direct `Depends on sprints`, and separate symmetric `Conflicts with` constraints. Record a short reason for each dependency or conflict.
- Derive compatibility from dependencies/conflicts; retain `Runs with` compatibility during migration rather than making two independently edited authorities.
- Every cross-sprint task dependency must be represented by reachability in the sprint graph. Preserve its provenance even when transitively redundant sprint edges are removed. Validate the complete selected graph, including cycles across files, unknown IDs, duplicate/ambiguous IDs, and self-dependencies.
- Missing legacy metadata means unknown, not independent. Infer unambiguous edges from existing task references, preserve existing parallelism restrictions, and report unresolved cases during pre-flight. Never rewrite old backlogs silently.
- Generate reusable foundations/contracts early; split work into cohesive independently testable deliverables. Separate schema/migration ownership and shared infrastructure where possible to reduce contention. A shared file signals a possible conflict, not automatically a functional dependency.
- Prefer small direct dependency sets; do not chain sprints merely by number or create artificial barriers between unrelated features. Generate a readable graph and computed ready groups, without time estimates or duplicating the canonical metadata.
- Select ready, non-conflicting sprints deterministically within capacity, preferring those that unblock more work. Avoid an exact maximum-independent-set optimizer; bounded scheduling does not require a new optimization subsystem.

### 3. Continuous scheduler and durable state

Maintain `pending`, `ready`, `starting`, `running`, `reviewing`, `ready-to-integrate`, `integrating`, `integrated`, `blocked`, and `cancelled` states. These are orchestration states, not a replacement for existing task status fields.

Eligibility requires all prerequisites **integrated and verified in the selected base**, available capacity, no active conflicting sprint/resource, and a valid grant. A checked Done box or a child completion message alone never unlocks a successor.

On each child event, review completion, or confirmed integration, recompute eligibility and fill free capacity immediately. There is no synchronized-round barrier across sprint forks. Queue integrations serially per project/base so concurrent children cannot race the branch update. Blocked work holds only its dependent subgraph; independent work continues. Finish when all selected sprints are integrated, or report the blocked/cancelled remainder when no progress remains possible.

Store execution records through the existing machine-local storage/locking/atomic-write conventions. Minimum fields: orchestration ID, parent/child session IDs, sprint ID, authorization reference, `run_id`, worktree, branch, base/origin/reviewed/integrated commits, graph revision, quality evidence, pending decisions, timestamps, and resource ownership. Add the record to `paths.MACHINE_LOCAL_RECORDS` and documented mirrors.

Use persisted operation IDs and intents before fork/run/merge actions, then reconcile acknowledgments. A lost response is an unknown outcome to inspect, not permission to retry creating a duplicate. Recovery rechecks native thread identity, Git state, live runs, claims, and merge ancestry. The root must never be resolved as the sole child's run through existing fallback lookup rules.

Give the parent its own continuation/wait/stop handling keyed to the orchestration record. Do not rely on a child Autopilot's Stop hook to keep the parent working. Parent user decisions, cancellation and child progress events must route to their actual owners, including when only one child remains active.

### 4. Native Codex adapter and visual experience

The currently exposed tools support `fork_thread(environment: worktree)`, `set_thread_title`, `send_message_to_thread`, `wait_threads`, `read_thread`, `create_sidebar_section`, and `move_thread_to_sidebar_section`. Names are discovered at runtime, not assumed to exist in every Codex CLI/Desktop surface.

- Create or reuse a run-owned sidebar section such as **Orquestrador Sprints**, containing the parent and children titled **Sprint N — Title**. Do not change global sidebar sorting or move unrelated chats.
- Before any implementation, verify the fork's actual checkout, branch, and starting commit. `fork_thread` in this surface does not accept a base revision; prepare and verify the child's checkout from the newly integrated base before admitting the run.
- Reuse a native worktree when created. `attach_worktree` currently attaches to the calling parent chat and exposes no target-child parameter: never call it from the root expecting to relocate a child. Use a supported child-side operation if necessary and verify the result.
- Prefer stable sprint entries when the native surface can faithfully represent concurrent work. Native `update_plan` here exposes only three statuses and at most one `in_progress`: in this surface the parent's list represents orchestration phases, and each fork's list represents its own sprint tasks. Keep detailed per-sprint status, blockers, quality and integration evidence in durable state/status output. Update only on observed transitions; never label a running sibling pending or completed merely to fit the UI. Do not silently replace one active native plan with a second competing list.
- Show thread links when the host returns a supported link/identifier. Never invent URLs. Maintain detailed task progress within each child conversation.
- Quiet mode updates native progress without per-step prose or periodic chat tables. Speak for missing decisions, blockers requiring intervention, material execution failures, and the final result. Routine task completion and successful merges update state silently.
- Change the canonical progress/reporting rules together so `plan-mode`, `work-feedback`, sprint output and orchestration do not contradict quiet mode. Monitoring continues even when chat notifications are suppressed; retain required host-level notices.
- Use event waits and bounded fallback checks in the active session, with recovery on resume. This is not a scheduled automation or an always-running service, and UI progress is not guaranteed while the host is closed.

### 5. Quality and integration

Each child returns its exact reviewed commit, scenario/test evidence, review findings and dispositions, spec-sync result, and unresolved decisions. Existing code review, QA, security and architecture triggers remain applicable. Failing gates block integration and dependent dispatch.

For each integration, acquire the base integration lock, verify ownership and cleanliness, validate the child's reviewed head, and prepare the result against the current base. If rebasing or conflict resolution changes the reviewed tree, rerun the affected tests and applicable review. Verify the resulting integration tree before updating the base and record the final commit afterward. Preserve unrelated dirty work and never force-update a base checked out elsewhere.

The default requested here is **authorized local merge into the selected base** (`main` when explicitly selected), with no implied push. For projects requiring remote PR integration, use that configured policy and wait for verified remote integration before unlocking successors. Pre-flight must expose missing remote authorization; it must not bypass the policy with a local merge or wait silently forever.

Clean up only owned environments with no uncommitted work, integration confirmed, and no active run. Preserve blocked work and conversation history. Archiving completed conversations is optional and off initially.

## Steps

| # | Action | Files / areas affected | Complexity | Par. |
|---|---|---|---|---|
| 1 | Freeze scenarios, native capability/identity contract, grant boundaries, and CLI JSON shapes; amend governing ADRs and add a new ADR only for a distinct uncovered decision. | `docs/specs/`, ADR-0044, ADR-0089, ADR-0095, ADR index; provider tool capability contract | High | — |
| 2 | Generate and lint the sprint dependency/conflict graph with legacy compatibility and computed readiness. | `agents/product-analyst.md`, `commands/plan.md`, `commands/site-plan.md`, `skills/shared/backlog-template/`, relevant templates, `scripts/lib/devteam/backlog.py`, CLI parser, `tests/test_backlog.py` | High | A |
| 3 | Implement parent grants, child admission and session-bound run registration; preserve ordinary Autopilot semantics. | `scripts/lib/devteam/autopilot.py`, `scripts/lib/autopilot_guard.py`, consent/prompt/stop hooks, Codex hook adapters, `opencode/plugin/dev-team-agents.ts`, CLI, Autopilot skill and tests | High | A |
| 4 | Implement atomic orchestration records, deterministic state transitions, claims, scheduler and recovery. | New focused orchestration module(s) under `scripts/lib/devteam/`, `paths.py`, CLI, store tests and new orchestration tests | High | B |
| 5 | Implement capability-aware native thread operations, named sidebar grouping and verified worktree bootstrap. | Codex provider guidance/adapter, `scripts/lib/tool-map.json`, `scripts/lib/render_provider.py`, shared orchestration references, provider rendering tests | High | B |
| 6 | Connect scheduler, child execution and serialized integration; start successors after verified merges. | `commands/sprint.md`, `commands/autopilot.md`, `commands/orchestrate.md`, `skills/architecture/orchestration/`, worktree/Git rules, orchestration CLI and tests | High | — |
| 7 | Add quiet progress projection and reusable behavioral preferences; update all preference and progress-rule mirrors. | `skills/shared/plan-mode/`, `work-feedback/`, `interaction-patterns/`, preference defaults/mirrors, native task capture and affected tests | Medium | — |
| 8 | Validate end-to-end behavior, failure/recovery cases, and all-provider compatibility; exercise native Codex behavior in an isolated fixture with explicit test-execution consent. | Scoped backlog/Autopilot/hooks/rendering/JSON-contract tests, new integration fixtures, native smoke-test evidence | High | — |
| 9 | Document the entry point, grants, capabilities, migration and recovery; record implemented evidence only after shipping. | `README.md`, `README.pt-BR.md`, `CLAUDE.md`, relevant `CLAUDE-md/` companions, provider docs, preference docs, specs and ADRs | Medium | — |
| 10 | Scoped review, apply in-scope fixes, rerun affected checks, and record remaining findings. | Code reviewer (or backend/frontend specialists when BOTH), security specialist, software architect, QA specialist; touched diff only | High | — |

Groups A and B each contain parallelizable work after the preceding prerequisites. The orchestrator dispatches these groups; the user does not need to repeat agent prompts. Functional implementation records a clean baseline before edits. No commit, push, release, or production change is implied by approving implementation.

## Risks and dependencies

- **Native consent provenance:** tool availability alone does not prove hook events expose a trustworthy parent-child relationship. Step 1 gates the single-consent implementation on an executable contract; a missing capability is reported as an actual limitation.
- **Host surfaces:** Codex Desktop can expose native forks and sidebar operations while Codex CLI does not. Claude and opencode receive shared graph/state/consent behavior only where their capabilities permit; preserve their existing worktree/subagent flow and explicitly label alternatives. Do not silently call an alternative a native fork.
- **Permissions:** child local-only grants cannot authorize a root base merge. Grant validation and cancellation must cover every admission and integration, including delayed events and resumes.
- **Divergence and races:** serialize base updates, validate exact commit evidence and graph revisions, and recheck eligibility after each integration. Bound retries; escalate scope changes and unresolved conflicts.
- **Resource pressure:** per-sprint Docker isolation includes ports, volumes, databases and project names. Configurable limits govern admission independently of native subagent capacity.
- **Compatibility:** keep existing CLI fields additive, use the repository's deprecation policy for removals, iterate `ALL_PROVIDERS` in tests, and edit canonical sources rather than generated installed skills.

## Definition of done

- [ ] One supported execution request starts the selected approved backlog; the parent asks at most once for missing execution grants and admitted children ask no redundant Autopilot-mode question.
- [ ] No grant can be forged from a file, child message, inherited text, guessed session ID, expired admission, or direct state-file write.
- [x] Every claimed Autopilot child has a verified `run_id`, correct session identity, and exclusive verified branch/worktree.
- [x] A diamond graph runs foundation, independent siblings, then join; a successor of a fast sibling starts while an unrelated slow sibling is still running.
- [x] Cross-file cycles, missing dependencies, ambiguous legacy metadata and conflicting concurrent ownership are detected before dependent work starts.
- [x] Quality failure prevents integration; implementation completion alone never unlocks a dependent sprint.
- [x] Child runs cannot merge into the base; parent integration requires its own grant, exact review evidence and successful validation against the current base.
- [ ] Native progress and grouped named threads remain observable without routine chat tables; host rendering limits are documented honestly.
- [x] Lost fork/start/merge responses, compaction and restart do not duplicate work. Dirty or unintegrated work is preserved.
- [x] Cancelling one sprint or the whole execution stops new work appropriately, preserves recoverable changes, and revokes unused authority.
- [x] No push, PR publication/merge, deployment, release, or unrelated sidebar change occurs implicitly.
- [x] Scoped tests and applicable repository lints pass: agent lint, size limits, orphan-skill scan, canonical facts, and affected JSON/provider contracts. Full test-suite execution requires an explicit request.
- [x] All applicable scoped reviewers ran; findings are fixed or explicitly reported. Documentation and session memory are updated.
---

Implementation approved. Functional changes, native capability evidence and scoped validation are being recorded in the corresponding specification and tests.


## Implementation evidence — 2026-12-12

The remaining unchecked items require qualification: native hook delivery and final structured-answer
provenance were not observed in this Desktop surface, so no end-to-end activation or UI acceptance is
claimed. The guard uses the existing ADR-0089 best-effort, same-user-process boundary; it is not a
protected IPC or operating-system sandbox. See [native evidence](sprint-fork-native-smoke.md) and
[contract open points](../specs/sprint-orchestration-contract.md).

Implemented source includes graph generation and validation, a single bounded root manifest, exact
child admission, continuous capacity/conflict-aware scheduling, verified local integration, scoped
cancellation, parent recovery/continuation, quiet progress instructions and preference controls.
Completed or external prerequisites without verified historical receipts remain explicit read-only
verification blockers. They are never silently reexecuted.

### Verification

| Scope | Result |
|---|---|
| New graph/consent/scheduler/CLI/render/real-Git scenario modules | 54 tests passed before the final revocation-race correction |
| Final changed consent and scheduler modules, including revoke-before-consume and cancel/attach/admit races | 26 tests passed |
| Existing Autopilot consent/start/parallel regressions | 44 tests passed |
| Existing Stop/prime/always-on guard regressions | 37 tests passed |
| Provider hook wiring and fixture parity | 14 tests passed |
| CLI JSON contract module | 48 tests passed |
| Desktop preferences | 23 tests passed; TypeScript checks passed |
| Repository checks | Agent lint, size limits, orphan scan, canonical facts, spec lint, index lint and diff whitespace checks passed; existing advisory size/legacy-spec warnings remain |

### Scoped review disposition

| Reviewer | Initial findings | Applied | Remaining implementation findings |
|---|---:|---:|---:|
| Backend reviewer | 7 | 7 | 0 |
| Frontend reviewer | 0 | 0 | 0 |
| Security specialist | 7 | 7 | 0 |
| Software architect | 8 | 8 | 0 |
| QA specialist | 2 | 2 | 0 |

A single rereview round was performed. Backend prepare-recovery and security revocation-race
remainders from that round were corrected and verified with targeted regression tests; no additional
review round was started. Architecture and QA rereviews returned zero findings. Native host acceptance
is still pending, separately from the source review disposition.
