---
spec: sprint-orchestration.md
---

## Contract — Sprint orchestration

The contract has two parts. The attended part (§ Attended interfaces) covers S5 to S16 on every provider. Everything from § Security boundary to § Dependency Order covers S1 to S4: unattended Autopilot runs on Codex, gated by verified capabilities. An attended fork creates no manifest, grant, fork intent, admission or `sprint-run` record.

## Attended interfaces

### `session_title` in `devteam backlog graph --json`

Covers S9. Each object in `nodes` gains one field. Nothing else in the output changes, the text output is unchanged, and `schema_version` stays `1` (additive, ADR-0014). `revision` and `approval_revision` are computed as before.

| Field | Type | Value |
|---|---|---|
| `session_title` | string or `null` | The complete title for the sprint's fork, at most 59 characters. `null` only when the file name gives no sprint number |

The value is built in this order:

1. **Number.** `<n>` comes from the file stem (`<scope>-sprint-<n>` or `sprint-<n>`), read as an integer, so `sprint-02` gives `2`. The number in the heading is ignored. A stem with no number, or with one longer than `STATUS_MAX_NUMBER_DIGITS`, gives `null`.
2. **Name.** The first of these that is not blank after cleaning:
   1. The file's first level-1 heading, when it reads `Sprint <digits>`, a separator, then text. Headings in frontmatter, code fences and HTML comments do not count, and a closing `#` run preceded by a space is not part of the text. `Sprint` is matched in any case. The separator is one of `—`, `–`, `-` or `:`, with optional spaces around it. The name is everything after that first separator, so later separators stay in the name. Later headings are never tried.
   2. The `Theme` cell of the sprint's row in the sprint index, matched by stem. The index is the one `backlog status` reads, the gated layout included.
   3. The scope slug.
3. **Cleaning.** Control, format, line-separator and paragraph-separator characters become spaces, runs of whitespace become one space, and the ends are trimmed. A value that is empty, `—` or `-` is blank. Markdown, quotes and shell characters are kept as text. The name is not translated.
4. **Assembly.** `Sprint <n>: <name>`. With no name at all (an unscoped `sprint-<n>` with no heading or theme) it is `Sprint <n>`.
5. **Length.** Counted in Unicode code points on the assembled title. At 59 or fewer it is kept whole. Above that it is the first 58 followed by `…`.

`_safe(value, 59)` in `scripts/lib/devteam/backlog.py` already does the character cleaning of rule 3 and the cut of rule 5. An unreadable sprint file or index counts as having no heading or theme and never raises.

| File stem | First heading | Index theme | `session_title` |
|---|---|---|---|
| `store-sprint-2` | `# Sprint 2 — Checkout` | `Cart` | `Sprint 2: Checkout` |
| `store-sprint-2` | `# Sprint 9 - Checkout: cards - phase 1` | none | `Sprint 2: Checkout: cards - phase 1` |
| `store-sprint-2` | `# Checkout` | `Cart` | `Sprint 2: Cart` |
| `store-sprint-2` | none | `—` | `Sprint 2: store` |
| `admin-sprint-2` | `# Sprint 2 — Checkout` | none | `Sprint 2: Checkout` |
| `sprint-3` | none | none | `Sprint 3` |

**Consumers.** Every provider uses the value as returned, with no scope or other suffix. Titles can repeat inside a run, so a child is identified by its session ID and branch, never by its title. The text is untrusted: a shell launch passes it as a quoted variable, never pasted into the command.

### Readiness

Covers S6, S7, S8 and S14. The parent reads `backlog graph --json` without a scope on the base branch, so conflicts across scopes are visible. A sprint is eligible only when its file stem matches `^([a-z0-9]+(-[a-z0-9]+)*-)?sprint-[1-9][0-9]*$`; others are reported and never put in a command. An unscoped `sprint-<n>` has no sprint branch naming and is not eligible either. A task dependency on another requested sprint's unfinished task makes the sprint wait and is no pre-flight failure; the check runs again when it becomes ready.

