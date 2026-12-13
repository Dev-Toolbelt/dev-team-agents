# Native sprint fork smoke checks

> Historical snapshot (2026-12-12). Current procedure: [sprint-orchestration](../../skills/shared/sprint-orchestration/SKILL.md). These observations describe this Codex Desktop session, not every Codex installation.

## Scope

Three diagnostic conversations were derived from the implementation conversation. They performed
read-only identity/directory checks and one worktree-attachment check. No sprint implementation,
Autopilot activation, project commit, base merge or remote action was performed by these probes.
The hook probe wrote only a temporary diagnostic configuration in its own generated worktree and
a temporary logger that recorded session ID, event name, cwd and tool name.

## Observed results

| Check | Actual result | Consequence |
|---|---|---|
| Native fork with `environment: worktree` | Successful queued response with a `clientThreadId`, parent `sourceThreadId` and null `threadId` | Persist the pending operation; do not invent a child ID or create another fork on a delayed acknowledgment. |
| Wait by queued client ID | Returned the real child ID with `status: unconfirmed` and `isError: true`, including after the child later completed a turn | This response can guide discovery but cannot be required as a successful PostToolUse identity event. |
| Read child metadata | Successful response with an existing idle child and an isolated worktree cwd | Native creation is real even when its initial turn is unconfirmed. |
| Execute read-only command in native worktree child | Default cwd and Git toplevel both equal the generated worktree; Git starts at detached HEAD | Verify and bootstrap the sprint branch before implementation. |
| Compare native ID and session identity | Native child ID, `CODEX_THREAD_ID`, `CODEX_SESSION_ID` and provider rollout `session_meta.id` match | Exact native/session ID comparison is feasible in this observed environment; environment-variable prose alone is not consent. |
| Inspect provider session metadata | `forked_from_id` equals the parent native ID and `cwd` equals the generated worktree | A provider hook with a trustworthy transcript path can validate lineage without guessing from a directory. |
| Native fork with `environment: same-directory` | Successful synchronous response with the real child ID and parent ID; child remains idle in the main checkout | Synchronous identity does not provide filesystem isolation. |
| Child-side `attach_worktree` to a fresh linked checkout | Returned `type: attached` without a pending operation | This return alone does not prove execution moved. |
| Directory after attachment | Native metadata and default shell cwd remain the main checkout, both in the current turn and the next | Do not substitute attachment for native worktree execution or permit implementation in the shared checkout. |
| Native worktree bind artifacts | Generated worktree initially lacks `.codex/hooks.json`, `.codex/config.toml` and the state-dir pointer | Preflight must verify actual hook readiness rather than assuming ignored bind artifacts were copied. |
| Local hook logger installed before the first child turn | The child executed in its isolated cwd, but neither configured SessionStart nor PreToolUse logger produced an event | This session does not establish end-to-end local-hook delivery. Snapshot timing, hook trust/configuration or runtime support may account for it; the cause was not proven. |

## What is and is not validated

Native fork creation, metadata discovery, independent execution cwd, exact native/session identity,
and the attachment limitation were exercised against real tools. The local hook-dependent admission
path was **not validated end to end** in this Desktop session. Source fixture/unit/integration tests
must be reported separately from this live result.

The supported orchestration flow must require observed hook receipts and fail closed when they are
absent. It must report one actionable parent-side limitation, preserve the worktree, and avoid
claiming a registered Autopilot run or asking every child to choose a mode.

The exposed `request_user_input_async` tool returns before the final user answer arrives. Its
initial tool result is therefore not a consent receipt. Tests of question titles and string options
validate parsing only; this session did not establish a trusted deferred-answer hook. A compatible
runtime must deliver the final answer with its original question provenance before a grant exists.

Codex's documented tool-dispatch implementation suppresses a PostToolUse payload for failed
function results. This reinforces why the errored queued wait cannot be treated as a successful
capture event. See the [Codex tool registry](https://github.com/openai/codex/blob/main/codex-rs/core/src/tools/registry.rs)
and [hook documentation](https://developers.openai.com/codex/hooks).

## Acceptance follow-up

On an installation running the updated hooks, verify one real scoped user choice, captured native
fork/lineage metadata, a child admission and a registered local-only Autopilot run. Then exercise a
small isolated sprint DAG and verify that its successor starts only after the approved commit is
integrated. Until that check succeeds, do not advertise native hook compatibility for the tested host
merely because its tool names and configuration files exist.
