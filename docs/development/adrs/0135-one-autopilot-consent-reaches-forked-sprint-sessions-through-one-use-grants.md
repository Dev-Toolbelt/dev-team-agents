# ADR-0135: One autopilot consent reaches forked sprint sessions through one-use grants

**Date:** 2026-12-27
**Status:** Accepted
**Deciders:** user, dev-team-agents maintainers
**Amends:** [ADR-0089](0089-an-attended-session-can-run-on-autopilot-questions-are-deferred-to-a-log-and-unsafe-work-is-parked.md) (section 5: a third way a session is armed), [ADR-0095](0095-autopilot-runs-are-isolated-per-worktree-and-branch-and-bound-to-the-caller-s.md) (one live run per branch and worktree), [ADR-0130](0130-attended-sprint-orchestration-forks-the-session-per-sprint-on-every-provider.md) (forks are no longer attended only, once a surface is enabled)
**Relates to:** [ADR-0061](0061-the-sprint-is-the-isolation-unit-and-independent-sprints-run-in-parallel.md) (sprint worktrees), [ADR-0029](0029-mandatory-accounts-owned-by-the-cli-licensed-through-a-signed-offline-entitlement.md) (the account gate), [ADR-0014](0014-store-schemas-as-the-normative-write-gate-and-the-json-contract-deprecation-policy.md) (additive JSON)
**Applies to:** `scripts/lib/devteam/autopilot_delegation.py`, `scripts/lib/devteam/autopilot.py`, `scripts/lib/autopilot_guard.py`, `scripts/lib/devteam/auth_gate.py`, `scripts/hooks/user-prompt-submit/06-autopilot.sh`, `opencode/plugin/dev-team-agents.ts`

## Context

The user wants two or more sprints to run in forks of the session, with autopilot in each fork. A run
is armed only by the user's own typed command or chosen option, and it is bound to one session. A fork
has its own session ID and the guard refuses an agent that sends it an activation prompt
(ADR-0089 section 27), so a fork has no way to run on autopilot.

The user gives one consent, to the parent. It must reach each child without becoming something a file,
a tool output or another agent can use to arm a session.

## Decision

**This ships disabled on every surface.** `SURFACES` in `autopilot_delegation.py` is the only switch.
No environment variable, preference or flag enables one. A surface is enabled by a code change after
its live probe passed with the user. Codex CLI is unsupported (ADR-0130).

1. **The parent run is an ordinary run.** Normal pre-flight and `start`, listing every sprint branch and
   worktree. No new consent kind.
2. **`delegate` issues a one-use grant** for one branch of that run. Only the run's own main session
   can call it: the PreToolUse guard stamps a claim that the command consumes. The grant holds a hash of
   a random token and is bound to the parent run and session, sprint, branch, real worktree path, branch
   head, provider and surface. It expires in 10 minutes. A new grant for a branch revokes its unused one.
3. **Only the UserPromptSubmit hook redeems it**, when `[DEVTEAM:DELEGATION <token>]` is the first line
   of the prompt. It refuses the parent's own session, a sub-agent, another provider, another project, a
   moved head, a branch no longer checked out, a session that already has a run or the user's own arming,
   and a parent that is not active. A refusal writes nothing. One redemption wins.
4. **The child's `start` is bound** to exactly that branch, worktree and head. Its deadline is at most
   the parent's, it has no authorizations, and it records its parent. It is the one exception to the
   rule that a held branch or worktree refuses a second run.
5. **A child cannot delegate, merge, push or open a PR.** A sprint in a fork uses one branch, so it needs
   no merge. The parent cannot merge into, push or open a PR for a delegated branch while its grant is
   open or its child runs. After the child ends, the branch leaves the parent only at the recorded
   commit; the parent's own `merge` into it moves that commit. In a run that delegated, `merge` takes
   only an exact local branch name, resolves it to one commit, and refuses a commit that carries work on
   the first-parent line of a live child's delegated branch or worktree head under another name. That is
   all it catches: a commit the child brought in with `merge --no-ff`, or left on another branch, passes.
   The parent announces its merge on the grant before making it, so a record it cannot write afterwards
   does not leave the branch looking moved.
6. **Endings.** A child's end records result, head and parked steps on the grant. A child past its
   deadline is ended before the parent reads its branch as finished. A parent's end, or the sweep that
   expires it, revokes unused grants and ends live children as `stopped`, naming the parent; commits
   stay. `delegate --revoke` ends one child or one unused grant. A paused parent issues and redeems
   nothing, and running children continue; `--revoke` still works then, since it only takes away. A parent with live children is not counted as stalled.
7. **Records** are `autopilot-runs/<parent-run>/delegations.json`: machine-local and guarded like every
   run record.
8. **A dependent sprint builds on its predecessor's branch overnight without a separate yes for that
   merge**, by the user's choice: the parent merges the predecessor's recorded commit into the
   dependent's run branch before delegating it. Every merge into the base branch still needs its own yes.

