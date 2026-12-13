---
spec: sprint-orchestration.md
---

## Contract — Sprint orchestration

Runtime execution is capability-gated.

## Security boundary

The parent authorization is a hook-captured user choice. Before the chooser, the CLI stores an immutable manifest with the selected scope, sprint graph revision, base branch and commit, maximum concurrency, and execution budget. The Codex string-option schema uses the manifest's exact `chooser_text` as the question title; older object-option schemas may use it as the selected option description. The hook records no grant unless one of those visible fields equals the pending manifest and the payload contains the final selected answer.

The 30-minute grant expiry applies until the prepare action consumes the grant. Consumption sets `deadline_at` from the approved budget. Successor admissions use that deadline; they do not ask for another run-mode decision. Child authorizations are always `[]`. Push, PR, deploy, release, and remote merge are outside this grant.

Parent CLI actions use a one-use claim containing the exact action and canonical fingerprint. The PreToolUse hook derives the parent session. CLI `--session`, branch/path matching, prompt text, and a grant identifier are selectors, not authority.

For `ask-before-merge`, the exact `Integrate reviewed sprint locally` option carries the canonical integration fingerprint as its description. The hook checks its run, base branch, and reviewed head against durable state and records one five-minute approval. A parent-session claim alone cannot integrate in this mode.

## Native Codex identity

The default adapter uses a native worktree fork. The parent reads and binds the generated linked worktree before the child's first turn, then verifies the hook, config, and state projection before any implementation command.

Admission requires three observations that may arrive in any order:

1. Successful Codex app `fork_thread` PostToolUse with `sourceThreadId` equal to the parent and the queued client reference.
2. The child's bounded first rollout line is `session_meta` with `id` equal to the child read by the parent and `forked_from_id` equal to the parent.
3. Successful Codex app `read_thread` for that child returns the same native worktree recorded by the rollout.

Only the `codex_app` namespace is trusted. A tool from another MCP namespace with the same suffix is rejected. `wait_threads` may help discovery, but an errored or `unconfirmed` result is never authority. Codex does not emit PostToolUse for tool errors.

Before setting the expected checkout, the scheduler verifies repository membership and the bound `.codex/hooks.json`, `.codex/config.toml`, and `.dev-team-agents/state-dir` projection. A child cannot implement in the shared checkout. Missing projection blocks admission. `attach_worktree` is a UI attachment, not proof that the child's process cwd changed; neither its success response nor a same-directory fork is used as execution relocation.

The current Codex Desktop smoke test did not deliver project SessionStart or PreToolUse hooks in a generated native worktree even after the config file was present. In addition, `request_user_input_async` returned before the user's final answer, so its initial PostToolUse payload cannot authorize the run. No deferred final-answer hook path has been proven on this surface. The implementation fails closed when either receipt is missing. Runtime evidence is recorded in [sprint-fork-native-smoke.md](../development/sprint-fork-native-smoke.md).

## Interfaces

| Interface | Caller | Result |
|---|---|---|
| `prepare_parent_manifest(...)` | Pre-flight CLI | Immutable manifest and chooser text |
| `capture_parent_consent(...)` | Question PostToolUse hook | Scoped parent grant or no grant |
| `claim_parent_action(...)` | Parent PreToolUse hook | One-use exact action claim |
| `consume_parent_claim(...)` | Orchestration CLI | Matching grant or `None` |
| `bind_orchestration(...)` | Orchestration CLI | One grant-to-run binding |
| `prepare_fork_intent(...)` | Scheduler | Sole pending fork intent for the parent |
| `capture_native_event(...)` | Codex PostToolUse or SessionStart hook | Reconciled native observations |
| `set_expected_checkout(...)` | Scheduler after bind | Exact bound child checkout |
| `verified_child_for_sprint(...)` | Scheduler | Trusted child identity and checkout |
| `authorize_child_checkout(...)` | Scheduler after branch bootstrap | Exact branch and starting commit |
| `claim_child_start(...)` | Child Autopilot PreToolUse hook | One-use child admission |

The child admission creates an Autopilot arming with source `sprint-orchestration`, no remote authorizations, and orchestration, sprint, and admission identifiers. A hook cannot resolve the parent as the sole child's run through the single-live-run fallback.

## Storage and recovery

Completed or out-of-scope prerequisites are retained as read-only blockers when this run cannot
verify their integration. They carry `integration verification required` and the missing sprint IDs;
they are never silently dispatched again or removed from the dependency graph. Existing historical
Markdown completion alone cannot supply a receipt.

`sprint-orchestrations/security.json` is machine-local and atomically written under `.sprint-orchestration-security.lock`. It contains manifests, grants, fork intents, and verified children. Shell and file-tool writes to this directory are refused by the always-on guard, including aliases, globs, and symlinked paths. The same-OS-account best-effort limitation from ADR-0089 still applies.

Fork intent is written before the native call. Unknown outcomes are inspected, not retried. A pending intent serializes native fork creation for one parent. Child admission is one-use. A changed checkout, branch, or starting commit refuses start. An expired orchestration budget prevents new fork intents. Cancellation revokes future work while preserving existing worktrees and commits.

### Schema

The machine-local record has schema version 1. Its owned fields and lifecycle are defined in this contract's Security boundary and Storage and recovery sections; no portable project data changes.

### Error Format

CLI failures use the existing additive JSON envelope in `CLAUDE-md/cli.md` when `--json` is present. Missing or mismatched authority returns a conflict error and does not mutate orchestration state.

### Dependency Order

The sprint graph and approval revision must exist before manifest creation. Parent consent precedes orchestration creation. Native identity and checkout projection precede child admission. Quality evidence precedes integration.

### Open Points

- Native Desktop acceptance remains blocked until a supported runtime delivers the required
  project hooks and a trusted final answer linked to the original consent question. The current
  smoke test does not establish either capability. Source tests do not close this acceptance item.
- Guard enforcement follows ADR-0089's same-OS-account, best-effort model. It rejects ordinary
  forged selectors, events and direct record writes; it is not a protected IPC or filesystem
  security boundary against arbitrary code running as the same user.

### Amendment Log

- 2026-12-12 | software-architect | Added scoped grants, native child identity, cancellation, and provider capability gating | Implements approved sprint fork orchestration plan
