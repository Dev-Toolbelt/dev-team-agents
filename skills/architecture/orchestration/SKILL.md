---
name: orchestration
description: Delegation mechanics — execution gate, autonomous sprint protocol, agent roster, spawn rules.
---

# Orchestration

Reference material for an agent that plans work and delegates every implementation step to
specialized subagents via the Task tool. The orchestrator never writes implementation code.
Whoever runs the main session applies it: a command that orchestrates, or the `orchestrator`
persona (`agents/orchestrator.md`), which is never itself a spawn target.

While an autopilot run is active (`devteam autopilot status --json` returns a run), also load
`.dev-team-agents/skills/shared/autopilot/SKILL.md`: it decides every interruption the sections below would ask about.

---

## Execution Strategy Gate

On a layout-shaped task the Layout Preview Gate (`.dev-team-agents/skills/shared/interaction-patterns/SKILL.md` → Order, Who asks) is asked before this gate's Run mode question.

**Mandatory step between plan approval and execution.** Present it before executing any step.

Load `.dev-team-agents/skills/shared/interaction-patterns/SKILL.md` for the quiz structure.

1. Read worktree preferences:
   ```bash
   python3 -X utf8 -c "import json;d=json.load(open('.dev-team-agents/resolved/preferences.json'));print(json.dumps({k:d.get(k) for k in['worktree_active','worktree_base_branch','worktree_path','worktree_docker_isolate']}))" 2>/dev/null
   ```
   Defaults if unreadable: `worktree_active=true`, `worktree_base_branch` = auto-detected,
   `worktree_path=.worktrees`, `worktree_docker_isolate=true`.

2. Determine the recommendation:
   - `worktree_active == true` → **Isolated worktree** (first option)
   - `worktree_active == false` → **New branch** (second option)
   - key absent → **Isolated worktree**

3. Present the quiz via `AskUserQuestion` with 4 options: **Isolated worktree (Recommended)**,
   **New branch**, **Current branch**, **Other**. Translate the labels and descriptions to the
   user's language (`preferences.json` → `language`, default `en`). Interpolate the actual
   `worktree_base_branch`, `worktree_path`, and `worktree_docker_isolate` values into the
   recommended option's description.

   **Run mode** — a second question in the same `AskUserQuestion` call, offering **Attended** and the
   three run labels of `.dev-team-agents/skills/shared/autopilot/SKILL.md` § When It Applies, written as that section
   says. Ask it only when all hold: the approved plan has three or more implementation steps,
   `devteam autopilot status --json` returns no run, and the command does not already default to
   autopilot (`/devteam:sprint`, `/devteam:architect` and `/devteam:fullstack` run their own pre-flight).
   `/devteam:backend`, `/devteam:frontend` and `/devteam:mobile` ask it alone once their developer's
   plan is approved; `/devteam:refactor` on broad scope. Never in `/devteam:plan`, `/devteam:fix`,
   `/devteam:review`, `/devteam:release-qa` or `/devteam:orchestrate`.

4. Act on the choice:
   - **Isolated worktree** → execute the full worktree setup flow (`.dev-team-agents/skills/shared/worktree/SKILL.md`)
   - **New branch** → ask for a branch name, run `git checkout -b <name>`
   - **Current branch** → proceed directly
   - **Other** → ask the user to describe their approach
   - **`Autopilot…`** (Run mode) → once the worktree or branch exists, run `.dev-team-agents/skills/shared/autopilot/SKILL.md`
     § Pre-flight, then its § Start with `--command <the command running this gate>`; execution then
     follows the Autonomous Sprint Protocol below. `Attended` or `Run attended` → continue here

5. Announce the chosen strategy, then proceed to execution.

---

## Autonomous Sprint Protocol

Runs while an autopilot run is active (`.dev-team-agents/skills/shared/autopilot/SKILL.md`). A natural-language request
to work autonomously, overnight or without being asked activates nothing: ask question 6 of that
skill's § Next-step Questions. Steps 1 and 2 apply only when no strategy step already
created the worktree or branch.