9. **An ended child leaves its session fenced.** By the user's choice. However the run ends (its own
   `end`, the parent's end, `--revoke`, the stall or continuation cap), the session takes no change until
   the user types in it or the run's deadline passes. A run that is `paused-by-user` when it ends raises
   no fence: the user is already in that session.
   - **Shell:** one command among `git status|log|diff|show|rev-parse` with the listed options, `cat`,
     `ls`, or `devteam autopilot status|report|list|show|children|surfaces`. Its words hold only
     characters no shell expands (no quote, brace, glob, `~`, substitution, redirect or separator). `git`
     takes no `-C`, and runs only where the repository is this project's. `devteam` is the bare command or
     a path to the installed CLI.
   - **Other tools:** only the named read, question and todo tools, and MCP tools named as a read with no
     write word. Everything else is refused, unknown tools included. Sub-agents are fenced too.
   - The Stop hook never continues a fenced session. Automation prompts, including a message from the
     parent, and a sub-agent's prompt do not lift it; the user's prompt does, and records
     `fence_released_at` on the run.
   - A run ended because its deadline passed raises no fence, and may still take its closing turn.
     Attended work, resume included, starts after the user types there. Ordinary runs and the parent are
     not fenced.
   - The record is `autopilot-runs/fences/<session>.json`; the hooks test for it with shell builtins
     before starting python, so a session without a fence pays a few file tests.
10. **A live child schedules no prompt of its own:** `ScheduleWakeup`, `CronCreate`, `RemoteTrigger`,
    the scheduled-task create, run and update tools and Codex `automation_update` are refused.

11. **The account gate (ADR-0029 SR-30)**, decided 2026-12-29:

    | Verb | Account gate | Reason |
    |---|---|---|
    | `children` | Exempt | The parent's main session repeats it with `--wait`, unattended. It reads; its only write ends a child past its deadline |
    | `delegate`, `delegate --revoke` | Exempt | It acts only on a live parent run whose own `start` passed the gate, on branches that `start` listed, within that run's hard maximum (24 h at most), from the run's main session with a hook claim. It does not check the chosen deadline (`until`): a grant issued past it is already expired and is not redeemed. The gate matches the command path, not arguments, and the parent must always be able to stop a child |
    | `surfaces` | Gated | Attended pre-flight |
    | The child's own `start` | Gated | Every new run passes one check |

    **Limit.** In `enforce`, when the check refuses during the night, children already running finish and
    are integrated, and a sprint not yet started is refused at its child's `start`, after the fork was
    launched. A lasting refusal (exit 1: signed out, trial ended, banned, invalid license) parks that
    sprint and every one not yet started. Any other exit (3: an online check is needed, or the check could
    not run) is retried once, and a second failure parks only that sprint.

## Threat model

| Threat | Answer |
|---|---|
| Injection: a file or tool output carries a marker | Only the hook's own `prompt` field, first line, is read. A made-up token matches no hash |
| Widening: a child, sub-agent or other session takes more than was granted | Bound to one branch, worktree, head and provider; no authorizations; no delegation; deadline capped |
| Replay: the same brief arrives twice | The grant is consumed before the arming is written, under the lock |
| Leaked token (transcript, session list) | Useless after use or 10 minutes. Before that it arms one session for one branch with local commits only |
| Crashed parent | Its run stays active until its deadline. Running children finish. No new grant can be issued; an open one stays redeemable for its 10 minutes |

## Consequences

**Positive:** one consent covers the whole request; each child is logged, parked and capped like any
run; the parent's morning report lists the children.

**Negative:** another record and three verbs; a grant that no fork redeemed blocks the parent's writes to
that branch until it expires or is revoked. A delegated worktree now belongs to two live runs, so the
parent and the child name theirs with `--run`.

**Residual limits.** Best effort inside one OS account, like the rest of autopilot.

- An agent that runs a hook script with a payload it wrote, or edits the records through a script, is
  not seen.
- The fence cannot tell who typed a prompt. A CLI `--resume "<answer>"` sent by the parent reaches the
  prompt hook as ordinary text and lifts it; the parent is told not to do that. A host message with a
  prefix that is not in the automation list would lift it too.
- The fence names MCP tools by their verbs. A tool that writes under a read-sounding name passes.
- A command already running in the background when the run ends is not stopped, and may write or commit
  after the fence is up. A live child can also defer work through the shell (`sleep`, `crontab`, `at`).
- `git diff`, `log` and `show` still apply the diff and textconv programs that the repository's existing
  configuration names.
- The hooks find the project from their own directory, `$CLAUDE_PROJECT_DIR` or the payload's `cwd`.
  Without `$CLAUDE_PROJECT_DIR`, a call made from outside the project, or from a repository nested in
  it, is not seen by the fence.
- The parent's limit covers its autopilot verbs, not a direct write in the child's worktree.

**Not proven, for the live probes (stage 5):** the fork's UserPromptSubmit fires with its own session ID
and the brief unchanged as the first line (a message relayed between sessions can be prefixed); the hook
runs inside the project when the fork starts in the parent's folder or in the worktree (redemption
does not need the fork to start in the worktree; `start --path` binds it); Codex payloads carry
`turn_id` at prompt time and Claude ones do not; an opencode fork has no `parentID` (with one it is
refused as a sub-agent); the fork's `start` is claimed by its own guard hook; after the child's run
ends, a write is refused until the user types there, and no host message lifts the fence (probe 7, the
fence; probe 6 covers a parent stopped midway, where its live children end fenced).

## Alternatives Considered

| Alternative | Why rejected |
|---|---|
| One shared run for the parent and every child | The run is bound to one session; sharing it would make the Stop gate, pause, permission denial and the log ambiguous, and any child could use the parent's authorizations |
| Extend the unattended `sprint-run` admission to every provider | It needs hook receipts and lineage events the hosts may not deliver (ADR-0130) |
| Only the parent runs on autopilot, children attended | A child waits at its first question, so nothing finishes overnight |
| Also exempt a delegated child's `start` from the account gate (point 11) | The gate would depend on autopilot records, which changes SR-30, and a blocked account could start new runs until the parent's deadline |
| Exempt only `children` from the account gate (point 11) | A sprint would be refused before its fork is launched, but a blocked parent could not revoke a child |
