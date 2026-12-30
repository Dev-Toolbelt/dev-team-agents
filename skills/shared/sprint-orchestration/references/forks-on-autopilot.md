# Forks on Autopilot (parent flow)

Loaded by the sprint-orchestration skill only on this route. The parent is the main session. Each
sprint runs in a fork that is armed by a one-use grant of this run (ADR-0135). Read
`references/fork-providers-on-autopilot.md` for the surface, and `references/child-brief-autopilot.md`
for the child's brief. `devteam autopilot <verb> --help` gives each verb's options.

## 1. Check the route

1. Run `devteam autopilot surfaces --json`. A refusal or an unknown verb means disabled.
2. Take the row of this session's surface: Claude Desktop when `mcp__ccd_session__start_session`
   exists, else Claude CLI; opencode CLI; Codex Desktop when `fork_thread` exists. A Codex CLI session
   has no row that applies.
3. `enabled: true` → continue here, when the request has no `--attended` and no words saying the user
   is present. `enabled: false` → the skill's route table decides (the interim question, or the
   attended flow for `--orchestrate`).

This route never runs on a disabled surface. A `delegate` refused with `surface_disabled` or
`surface_unsupported` closes the route for this request: fall back to the skill's route table.

## 2. While the user is present

Everything here happens before the first fork, in this order:

| Step | Action |
|---|---|
| a | Requested set and graph: the skill's § 1 and § 2 point 4 (`devteam backlog graph --path <root> --json`) |
| b | Conflicts, and at most `sprint_max_parallel` live forks (skill § 2) |
| c | `/devteam:sprint` § Step 2 pre-flight for every requested sprint. A dependency on another requested sprint is fine: its predecessor waits in the table |
| d | The table of skill § 3, with `starts now` or the waiting prerequisite per sprint |
| e | List the commands the sprints will likely need that prompt for permission (installs, containers, network, writes outside the worktree). Say that a fork runs in a prompting mode: what needs a prompt is denied and parked, not answered |
| f | Plan approval (`/devteam:sprint` Step 3), then autopilot § Pre-flight, including the label question. Unlike the attended fork flow, the table alone is not enough here: the run goes on unattended. On `Run attended`, create nothing here and follow the skill's attended flow |
| g | Create every worktree and branch now, from the base, dependent sprints included (skill § 4). This differs from the attended flow, where a dependent waits: the run lists every branch and worktree at its start |

Then one start for the parent, from the first sprint's worktree, with one `--branch`/`--worktree`
pair per sprint and one `--step` per sprint (not per task). The step title names the sprint:

```
devteam autopilot start --path <first sprint worktree> --plan <first sprint file> --command sprint --branch sprint/<scope>-<n> --worktree <its worktree> [--branch … --worktree …]… [--until HH:MM | --for <hours>] [--allow push|draft-pr] --step "<sprint id> forked" … --json
```

**Ids.** `start` numbers the steps `"1"`, `"2"`, … and returns `run_id` and `run.steps` (each with
`id` and `title`). Keep two maps from that result: `run_id`, and sprint id → step id, read from the
titles. Every later call takes `--run <run id>`. `step` and `park` accept only the step id, never
the title.

## 3. Schedule the forks

| Rule | Detail |
|---|---|
| Ready | Unfinished, every direct prerequisite finished `done` (§ 5) and merged into it (§ 6), and not live |
| Limit | At most `sprint_max_parallel` live children (`issued`, `redeemed` or `started`) |
| Conflict | A conflict blocks only a sprint that would start while the other is live (skill § 2 point 6) |

For each ready sprint, in order:

1. Run one literal command: `devteam autopilot delegate --branch sprint/<scope>-<n> --sprint <sprint id> --surface <surface> --json --run <run id>`.
   Use the surface name of the table in `fork-providers-on-autopilot.md`. Run it in the parent's main
   session, as one plain call with literal arguments. The result holds `marker`, `token`, `worktree`,
   `head`, `expires_at` and `delegation_id`.
2. Build the prompt: the returned `marker` verbatim as the first line, then the filled brief of
   `child-brief-autopilot.md`. Fork as the surface section says, before the grant's 10 minutes pass.