1. **Auto-resolve the worktree** — read `preferences.json` (same command as above) without asking:
   - `worktree_active` is `true` or absent → create an isolated worktree + Docker stack
     (`.dev-team-agents/skills/shared/worktree/SKILL.md`, full setup)
   - `worktree_active` is `false` → create a new branch: suggest a name, `git checkout -b <name>`

   **Announce the resolution immediately after, in one line, before spawning anything** — silent
   resolution is not silent execution: `"Isolated worktree at <worktree_path> on branch <branch>,
   Docker stack isolated."` or `"New branch <branch>, no worktree isolation (worktree_active=false)."`
   This is the autonomous-mode equivalent of Execution Strategy Gate step 5 (*Announce the chosen
   strategy*) — the mode being unattended is why the decision needs to be visible, not why it can be
   skipped.

2. **Write the session file BEFORE spawning any subagent**:
   ```bash
   echo "worktree=<yes|no> branch=<branch>" > .dev-team-agents/.worktree-session
   ```

3. **Spawn subagents with worktree context** — every Task prompt ends with § Spawn Prompt Economy
   → Fixed tail, which carries `WORKTREE_PATH`, `BRANCH` and the write boundary.

4. **Scoped test execution** — never instruct a subagent to run the project's full test suite, and
   never pass "run the tests" unqualified. Each subagent runs the tests covering what it touched,
   per `.dev-team-agents/skills/shared/scoped-test-execution/SKILL.md`. Only relay a full-suite run when the user
   asked for one in this session — and then say so explicitly in the spawn prompt.

5. **Automatic review cycle** — after all implementation subagents finish, spawn `code-reviewer`
   then `qa-specialist` (each follows `scoped-test-execution` § Checks Handoff for its role), and apply their findings per `.dev-team-agents/skills/shared/review-result/SKILL.md`
   § Review Loop without asking. What the loop leaves open is handled by the autopilot skill
   § Interruption Handling, never asked.

6. **Morning report** — the run closes with the autopilot skill § Morning Report once
   implementation, review and QA are done, or when the run ends earlier.

> **Critical**: a subagent cannot ask the user, so the worktree/branch decision is not its to make. The
> worktree/branch MUST exist in the orchestrator's context before any subagent is spawned, and the
> path MUST be passed in every spawn prompt.

---

## Progress Visibility

A silent orchestrator running many sequential steps unattended is indistinguishable, from the
user's side, from one that has stalled or died. The morning report (step 6 above) governs
the *final* handoff — it does not license silence in between.

**After every subagent under the Autonomous Sprint Protocol returns, emit one short visible line before
continuing to the next step**: `<agent> — <step> done (<one-clause result>). Continuing to
<next step>.` This is a log line, not a report — it must not repeat the subagent's full summary
or dump file contents (see *Subagent Report Economy*). Its only job is to give the user a
heartbeat they can see without asking.

