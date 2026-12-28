---
description: Run an approved plan on autopilot while you are away, then review its decisions
argument-hint: [start [<plan file | task>] [--until HH:MM | --for <hours>] | resume [--until … | --for …] | review [<run-id>] | stop]
---

Load `.dev-team-agents/skills/shared/current-context/SKILL.md` and restrict all work to the active branch/worktree scope unless $ARGUMENTS requests broader. Load `.dev-team-agents/skills/shared/interaction-patterns/SKILL.md` and use `AskUserQuestion` for every question with a finite set of answers — never a plain-text prompt.

Load `.dev-team-agents/skills/shared/autopilot/SKILL.md`: it is the one home of everything a run does — activation, pre-flight, decision policy, park, checkpoints, budget, morning report and review. This command parses $ARGUMENTS and points to its sections; it never restates them. Load `.dev-team-agents/skills/architecture/orchestration/SKILL.md` (Agent Roster, spawn prompt contract, Spawn Integrity, consolidated summary).

**Agent base path:** `.claude/agents/dev-team/` — spawn each agent by its roster name with the Task tool.

**MANDATORY:** the main conversation is the orchestrator of the run. It owns every question, every CLI call, every step and every checkpoint; it spawns the implementation and review agents itself and never delegates the orchestration to a sub-agent. Do NOT write implementation code in the main context.

Every Task spawn prompt below MUST end with, verbatim: "Close with a plain, concise report only: files changed (paths, no diffs), key decisions and why, and anything the user must know. Do not paste full file contents, command logs, or a play-by-play of intermediate steps."

Every `devteam autopilot` call below carries `--json`. On a refusal, show its `reason` and `hint` in one line each and follow the skill section that called it; never work around a refusal.

---

## Arguments

Read the first word of $ARGUMENTS:

| First word | Section |
|---|---|
| `start` | § Start, with the rest of $ARGUMENTS |
| `resume` | § Resume |
| `review` | § Review |
| `stop` | § Stop |
| empty | § Status |
| anything else | § Start, with the whole of $ARGUMENTS |

`--until HH:MM` and `--for <hours>` are the run's budget (autopilot § Pre-flight point 4): take at most one, pass it to the CLI unchanged and let the CLI validate it. `[DEVTEAM:UNATTENDED]` in $ARGUMENTS stops the command: an autopilot run starts only in an attended session (autopilot § When It Applies).

## Start

For a pending local retry, follow autopilot § Codex Desktop for both activation and continuation instead of starting a new workflow.

1. **Approved plan.** Resolve it in this order:
   - a plan file in the arguments: it must exist; its `**Status:**` line (`.dev-team-agents/skills/shared/docs-sync/SKILL.md` § Document Lifecycle) must say Approved, otherwise present it under the PLAN GATE below;
   - no file, no task: the latest plan approved in this session;
   - a task, or nothing approved yet: run the PLAN GATE below, attended, on the task — with an empty task, ask what to run and stop until the user answers.

   Plan approval is always attended; it is never part of a run. Autopilot § Pre-flight point 1 covers a plan approved only in chat.
2. **Existing run.** `devteam autopilot status --json`; other live runs in `runs` never block a start (autopilot § Parallel runs). A run `active` on this branch or worktree: when its `session_id` is this session, text 1 of autopilot § Next-step Questions; otherwise the reason the start cannot proceed on that branch, with the other-session question of the same section. Then stop. A run `paused-by-user` on it → autopilot § Next-step Questions question 2; when the user picks **End the run**, end it (`end --reason stopped`), print the report, skip question 3 or 4 and continue the start here.
3. **Pre-flight.** Autopilot § Pre-flight, every point, attended. A budget flag in the arguments answers point 4 without asking. This command has no strategy step of its own, so point 6 isolates the run and every spawn of it carries that `WORKTREE_PATH` and `BRANCH`.
4. **An `Autopilot…` label of point 7** → from the run's worktree, with `--allow` exactly as the label grants (autopilot § When It Applies):

   ```bash
   devteam autopilot start --path <worktree> --plan <plan file> --command autopilot [--until HH:MM | --for <hours>] [--allow push] [--allow draft-pr] --step "<title>" … --json
   ```

   One `--step` per row of the plan's Steps table, in order. Run it as this session's own shell call as one plain command with literal arguments, naming the worktree with an absolute `--path` (or running from that directory), never after a `cd` in the same call (autopilot § Parallel runs), keep the `run_id` it returns and pass `--run <run_id>` on every later call. Announce the run per autopilot § Pre-flight → Start.