3. Run `devteam autopilot children --run <run id> --json`. The child's row must reach `redeemed`, then
   `started` (the child's own `start`). If the grant expires first:
   - check that no child session exists (the surface's session listing);
   - delegate once more (step 1, a new grant);
   - on a second failure, park the sprint (§ 5, `defer` then `park`).

   A child whose `start` the account gate refused follows § 8 instead.

**Replacing a grant.** A new `delegate` for a branch replaces its unused grant (`issued`). It is refused
with `child_live` only while the branch's child is `redeemed` or `started`. A child that never reached
`started` blocks the new grant too. End it first with the revoke verb (§ 4, step 5), then delegate
again. A `redeemed` grant counts as live until its arming expires, up to 10 minutes after redemption;
the revoke verb ends it at once.

The token exists only in the fork's prompt. Never put it in a committed file, the session summary, a
report or a logged tool argument. A brief file the launch needs goes to the scratchpad and is removed
after the launch. Record each child session ID in the session summary (`devteam memory add`) as soon
as it is known.

## 4. Wait for the children

1. Run `devteam autopilot children --run <run id> --wait --timeout 540 --json` in the background.
   It returns when a child changes state or settles a step, or at the timeout.
2. When it exits, read the rows and act (§ 5). A change made before the wait was called does not wake
   it, so read the rows with `children` each time, not only after a wait. Then re-issue the wait while
   any child is `issued`, `redeemed` or `started`.
3. Before ending a turn while a background wait is pending, make `devteam autopilot wait --run <run id>`
   the last tool call of that turn, as autopilot § Progress and Checkpoints says. Without it the Stop
   hook continues the turn.
4. Never poll sessions in a loop and never schedule a check. A finished turn of a child is not a
   finished sprint: only its `ended` row is.
5. **Stuck or dead child.** Use it when the child never reached `started`, or when `--wait` timed out with
   no change and the surface's session listing (checked once) shows the session gone or idle without an
   `ended` row. End the grant with:
   `devteam autopilot delegate --revoke <delegation id> --run <run id> --json`.
   The result is `state: ended` for a started child (its run is stopped) or `revoked` for an unused or
   unstarted grant. Its commits stay. The verb refuses `no_such_delegation` for an unknown id and
   `delegation_not_live` for a grant that is already over. A child that had `started`: park the sprint
   (§ 5). One that never did: delegate once more (§ 3, step 3) and park after a second failure. For an
   account gate refusal, § 8 decides. Never delegate a parked sprint.

## 5. Act on a child's result

| Row | Action (`--run <run id>` on each call; step id from the map) |
|---|---|
| `ended`, `result: done` | Verify (below). Then `devteam autopilot step <step id> --status done --commit <head_end> --run <run id>`. Then the dependents (§ 6) |
| `ended`, other result (`blocked`, `stalled`, `budget-exhausted`, `expired`, `stopped`) | `devteam autopilot defer --kind <kind> --class C --question "…" --step <step id> --blocks <step id>… --run <run id> --json`, then `devteam autopilot park <step id> --entry <D-id> --blocks <dependent step id>… --run <run id> --json` (autopilot § Park). Read the child's `parked` row into the report |
| `revoked` or `expired` before `started` | Delegate again (§ 3, step 3). A second failure parks the sprint. Exception: an account gate refusal (§ 8) |
| `started` or `redeemed` | Keep waiting |

Verify a `done` child before its step is marked:

| Check | Required |
|---|---|
| `head_end` in the row | Equals `git rev-parse sprint/<scope>-<n>` in its worktree |
| `git status --porcelain` in that worktree | Empty |
| Review and test results for that head | Read from the child's final message (`fork-providers-on-autopilot.md`, "Read the child's report"). The run report does not carry them |

When the child's final message cannot be read, the parent does not fail the sprint. It runs the
review gate of `/devteam:sprint` Step 5 and the sprint's scoped tests on the child's commits itself,
then records the results. This applies only to `result: done`. A child ended by its deadline is parked
like any other result; its commits stay, and its checks run with the user present (§ 10). With two or more tasks, the gate the parent runs includes the whole-sprint review of Step 6 point 1. A failed check parks the sprint. Do not send a message to the child (§ 7).

While the run lives, the parent never commits on a finished child's branch. Only `merge` moves the
recorded head of a delegated branch.

## 6. Dependent sprints

A dependent sprint starts from its predecessors' commits. Its branch receives them before it is
delegated.

1. A predecessor reached `done`, verified (§ 5).
2. From the dependent's worktree, merge the predecessor's branch into the dependent's run branch, at
   the recorded commit:
   `devteam autopilot merge sprint/<scope>-<predecessor> --branch sprint/<scope>-<dependent> --path <dependent worktree> --run <run id> --json`.
   In a run that delegated, `merge` takes only an exact local branch name (`source_not_branch` for
   anything else). It refuses `delegated_head_moved` when the predecessor moved after its `head_end`.
3. With several predecessors, merge them one after another in dependency order. A transitive
   predecessor arrives through its direct successor and needs no merge here.
4. Only when every direct predecessor is merged, delegate the dependent (§ 3).

| Case | Action |
|---|---|
| Merge conflict (`merge_conflict`) | The verb aborts. Defer it as class C with `--kind merge-conflict` and one `--file` per path, then park that sprint and its dependents. Independent sprints continue |
| A predecessor parked, blocked or failed | Park each dependent as blocked by it: defer with that reason, then park `--blocks` |
| `delegated_head_moved` | The predecessor changed after its child ended. Park the dependent; the user decides after looking at the change |
| Anything else | Never merge into the base. The parent does not merge into `main` or any base branch on this route |

## 7. Questions and messages

- A child that needs a decision parks it in its own run. Its parked steps reach the parent's report.
- The parent answers nothing on the user's behalf. A question that a document answers, the parent may
  cite, but records it as a decision of the parent.
- No message to a running CLI child on this route. A resumed prompt counts as the user returning and
  pauses the child's run. A child waiting for an answer waits until the morning report.
- An ended child session is fenced: it can only read and report until the user types in it or its
  deadline passes. The parent never writes to it. If the user resumes it with the user present, the
  user's own message is what unfences it, and the parent records that in the session summary.

## 8. Refusals and what the parent does

| Code | Where it appears | Action |
|---|---|---|
| `child_live` | `delegate` | § 3: wait, or end an unstarted child with the revoke verb, then delegate again |
| `not_claimed` | `delegate` | No hook claim shows this run's own session made the call. Retry once as a plain call from the main session. A second refusal parks the sprint |
| `dirty_tree` | `delegate` | The branch's worktree has uncommitted changes. Park that sprint and tell the user to commit them |
| `delegation_limit` | `delegate` | The run has issued its maximum of grants. Park every sprint not yet delegated and tell the user |
| `no_such_delegation`, `delegation_not_live` | `delegate --revoke` | The id is unknown, or the grant is already over. Read the rows with `children`; park the sprint if it still has no live child |
| `source_not_branch` | `merge` | The source is not an exact local branch name. Use `sprint/<scope>-<n>` |
| `delegated_head_moved` | `merge`, `push`, `draft-pr` | § 6: park the dependent. The parent does not push or open a PR for a branch that moved |
| `child_run` | `merge`, `delegate` called with a child's run | The parent passed the wrong `--run`: repeat with its own run ID. In a child, `push` and `draft-pr` refuse `authorization_not_granted` |
| `child_live` | `merge`, `push`, `draft-pr` | The branch, or the source's commits, belong to a live child. Wait for its `ended` row (§ 4), then repeat |

**Account refusal at a child's `start`** (`details.gate: "account"`). The child's final message reports
it with the exit code, and its row stays `redeemed`, so read that message before any new `delegate`,
an `expired` row included.

| Exit code | Action |
|---|---|
| 1: lasting (signed out, trial ended, banned, invalid license) | Revoke the grant if still live, park the sprint, and do not delegate it or any sprint not yet started (each would be refused too: park them) |
| Any other: temporary (3: an online check is needed, or the check could not run) | Revoke the grant if still live and delegate once more. A second failure parks only that sprint |

In both cases keep waiting for running children, and in the report tell the user to run
`devteam auth status`.

## 9. Push and draft PR

Only when the label the user chose granted them, only after the child ended, and never for a sprint whose
whole-sprint review left a BLOCKING open (`commands/sprint.md` Step 6 point 1):

- `devteam autopilot push --branch sprint/<scope>-<n> --run <run id>` and
  `devteam autopilot draft-pr --branch sprint/<scope>-<n> --run <run id>`, in the order of the report.
- A dependent's branch contains its predecessors' commits. Open its pull request after the
  predecessor's, or review the predecessor first, so the dependent's diff shows only its own work.

## 10. Morning report and merges into the base

The parent ends the run with `devteam autopilot report --run <run id>`, verbatim, then
`devteam autopilot end --reason <reason> --run <run id>`. The report carries the child rows (`status`
and `report` show them for a run that delegated). The parent adds, under the report:

- one line per sprint: result, head, parked items, decisions, and the child's review and test results and `not verified` rows;
- files changed by two or more independent branches (`git diff --name-only` between them);
- the exact merge order into the base: predecessors first.

After the user returns, ask each merge into the base in that order, one yes each, through the skill's
§ 7 (the check, the learn nudge, the merge, then archive the fork). Nothing merges into the base
without its own yes.

**A branch that moved after the first merge.** The run has ended by then, so the attended merge flow
applies. When the next branch fails the § 7 ancestor check because the base moved, its child has
already ended. The parent, with the user present, merges the base into that branch from its worktree,
reruns the affected checks at the new head, and only then asks the yes for that new head. Merging the
base into a branch is not a merge into the base.

## 11. The user, the parent and crashes

| Event | Result |
|---|---|
| The user types in the parent | The run pauses. No new fork starts. Running children continue. The user resumes with the Autopilot resume label (autopilot § Next-step Questions 2) |
| The user ends the parent (`end --reason stopped`) | Live children end as `stopped` and name the parent. Their commits stay. Unused grants are revoked |
| The parent crashes | Running children finish. The parent's run stays active until its deadline. No grant can be issued; an open one stays redeemable for its 10 minutes |
| Resume after a crash or a new session | Rebuild from `devteam autopilot status --json`, `devteam autopilot children --run <run id> --json`, `devteam backlog graph --path <root> --json`, the worktrees and branches, and the child IDs in the session summary. Rebuild the step-id map from `status`. Reuse what is valid |

Never start a second child for a sprint that has a live one (`redeemed` or `started`).