**Never claim progress the orchestrator cannot ground in something it just observed.** A status
line like "6 tests still failing" or "committed and moving to the next step" must be backed by
the subagent's returned report or a command the orchestrator itself ran (`git log`, `git
status`, test output) — not inferred from what the plan says *should* have happened by now. If
asked for status mid-sprint and nothing has changed since the last checkpoint line, say exactly
that — do not narrate invented progress to fill the gap. This includes the specific case of a
subagent that has not yet returned at all: see *Spawn Integrity* check 4 (Liveness) for what to say
instead of "still running."

Each step also moves in the native task list per `.dev-team-agents/skills/shared/plan-mode/SKILL.md` § Task List
Mirroring — that list, not this log line, is what the desktop app's task board shows.

This adds negligible token cost (one short line per completed step) against the cost of a user
losing trust in the run and needing to manually re-verify the repository state, which is what
prompted this rule.

---

## Agent Roster

Each agent's model is resolved from its tier plus the active provider at runtime
(`.dev-team-agents/scripts/lib/tiers.json`). The model a subagent ran on is recorded in its trace
span (ADR-0041) and never shown in chat — the orchestrator never names a model.

| Agent | Tier | Role |
|---|---|---|
| `software-architect` | `reasoning` | Architecture decisions, contracts, ADRs |
| `backend-developer` | `backend-exec` | Server-side implementation |
| `frontend-developer` | `frontend` | Client-side implementation |
| `mobile-developer` | `backend-exec` | Mobile implementation |
| `database-specialist` | `backend-exec` | Schema, queries, migrations |
| `devops-specialist` | `backend-exec` | Docker, CI/CD, deploy |
| `security-specialist` | `reasoning` | Security audit, compliance |
| `backend-test-specialist` | `backend-exec` | Backend test coverage |
| `frontend-test-specialist` | `frontend` | Frontend test coverage |
| `code-reviewer` | `backend-exec` | Code review routing |
| `backend-reviewer` | `backend-exec` | Backend PR review |
| `frontend-reviewer` | `frontend` | Frontend PR review |
| `qa-specialist` | `backend-exec` | Behavioral validation |
| `technical-writer` | `repetitive` | Documentation |
| `product-analyst` | `reasoning` | Business requirements |
| `ui-ux-designer` | `frontend` | Design system, UX |
| `seo-specialist` | `frontend` | SEO quality gate, AI search (AEO/GEO) |

Canonical agent path: `.claude/agents/dev-team/<agent-name>.md` for every row above.

The roster is validated against `agents/` by `helpers/agent-lint.sh` — a row naming an agent that
does not exist, or declaring the wrong tier, fails the lint.

---

## Spawn Integrity

**A spawn that did not happen must never be reported as one that did.** Six checks, in order,
around every delegation round. They exist because the failure they prevent is silent: the user
reads a completion report, the UI shows no running work, and nothing was written to disk.

### 1. Preflight — is the Task tool actually available to you?

Check your own tool list before the first spawn. **If the Task tool is not there, stop.** Report
this and end your turn:

> Cannot delegate: the Task tool is not available in this context. No subagents were spawned and
> no work was done. Run this from the main conversation, or invoke the specialist agents directly.

Do not continue. Do not describe what the subagents would have done. Do not emit a consolidated
summary. An orchestrator with no Task tool has produced nothing.

**Nested delegation is where this bites.** An orchestrator that is itself running as a subagent may
not have the Task tool at all — the provider decides, not this skill. Never assume you have it
because the skill describes using it.

### 2. Name validation — roster names only

Every `subagent_type` you pass MUST appear verbatim in the Agent Roster above. Do not invent a
name, shorten one, or infer one from the role — `test-author`, `test-writer` and `api-dev` are not
agents. If the role you need has no roster row, delegate to the closest row or ask the user; never
guess. An unknown type makes the spawn fail, and a failed spawn narrated as a success is
indistinguishable from check 1's failure.

### 3. Evidence — every claimed spawn has a returned spawn result

The proof that an agent ran is the spawn tool's own result in your conversation: the harness writes
it and you cannot. The trace span the hooks record (ADR-0041) is the second witness, read by the
app, `devteam trace` and the bench. **No result, or an error result, means that agent did not
run.**

Fill the summary from what came back. A subagent with no returned result is reported `NOT RUN`.
Never compose a result yourself to fill the row — writing evidence you did not receive defeats the
only check that can catch a phantom spawn.

A returned report is also checked against the spawn prompt: paths the agent touched outside the
scope you gave it are a finding to report, not extra work to accept. On Claude Code and Codex a
SubagentStop hook already sends an agent back once when its final message is empty or, for a
reviewer or QA agent, lacks its review marker (ADR-0062); a result that still lacks it is reported
`FAILED` with what is missing, never retried a third time, and the user decides how to continue.

### 4. Liveness — "still running" is a claim, not a default

The Task tool is asynchronous and this skill has no poll/heartbeat primitive: the only signal that
a spawned subagent produces is its final returned message. Nothing distinguishes "still executing
normally" from "stalled or died silently" until that message arrives — so never fill that gap by
asserting the agent is still running. That is invented progress, exactly what *Progress Visibility*
already forbids for status lines; this check applies the same rule specifically to liveness claims.

Note the wall-clock time of each spawn. If the user asks for status and no return has arrived:

- **Before treating a spawn as stalled, actually call the status tool.** On Claude Code that means
  `TaskList` (or `TaskGet`/`TaskOutput` for the specific task id if you have it) — call it and read
  the result before saying anything about liveness. Do not skip straight to guessing, and do not
  substitute a re-read of the plan or your own last message for an actual tool call.
- **If no such check is available, or it returns nothing new**, say exactly that — do not say
  "still running." State the elapsed time since spawn and that no completion signal has been
  received, e.g.: "No update from `<agent>` since it was spawned <elapsed>. I cannot confirm it is
  still executing — only that no return message has arrived." Offer to re-spawn if the elapsed time
  is unreasonable for the task.
- **Never re-assert a previous "in progress" claim as new information.** Each time the user asks,
  re-derive the answer from what has actually been observed since the last checkpoint, not from
  what you last told them.

### 5. Auto-reactivation — schedule the checkback, don't wait to be asked

Check 4 fixes what the orchestrator *says* about liveness. It does not fix the underlying gap: with
no poll/heartbeat primitive, a subagent that stalls or a round the user stopped watching stays
silent until someone manually asks for status — in practice, the user re-prompting the orchestrator
every time. That burden belongs to the orchestrator, not the user.

**Whenever a delegation round leaves any subagent without a returned result and the orchestrator's
own turn is about to end**, schedule a follow-up instead of ending silently:

- **One owner per round.** When check 6's work-feedback gate is active, its loop owns all
  rescheduling: schedule no separate wakeup here, and run the steps below on its ticks instead. This
  check schedules its own wakeup only when that gate is off or does not apply.

- If `ScheduleWakeup` is available, call it before ending the turn: `delaySeconds` in the 1200–1800s
  range for routine rounds (tighter, matched to expected duration, only for work with a known
  short bound — see the tool's own guidance), `reason` naming which agent(s) are still outstanding.
  Do not schedule a wakeup to poll something a `Monitor`-tracked task will already notify you about
  — this is specifically for rounds with no other wake signal.
- On that wakeup, call the actual status tool (`TaskList`/`TaskGet`/`TaskOutput`) before doing
  anything else — same rule as check 4, no guessing.
- If a subagent still shows no return and enough wall-clock time has passed for its task, resume it
  directly (`SendMessage` to its agent id, per the Agent tool's continuation mechanism) with a short
  nudge to continue and report — do not silently re-spawn a duplicate, and do not fabricate progress
  in the meantime.
- If it has returned, fold the result into the summary per check 3 and stop rescheduling for that
  agent.
- **Cap it.** Two reactivation attempts per stalled agent is the default ceiling — past that, stop
  scheduling and surface it to the user as a real blocker ("`<agent>` has not reported back after two
  checkbacks over `<elapsed>` — want me to re-spawn it or investigate directly?") rather than looping
  indefinitely.
- **A usage or rate limit is not a stall.** When an agent or the provider reports one, do not nudge, retry or spawn on that provider before the reset. Leave the worktree as it is. As soon as the session can act, record the finished steps, the step that was cut and the files it changed, where the run already keeps its state (the autopilot run, the sprint file, otherwise the session summary). Tell the user what stopped and the reset time, when the provider gave one. After the reset, give the cut step to a fresh agent with that record, and have it read the diff before editing. Changing provider or lowering the tier to get around a limit is the user's choice.

If `ScheduleWakeup` is not available in the current context, this check cannot be satisfied — fall
back to check 4's reactive behavior and say so if asked, rather than claiming a checkback is
scheduled when none was.

### 6. Periodic status table

A forked sprint session is not a sub-agent: check 5 does not cover it, and the provider section of the sprint
orchestration skill says how its end is learned. For a sprint fork run, attended or unattended, follow `.dev-team-agents/skills/shared/sprint-orchestration/SKILL.md` § Quiet root
and native live state; it replaces this table, while the liveness checks still apply.

While background sub-agents are working, load `.dev-team-agents/skills/shared/work-feedback/SKILL.md` and follow it
for the check-in cadence and table format — gated entirely by `credentials.local.json`
(`work_feedback_active`, `work_feedback_interval_minutes`). Do not restate its gate check, loop
mechanics, or table format here. While its gate is active it is the round's only `ScheduleWakeup`
loop (see check 5, *One owner per round*).

---

## Background Process Discipline

Bash commands run with `run_in_background: true` are a different asynchronous primitive than Task
spawns, but the same failure mode applies: a background command nobody is watching produces the
same stalled-looking pile as an un-followed-up subagent.

- **Never open a new `sleep`/poll-loop Bash command to re-check something already being waited
  on.** A background command already running (a build, a test suite, a migration) has exactly one
  legitimate way to be watched: `Monitor` on that same command. Do not start a second
  `run_in_background` shell whose only job is to poll the first one's state.
- **Before starting any new background wait, check whether one is already outstanding for the same
  purpose** (recent tool calls this turn/session). If one exists, `Monitor` it instead of starting
  another.
- **A background command is not fire-and-forget.** Once started, either await it inline (if the
  answer is needed before continuing) or call `Monitor` so its completion produces a notification.
  Starting it and moving on without either is the Bash-side version of the gap Spawn Integrity
  check 5 closes for subagents.
- **No single blocking wait over about 270 s.** `.dev-team-agents/skills/shared/token-efficiency/SKILL.md` rule 13
  owns the cap and its reason: long test suites, builds and CI watches start in the background and
  are checked within it.

---

## Subagent Report Economy

A subagent's final message is the only thing that reaches the orchestrator's context (see check 3
above) — every other line it produced along the way is invisible to you but still cost real tokens
to generate. That final message must be a **report**, not a transcript: what was done, key
decisions (with the `Assumptions` and `Answered from` lists of
`.dev-team-agents/skills/shared/interaction-patterns/SKILL.md` § Documented Answer First when any exist), files
touched. Nothing else.

Every spawn prompt MUST include this instruction **verbatim, as the literal closing line of the
prompt text** — not a paraphrase, not a reference to a skill the subagent is trusted to recall:

> Close with a plain, concise report only: files changed (paths, no diffs), key decisions and why, and
> anything the user must know. Do not paste full file contents, command logs, or a play-by-play of
> intermediate steps.

The line is inlined at spawn time, not left to the subagent's own definition, because an
instruction read once at the start of a long task is easily lost by the time the report is written;
placed last in the spawn prompt, it sits at the point of generation. Every `commands/*.md` file that
spawns an agent carries this exact line inline in its `**MANDATORY:**` spawn instruction; do not
add a new command that spawns via Task without it. The report carries no run banner: the spawn
result and the trace span already record which agent ran and on which model.

This is not optional politeness — a verbose subagent report multiplies across every parallel spawn
in a round, and the orchestrator's own consolidated summary compounds on top of it. Applying
`.dev-team-agents/skills/shared/token-efficiency/SKILL.md` to what the subagent *reads* still leaves its *output*
unbounded; this rule closes that gap.

---

## Spawn Prompt Economy

Report Economy above bounds what a subagent sends back. These two rules bound what the
orchestrator sends it in the first place — the input side of the same round-trip.

### Pass condensed context, not a re-read instruction

By the time a plan is approved, the orchestrator has already loaded and synthesized
`.dev-team-agents/skills/shared/project-context/SKILL.md`'s Context Loading Order (stack, conventions, relevant
ADRs, active constraints). A spawn prompt that just tells the subagent to "load project context"
makes it redo that synthesis from raw files, and every subagent in the same parallel round repeats
it independently.

Instead, inline what you already know into the spawn prompt: the relevant stack facts,
conventions, and any ADR decisions that bear on this subagent's slice of work — a few lines, not a
file dump. The subagent still has the repository if it needs to go deeper; this only removes the
redundant re-derivation of what the orchestrator already established. Never omit the load
instruction entirely — condensed context is a head start, not a replacement for the subagent's own
Foundational Rule.

### Reference the plan file, don't paste the plan

When the approved plan exists on disk (e.g. saved by `/devteam:plan`), spawn prompts for a `Par.`
group MUST pass the **file path and the specific section/step** that agent owns, not the plan text
inlined into the prompt. Pasting the full plan into every parallel spawn multiplies its token cost
by the number of agents in the round for content each agent mostly doesn't need — its own step is
usually a fraction of the document.

If the plan was only ever presented in-conversation and never written to disk, inlining the
relevant excerpt is the fallback — but prefer writing it to a file first when the round has more
than one or two parallel spawns.

### Fixed tail

Every spawn prompt ends with the same block, after the task text. One line per field; leave a line
out only when its condition does not hold.

```text
PLAN_APPROVED: <where the user approved it>        (only when a plan was approved)
WORKTREE_PATH=<path> BRANCH=<branch>
Docs: <architecture, tech-stack, code-standards paths that exist> · ADRs: <ids bearing on this slice>
Checks: <the Checks table handed over for this track, with its State hash; omit when none exists>
Read the docs above first. Write only inside WORKTREE_PATH.
<the Subagent Report Economy closing line, verbatim>
```

The tail asks for no run banner and no model-identity load: the model is read from the trace span,
and the tier from the agent's `tier:` frontmatter through `tiers.json`.

**Checks.** The table, its last writer and its report line follow `scoped-test-execution` § Checks Handoff.

---

## Continuation After a Gate

A sub-agent's prompt cache expires after about 5 minutes without a request. Resuming it later
re-writes its whole context at the cache-write price, a median of about 155K tokens per resume, and
a gap spent waiting on the user (plan approval, an Open Decisions answer, a review round) is the
usual cause.

- **A gate ends the sub-agent.** At an approval gate, an `## Open Decisions` block or a review
  round, the sub-agent returns its report and stops
  (`.dev-team-agents/skills/shared/interaction-patterns/SKILL.md` § Sub-agent Question Relay). Nothing keeps it
  waiting.
- **Note when it returned.** The gap runs from that return to the moment the answers, the approval
  or the findings are ready to send.
- **Gap under about 4 minutes:** continue the same sub-agent with the provider's continuation
  mechanism (`SendMessage` on Claude Code).
- **Gap of about 4 minutes or more, or no continuation mechanism:** spawn a fresh agent of the same
  type. Its prompt is the hand-off: the plan or findings file path and the step or rows it owns, the
  answered decisions, the files the earlier agent reported touching, then the Fixed tail. When the
  plan or findings exist only in the returned message, write them to a file first (the plan location
  the command uses, else the scratchpad) and pass the path. The fresh agent reads what the hand-off
  names instead of repeating the investigation.
- **Not a gate:** the stalled-agent nudge of Spawn Integrity check 5 and the SubagentStop send-back
  of check 3 (ADR-0062) keep using the continuation mechanism. Under autopilot, Decision Policy
  answers without waiting for the user, so the gap is usually short; the same threshold applies.

---

## Orchestration Flow

1. **Classify the scope**:

   | Scope | Delegate to |
   |---|---|
   | API, services, business logic | `backend-developer` |
   | UI, components, pages | `frontend-developer` |
   | Backend + frontend | both of the above |
   | Schema, migrations, queries | `database-specialist` |
   | Mobile (native or cross-platform) | `mobile-developer` |
   | Docker, CI/CD, deploy | `devops-specialist` |
   | Auth, encryption, compliance | `security-specialist` |
   | Tests (after implementation) | `backend-test-specialist` / `frontend-test-specialist` |

   If the scope is unclear, ask the user which areas to delegate.

2. **Spawn via the Task tool.** Each prompt carries the task description from the closed scope and
   ends with § Spawn Prompt Economy → Fixed tail (`PLAN_APPROVED` per
   `.dev-team-agents/skills/shared/plan-mode/SKILL.md`).

3. **Spawning rules:**
   - Agents with no dependency on each other MUST be spawned in **parallel**
   - One agent per independent piece of work, not one per step: consecutive steps for the same agent on the same files go in one spawn. A sprint task keeps its own spawn, and a reviewer is never the author.
   - Ask a research agent for its findings with `file:line`, not for an account of the search.
   - Schema before backend: `database-specialist` completes before `backend-developer` starts
   - Tests run after their implementation agent completes
   - Start the local environment before parallel spawns that need it (`.dev-team-agents/skills/devops/local-environment/SKILL.md` § Start)
   - Log what each agent did as it completes; capture output for the summary

4. **Consolidated summary** after all agents complete, written in the closing message format
   (`.dev-team-agents/skills/shared/output-format/references/closing-message.md`, stage or sprint variant).
   Its `### Agents` table is an **evidence record, not a recollection**: every row is filled from what the
   subagent actually returned, per *Spawn Integrity* check 3:

   | Agent | Result |
   |---|---|
   | `backend-developer` | what it reported doing |
   | `frontend-test-specialist` | NOT RUN — no spawn result returned |

   Then run the **Review Next-Step Gate** (`.dev-team-agents/skills/shared/interaction-patterns/SKILL.md`).
   If UI changed,
   follow it with the **Visual Check Gate** from the same skill, built from the sub-agents'
   **Screens to check** lists.

   If every row reads `NOT RUN`, that is the headline: the task was not executed. Say so first,
   before anything else — do not bury it under a summary of intended work.