5. **Execute** the plan as the run's orchestrator: steps in plan order, a `Par.` group spawned in parallel, each step wrapped in autopilot § Progress and Checkpoints; every interruption through § Decision Policy and § Interruption Handling, parked work through § Park, the budget through § Budget and End, and the end through § Morning Report. Each spawn prompt carries `WORKTREE_PATH=<path>`, `BRANCH=<branch>`, `PLAN_APPROVED: <plan file>`, the pre-flight sweep answers, the step's own scope, and: "Before raising any question, apply interaction-patterns § Documented Answer First and report its `Assumptions` and `Answered from` lists; return what still needs a decision as `## Open Decisions` (§ Sub-agent Question Relay). Commit your work on BRANCH."
6. **`Run attended`** → execute the same plan attended, with no run: the same spawns, questions asked with `AskUserQuestion`, then the consolidated summary, the **Review Next-Step Gate** and, when UI changed, the **Visual Check Gate** from the interaction-patterns skill.

## Resume

`devteam autopilot status --json` names the paused run (several: ask which with `AskUserQuestion`). Then:

```bash
devteam autopilot resume --path <run worktree> --run <run-id> [--until HH:MM | --for <hours>] --json
```

`no_paused_run` → show `status` and stop. `not_armed` (resuming needs the user's typed `/devteam:autopilot resume` or a chosen `Autopilot — resume it`, autopilot § When It Applies) → ask question 2 of autopilot § Next-step Questions once; if the answer is `Autopilot — resume it`, run it again. A second `not_armed` is not asked again: show the reason and stop. With `details.unrouted`, show the `devteam sync` hint of autopilot § Pre-flight → Start instead and ask nothing more. On success, announce the run id and its new end time in one line, then continue § Start point 5 from the first step that is neither `done` nor `parked` (autopilot § Progress and Checkpoints → Resume). Never redo a `done` step. Pass `--until` or `--for` only when the user gave one; the CLI keeps a still-future end, else applies the default and caps it at start + 24 h. A refused budget (its `reason` and `hint`) is shown in one line each, then the run stays paused.

## Review

Autopilot § Review, attended, with the run id from the arguments or, without one, the latest run; with several live runs and no id, ask which with `AskUserQuestion`. It needs no active run.

## Stop

`devteam autopilot status --json`. No run → say there is no active or paused run and stop. Typed `stop` ends the run of the session it was typed in (the `runs` entry whose `session_id` is this session's); when it owns several, or when only another session's runs are live, ask which with `AskUserQuestion`. Per autopilot § Budget and End → Stop:

```bash
devteam autopilot end --path <run worktree> --run <run-id> --reason stopped --json
```

Then autopilot § Morning Report for that run id (the run already ended, so its closing `end` is skipped), then its question 3 or 4 (autopilot § Next-step Questions). An agent still running finishes its current work; nothing new is spawned.

## Status

`devteam autopilot status --json`, and print the `devteam autopilot report <run-id>` Markdown verbatim for each live run (several: ask which first). Then:

| State | Next action |
|---|---|
| `active` | Text 1 of autopilot § Next-step Questions when its `session_id` is this session; otherwise the other-session question of that section. No question in the run's own session: the guard would deny it |
| `paused-by-user` | Question 2 of autopilot § Next-step Questions |
| No run | Read `devteam autopilot list --json`. Ask **Review <latest run-id>** (offered when a run exists, recommended when it has decisions) / **Start a run** (§ Start, latest approved plan) / **Nothing now** |

---

**PLAN GATE — applies to § Start when no approved plan exists:**
1. Read `.dev-team-agents/resolved/preferences.json` → `language` field (default: `en`). Use that language for all responses, plans, and questions directed at the user.
2. Present a structured plan following `.dev-team-agents/skills/shared/plan-mode/SKILL.md` and wait for explicit user approval before executing any file operation, command, or decision.
3. Do not execute and then explain — plan first, execute second. If the user says "just do it": write the plan anyway, explain it protects both parties, and wait for approval.

Task: $ARGUMENTS