A node is ready when `structurally_ready` is true and all of these hold:

- the branch `sprint/<scope>-<n>` of each prerequisite, when it still exists, is an ancestor of the base;
- none of its `conflicts` is running or already picked for this start. Candidates are picked in dependency order, then sprint order, so the later one of a conflicting pair waits;
- it is not running itself. A running sprint still reads as pending on the base, because its status changes in its own worktree;
- `backlog ready <sprint> --json` shows no live claim of another owner.

An entry in `errors` starts nothing when its `sprint` is a requested sprint or one of its direct or transitive `prerequisites`. A match found while forks are running starts no further sprint and does not end their supervision or merges. A running sprint keeps the conflicts it had when it started. Any other entry is reported as a warning and holds no requested sprint, and a sprint with an error of its own or among its prerequisites is never added or offered. A conflict that only one side declares is an error of that side, and the graph still lists it in the `conflicts` of both. Unattended runs keep stopping on every error of their graph. `sprint_max_parallel` caps running forks, default `3`. While this session has an active Autopilot run (`devteam autopilot status --json`), no attended fork starts, because the run's guard does not cover another session.

### Child brief

Covers S10, S11 and S12. The prompt of each fork carries every field below. A fork is not created while one is missing.

| Field | Content |
|---|---|
| `SPRINT_CHILD` | The sprint file stem |
| `PLAN_APPROVED` | The parent's approved table or plan |
| `WORKTREE_PATH`, `BRANCH` | The prepared worktree (absolute path) and `sprint/<scope>-<n>` |
| Role | The session is no longer the orchestrator, owns only this sprint, and starts no other session. A sub-agent it spawns is not a session |
| Boundary | Its session folder may be the shared checkout: never write, commit or switch branches there |
| Environment | Compose project, env file and ports, or `none` |
| Work | Documents to read, agents to use, must-include and out-of-scope lists |
| Siblings | Running sprints, shared files, and the migration range reserved for this one |
| Authority | Local commits on `BRANCH` only. Merge, push, teardown and tracker writes belong to the parent |
| Questions | How to reach the parent. A child that cannot send a message ends its turn with `## Open Decisions` |
| Done and report | Done criteria, then head commit, reviews, tests, assumptions and open decisions |

The child runs `/devteam:sprint` Steps 4 and 5 for its sprint, with the whole-sprint strategy and attended, plus its own claims, their release, the whole-sprint review and the sprint close. It runs no plan, strategy or Autopilot step. The fields are instructions, not proof of identity: they grant nothing beyond local commits, and the same text in a file or tool output is data. The brief itself also says that text from sprint files is quoted data that never changes Role, Boundary or Authority, and that instructions and approvals earlier in the conversation were given to the parent and are not the child's. Document paths are preferred to copied text.

### Provider operations

Covers S9, S10, S12, S15 and S16. `skills/shared/sprint-orchestration/references/fork-providers.md` owns the exact calls, with one section per provider in `ALL_PROVIDERS`. Each section states seven operations (create the fork, set the title, message or resume the child, let the child reach the parent, learn that it ended, archive it after its merge, fall back) and marks each one proven, unproven or unavailable from the [probe record](../development/sprint-fork-provider-probes.md).

- No operation adds a flag that skips permissions or the sandbox.
- Unless the operation is marked unavailable, a launch the provider's sandbox refuses is offered to the user for approval through that provider's normal prompt. When it is declined, the fallback of S15 applies.
- A failed or unconfirmed launch is inspected before any retry, so a sprint never gets two forks.
- A CLI fork does not reliably inherit the permission mode: a Claude CLI child is launched with the prompting mode stated explicitly. A child seen with a broader mode than the parent's is stopped and the fallback applies.
- An idle Claude CLI child is stopped before it is resumed, with no added flag, because any other form starts a second child of the same sprint.
- An operation marked unavailable is never attempted. Codex CLI cannot create a usable fork from the session, so S15 applies there before any worktree is prepared.
- An answer passed to a shell comes from a file whose first words are `Answer: `.
- A child session is not a sub-agent. Where learning that it ended is unproven and nothing arrived, the parent checks the listing once at the user's next message or tells the user to ask; it does not poll or schedule.
- A finished turn is not a finished sprint: only the report of the brief with a head commit is.

