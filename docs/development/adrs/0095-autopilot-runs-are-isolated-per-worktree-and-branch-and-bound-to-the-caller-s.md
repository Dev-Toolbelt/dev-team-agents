# ADR-0095: Autopilot runs are isolated per worktree and branch and bound to the caller's session by a guard-stamped claim

**Date:** 2026-12-05  
**Status:** Accepted  
**Deciders:** dev-team-agents maintainers  
**Amends:** [ADR-0089](0089-an-attended-session-can-run-on-autopilot-questions-are-deferred-to-a-log-and-unsafe-work-is-parked.md) (sections 5 and 10, recorded in section 18: one run per project, which arming `start` consumes, how a run is found), [ADR-0078](0078-notification-titles-and-click-actions-are-chosen-by-the-desktop-app-from-the-notification-code.md) (decision 2: the notification record may carry the optional `run_id` and `branch` keys)  
**Amended by:** [ADR-0135](0135-one-autopilot-consent-reaches-forked-sprint-sessions-through-one-use-grants.md) (a delegated child may hold its parent's branch and worktree; a delegated worktree then resolves to two runs, so parent and child pass `--run`)  
**Relates to:** [ADR-0061](0061-the-sprint-is-the-isolation-unit-and-independent-sprints-run-in-parallel.md) (sprints run in parallel worktrees), [ADR-0043](0043-hook-launcher-refuses-hooks-from-a-nested-checkout-outside-the-project-repository.md) (a worktree loads its hook scripts from the main checkout), [ADR-0044](0044-the-sprint-backlog-is-read-as-a-graph-by-the-cli-with-machine-local-expiring-claims-and-a-post-compaction-prime.md) (backlog claims), [ADR-0014](0014-store-schemas-as-the-normative-write-gate-and-the-json-contract-deprecation-policy.md) (`--json` compatibility)  
**Applies to:** `scripts/lib/devteam/autopilot.py`, `scripts/lib/autopilot_guard.py`, `scripts/lib/devteam/cli.py`

## Context

ADR-0089 allows one live autopilot run per project. `start` refuses `run_active` while any run of the project is active or paused, consumes the project's one unexpired arming, and reports a conflict when there is more than one. Hooks and agent verbs find the run by scanning the ten newest run directories.

That model breaks once the user works in parallel. ADR-0061 runs independent sprints in their own worktrees, and the user often keeps two sessions open on one project, each on its own branch. A second session cannot start a run while the first is live, although the two touch different branches and worktrees. With two armed sessions, `start` cannot tell which arming belongs to its caller, so it refuses both.

Two facts constrain the fix:

- The agent has no trusted source for its own session id. Whatever `start` is told about the caller, the agent wrote it.
- Hooks see the session id in the payload the provider sends. A hook can vouch for the caller where the agent cannot.

## Decision

### 1. Several live runs per project, isolated by branch and worktree

`start` refuses `run_active` only when a live run already holds one of the new run's branches or one of its worktree realpaths. Every `--branch`/`--worktree` pair of a multi-branch sprint run counts, on both sides. Two runs on different branches in different worktrees coexist.

### 2. The guard stamps a claim; `start` consumes only a claimed arming

When the PreToolUse guard sees a `devteam autopilot start` call, and only when the payload's session already has a live arming, it writes `claim: {ts, path}` into that session's `armed/<session>.json`, under the hook lock. `path` is the realpath of the checkout top of `--path` (a relative one is read against the payload's cwd), or of the cwd when `--path` is absent.

`start` picks the arming whose claim is fresh (60 s or less) and names its own path. With no such claim it refuses `not_claimed`, also when only one arming exists. The guard stamps it last: only after every other refusal of that call (the shape and owner checks, the plain-command check, the in-run rules) has passed. Every `start` attempt clears the claim on every exit path, including a usage error raised before it takes the lock (a bad `--command`, a missing `--step`, a bad budget), so a claim serves one attempt: a refused `start` needs a new call, which the guard stamps again. A PreToolUse sub-hook that runs after the guard can still refuse a call whose claim is already stamped; the 60 s TTL bounds that case. This is a user decision: the claim is the one input the agent cannot forge, because only a hook that read the provider's session id writes it. `ambiguous_arming` remains only for two fresh claims on the same path.

A sub-agent's `start` is denied, by the same sub-agent marks (`SUBAGENT_FIELDS`) the guard applies to `wait` (ADR-0089 § 17).

### 3. Run resolution

| Caller | Order | When nothing matches |
|--------|-------|----------------------|
| Hooks | The payload's session ids; with no matching id, the run whose worktree contains the cwd; then the single live run | Do nothing |
| Agent verbs | `--run <id>` (always passed after `start`; `prime` restates it); then the run whose worktree is `--path`; then the single live run | Refuse `ambiguous_run` |

The guard's run-ownership check covers `wait`, `end`, `step`, `defer`, `note`, `park`, `push`, `merge` and `draft-pr`: it refuses the call when it comes from another session or from a sub-agent.

### 4. Bounded scan and expired runs

The scan of the ten newest run directories is replaced by a scan of every run directory written within the 24 h hard maximum. A run older than that cannot be live, so the bound holds however many runs exist side by side.

A run past `started_at + hard_max_hours` is never resolved and never delivers: the resolver skips it, and `push`, `merge` and `draft-pr` refuse it. `start` and `status` sweep such runs and end them as `expired`, which queues `autopilot.finished`, so a run whose session died without a final Stop no longer holds its branch and worktree against a new `start`.

### 4a. Guard hardening (review of 2026-12-05)

The guard checks the shape of every call to a run-owned verb or to `start` on the normalized text, and refuses it when:

| Shape | Why |
|-------|-----|
| `--run` or `--path` appears more than once | The CLI keeps the last value and the guard could read another. Two values let a call pass the check on one run and act on another |
| `--run` names an id that is not a live run of this project | The ownership check has no run to compare the session with |
| `cd`, `pushd` or `env -C` comes before the verb on the same line | The CLI would run in a directory other than the one the guard resolved the run from |
| `--path` resolves outside the project | Path resolution must not reach another project's runs |
| A run-owned verb or `start` is in a shell line that is not one plain command: a `$` or a backtick anywhere, `;`, `&&`, `||`, a pipe, a newline or a subshell joining another command, the call inside a quoted string (`bash -c`, `eval`), or a wrapper ahead of `devteam` (`env -iC dir`, `sudo -D dir`) | The guard reads the text with the quotes stripped while the CLI gets the shell-expanded words, so `R=--run; ... $R <id>`, `$'--run'` or a directory change the guard's `cd` match misses would make it judge another run than the one acted on. The accepted form is one plain command with literal arguments (redirects such as `2>&1` are fine) |

`start` must name the run's worktree: the claim records the realpath of the checkout top of `--path`, so an absolute `--path` is recommended, and a relative or missing one is read against the payload's cwd, which then has to be that worktree. A `cd` in the same call is refused, so the cwd the guard sees is the one the CLI gets.

The fail-closed branch that names a run-owned verb after an unparsable wrapper reads the verb in the subcommand position only: the first non-option word after `autopilot` (`--path` and `--run` take their value). `devteam autopilot status; git push` names none. A python segment that reads its program from stdin, or any segment a pipe feeds into python, makes the python-reach check judge the whole line, since the program text sits in another segment.

The records directory is matched as a path component named exactly `autopilot-runs`, not as a substring. A substring match refused edits to this ADR, whose file name starts with `0095-autopilot-runs-`. The name is matched case-folded and without Unicode format characters, and a relative path of an Edit call is resolved against both the payload's cwd and the project root (2026-12-15).

### 5. `--json` changes are additive

- `status` gains `runs: [...]` and keeps `run` (the resolved run, as before).
- `start` and `prime` emit `run_id`.
- The `autopilot.finished` notice carries `run_id` and `branch`, as optional keys of the notification record (`notifications.OPTIONAL_KEYS`). This amends ADR-0078 decision 2; the desktop app still picks the title and the click action from `code` alone.

Nothing is removed or renamed (ADR-0014).

### 6. Typed commands still arm

A typed `/devteam:architect`, `/devteam:sprint` or `/devteam:fullstack` still arms the session (a user decision). A stray arming no longer blocks another session, since `start` consumes only a claimed one, and it expires after 30 minutes.

### 7. Orchestrated children require native identity and an exact checkout

A sprint child cannot use the single-live-run fallback. Its hook session must equal the Codex child identity reconciled from a successful `codex_app` fork result, the child's first `session_meta` record with the expected `forked_from_id`, and a successful parent `read_thread` of the same generated worktree. These observations may arrive in any order. A path, branch, prompt marker, CLI session argument, or another MCP namespace with the same tool suffix is not identity evidence.

Codex native worktree forks may return their child ID only through an errored `wait_threads` result, for which Codex emits no PostToolUse. The parent therefore reads the exact child rollout by ID and only its bounded first regular-file line. Before the child's first turn, the generated linked worktree must reuse the project identity and have its hook, config, and state projection. Missing projection or missing runtime hook receipt blocks admission.

`attach_worktree` is not an execution relocation primitive: a successful attachment did not change the child thread's cwd or Git top-level in the verified Codex Desktop behavior. A same-directory fork plus attachment is therefore not accepted as worktree isolation.

The observed provider behavior and missing native-worktree hook receipt are recorded in [the native smoke record](../sprint-fork-native-smoke.md). A surface without the required hook receipt fails closed.

Admission is revalidated under the sprint-consent lock immediately before `start` creates the run,
with the Autopilot run lock acquired second. Cancellation takes the same lock order, revokes ready,
admitted and started children, then ends matching active local-only runs. Thus a child cannot retain
authority after a cancellation wins the admission/start race.

### Out of scope

- Docker stacks: already per checkout (ADR-0081, ADR-0085).
- Backlog claims: already per task (ADR-0044).
- Per-run locks: the store lock still serializes run writes.
- The desktop app: it has no autopilot consumer today.

## Consequences

### Positive
- Parallel sessions and parallel sprint worktrees can each run on autopilot.
- `start` binds to the caller's own arming through a value only a hook writes, so one session cannot consume another session's consent or its authorizations.
- Hooks and agent verbs act on the right run when several are live, and refuse instead of guessing.

### Negative
- `start` needs a PreToolUse hook that sees the call. A provider that skips PreToolUse for a shell call writes no claim, so its `start` refuses `not_claimed` (known limit).
- A `start` that reaches the CLI more than 60 s after the guard saw it refuses `not_claimed`; the agent runs `start` again.
- Every agent verb after `start` carries `--run <id>`. A skill or command that drops it falls back to path resolution and may refuse `ambiguous_run`.

### Neutral
- With a single live run, hooks and verbs behave as before through the single-run fallback; only `start` now requires the claim.
- The guard writes one more field into a hook-owned record; the agent still cannot write `armed/` (ADR-0089 § 4).

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Claude Code `updatedInput` to add the session id to the `start` call | No confirmed Codex equivalent, so it fails provider parity |
| Match the arming's cwd to `start --path` | A sprint arms in the main checkout and starts in a worktree; the paths differ by design |
| A nonce the arming hook hands to the agent | Depends on hint delivery reaching the model, and the nonce leaks into sub-agent prompts, where a sub-agent could replay it |
| Accept the single arming when only one exists | The agent cannot show the arming is its own session's; a second session arming in between would change which one is consumed |
| Keep one run per project | Blocks ADR-0061's parallel sprints and any second session on the project |