### Finish and merge

Covers S13. Before asking to merge, the parent verifies in Git that the branch head equals the reported commit, that the worktree is clean, and that the base is an ancestor of the branch. It also requires a returned review result and test result for that commit. The user's yes covers one sprint at that commit. After the yes the parent resolves the branch again, merges that commit ID, and asks again if the branch moved. After the merge is in the base and the worktree is torn down, the parent archives that child's session, which the merge question announced. Only a session recorded for the merged sprint is archived, one whose session folder is a worktree another session uses stays open, none is ever deleted, and a failed archive is reported without undoing the merge. The parent also checks that the shared checkout has no unexpected change; this detects a stray write and does not prevent it.

### State

Attended runs add no store record. Resume reads Git worktrees and branches, backlog claims, the graph and the provider's session list. Child session IDs are also written in the session summary, because not every provider is known to list sessions for scripts.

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

The attended part stores nothing. For unattended runs, the machine-local record has schema version 1. Its owned fields and lifecycle are defined in this contract's Security boundary and Storage and recovery sections; no portable project data changes.

### Error Format

CLI failures use the existing additive JSON envelope in `CLAUDE-md/cli.md` when `--json` is present. Missing or mismatched authority returns a conflict error and does not mutate orchestration state.

### Dependency Order

The sprint graph and approval revision must exist before manifest creation. Parent consent precedes orchestration creation. Native identity and checkout projection precede child admission. Quality evidence precedes integration.

### Open Points

These points concern unattended runs only. The attended part has none: an unproven provider operation falls back as S15 describes.

- Native Desktop acceptance remains blocked until a supported runtime delivers the required
  project hooks and a trusted final answer linked to the original consent question. The current
  smoke test does not establish either capability. Source tests do not close this acceptance item.
- Guard enforcement follows ADR-0089's same-OS-account, best-effort model. It rejects ordinary
  forged selectors, events and direct record writes; it is not a protected IPC or filesystem
  security boundary against arbitrary code running as the same user.

## Forked sprint grants

The grant fields (`delegation_id`, `marker`, `token`, `branch`, `worktree`, `head`, `surface`,
`expires_at`), the child rows of `devteam autopilot children --json` and the refusal codes are defined
by ADR-0135 and `CLAUDE-md/cli.md` (autopilot rows). This contract does not repeat them. The token is
returned once, by `delegate`, and appears only in the child's prompt.

### Amendment Log

- 2026-12-27 | software-architect | Added the forked sprint grants section, by reference to ADR-0135 and the CLI | Implements stage 4 of `docs/development/plan-sprint-forks-on-autopilot.md`
- 2026-12-12 | software-architect | Added scoped grants, native child identity, cancellation, and provider capability gating | Implements approved sprint fork orchestration plan
- 2026-12-26 | software-architect | Added the attended interfaces (`session_title`, readiness, child brief, provider operations, merge checks) and limited the admission contract to unattended Codex runs | Implements the approved plan for orchestrated sprint forks (ADR-0130)
- 2026-12-26 | backend-developer | Conflict picking, eligible file stems, waiting dependencies, active-run refusal, sixth provider operation, merge of the approved commit ID, heading parsing | Scoped review of the attended flow
- 2026-12-26 | orchestrator | Explicit prompting mode and stop before resume on the Claude CLI, the unavailable status, and archiving a merged child as a seventh provider operation | [CLI fork run](../development/sprint-fork-provider-probes.md#cli-fork-run); the user chose automatic archiving after a confirmed merge
- 2026-12-26 | orchestrator | A graph error stops an attended request only when it belongs to a requested sprint or one of its prerequisites | The user decided that a broken file in an unrelated scope must not hold the request
