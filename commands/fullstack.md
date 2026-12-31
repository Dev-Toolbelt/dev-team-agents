---
description: Implement full-stack changes end-to-end
argument-hint: [--attended] <task description>
---

Load `.dev-team-agents/skills/shared/current-context/SKILL.md` and restrict all work to the active branch/worktree scope unless $ARGUMENTS requests broader. Load `.dev-team-agents/skills/shared/interaction-patterns/SKILL.md` and use `AskUserQuestion` for every question with a finite set of answers — never a plain-text prompt.

Load `.dev-team-agents/skills/shared/spawn-classifier/SKILL.md` and apply its decision tree to $ARGUMENTS to determine which conditional agents below to spawn.

If the task links a spec (`docs/specs/<feature>.md`) or names a sprint task (`TASK-NNN`), load `.dev-team-agents/skills/shared/spec-gate/SKILL.md` and resolve it per § Task Resolution before anything else — a `draft` spec stops here per § Spec Status; a resolved task is marked `[~] In progress` when its agents are spawned. Every spawned agent below treats the resolved scenarios as the implementation boundary and asks rather than assumes when something isn't covered.

**Tracker** (only when `BACKLOG_LOCATION` is set, not `local`, and names a conforming adapter, per `.dev-team-agents/skills/shared/tracker-protocol/SKILL.md` § Adapter Selection): when the task carries a tracker key — named in $ARGUMENTS, or the resolved task's `**Issue**` — before the first spawn this command decides the branch per the `start` row of § Events (the active non-base branch `current-context` resolved, otherwise a new branch named from the key per § Conventions), passes it as `BRANCH` in every spawn prompt, and runs the remote part of the `start` event, whose Start comment records that branch; the local status is written above. Every spawn prompt says not to write to the tracker and to report the event inputs instead. Under an unattended or autopilot run, its remote writes are deferred per § Consent.

**Agent base path:** `.claude/agents/dev-team/` — the agents named below all live there, one file per agent name; spawn each by name with the Task tool.

**MANDATORY:** Use the Task tool to spawn the agents below. Do NOT write code directly in the main context — always delegate. The only exception is if the user explicitly asks not to use agents.

Every Task spawn prompt below MUST end with, verbatim: "Close with a plain, concise report only: files changed (paths, no diffs), key decisions and why, and anything the user must know. Do not paste full file contents, command logs, or a play-by-play of intermediate steps."

**Test gate:** resolve `TESTS_REQUIRED` per `.dev-team-agents/skills/shared/auto-routing/SKILL.md` § Test Gate.

**Layout preview.** On a layout-shaped task, ask the **Layout Preview Gate** from the interaction-patterns skill loaded above before the first spawn.

**Run mode.** `--attended` anywhere in $ARGUMENTS → remove it before anything else and run attended: no autopilot pre-flight, no run. Otherwise, once the Phase 1 plan is approved (the PLAN GATE below, including a plan a spawned agent returns for approval) and before Phase 1 writes, run autopilot § Pre-flight (`.dev-team-agents/skills/shared/autopilot/SKILL.md`). Plan approval and the pre-flight are always attended. This command has no strategy step, so point 6 isolates the run and every spawn below carries its `WORKTREE_PATH` and `BRANCH`. On an `Autopilot…` label of point 7, from the worktree: `devteam autopilot start --path <worktree> --plan <plan file> --command fullstack [--until HH:MM | --for <hours>] [--allow <what the label grants>] --step "<title>" … --json`, one `--step` per Steps row, in order; **Run attended** continues with no run. While a run is active, the phases follow orchestration § Autonomous Sprint Protocol, each plan step wrapped in autopilot § Progress and Checkpoints, and a question goes through autopilot § Decision Policy and § Interruption Handling instead of `AskUserQuestion`.

**Frontend track** — test-after, except for a resolved spec's behavioral scenarios: when `TESTS_REQUIRED=yes` (or absent) and a spec was resolved, a Phase 0 spawns `frontend-test-specialist` alone to derive failing tests from those scenarios (spec-gate § Test-First Derivation) before Phase 1. Visual/UX work outside the scenarios stays test-after — it does not benefit from test-first:
- Phase 1 — spawn `frontend-developer` (implement client-side changes), `ui-ux-designer` (if visual/UX decisions are involved), `seo-specialist` (if the project matches a Detection Signal in `.dev-team-agents/skills/design/seo-optimization/SKILL.md`)
- Phase 2 — if `TESTS_REQUIRED=yes` (or absent), spawn `frontend-test-specialist` after `frontend-developer`/`ui-ux-designer`/`seo-specialist` complete

**Backend track:**

**If `TESTS_REQUIRED=no`:** Phase 1 — spawn `backend-developer` (+ `database-specialist` if DB changes are involved), in parallel with the frontend track above. Skip straight to Phase 3.

**If `TESTS_REQUIRED=yes` (or absent) AND the task links a spec (`docs/specs/<feature>.md`):** follow the loaded spec-gate skill's § Test-First Derivation — test-first, not test-after, for this track only:
- Phase 1a — spawn `backend-test-specialist` alone: derive failing tests from the resolved scenarios, commit them red.
- Phase 1b — after Phase 1a completes, spawn `backend-developer` (+ `database-specialist` if DB changes are involved) to implement until the derived tests are green plus the rest of its scope.
- This track's ordering does not block the frontend track — the two run independently in parallel.

**If `TESTS_REQUIRED=yes` but no spec is linked:** Phase 1 — spawn `backend-developer` (+ `database-specialist` if DB changes are involved), in parallel with the frontend track. Phase 2 — spawn `backend-test-specialist` after Phase 1 completes.

Each test-specialist has no data dependency on the other track's output — the two may run in parallel with each other and even overlap with a still-running agent on the other track.

## Phase 3 — Mandatory review handoff (automatic)

After Phase 1 (and Phase 2, if it ran) complete, **always** spawn the following in parallel via the Task tool — no user confirmation, this handoff is mandatory:

Before spawning, follow `.dev-team-agents/skills/shared/scoped-test-execution/SKILL.md` § Checks Handoff for your role (owner or not).

- `code-reviewer` — scope: all files changed this session (`git diff` against the base branch)
- `qa-specialist` — scope: validate the behavior of the changes against acceptance criteria and regression risk; when a spec was resolved, pass it per `spec-gate` § Task Resolution

**After both complete**, merge their BLOCKING and SUGGESTION findings and present them to the user in the `review-result` skill § Findings Presentation, with a closing 1–2 sentence verdict and recommended next step.

If both agents report no findings, output exactly:

```
Post-implementation review: no issues found.
```

Then add the **Verified:** lines the agents returned (`review-result` skill § Clean Verdict Evidence).

**If findings exist** and a run is active, apply all of them — the first option below, as under `review_gate_mode=auto` — and say so in one line. **Otherwise**, use `AskUserQuestion` to ask the user what to do. Read `.dev-team-agents/resolved/preferences.json` → `language` (default: `en`) and present the quiz in that language:

```json
{
  "questions": [{
    "question": "Aplicar findings?",
    "header": "Findings",
    "options": [
      { "label": "Aplicar todos os findings (Recomendado)", "description": "Re-spawn backend-developer + frontend-developer + backend-test-specialist + frontend-test-specialist para corrigir tudo." },
      { "label": "Aplicar somente findings do Code Review", "description": "Re-spawn apenas backend-developer + frontend-developer para corrigir os apontamentos de código." },
      { "label": "Aplicar somente findings do QA", "description": "Re-spawn o(s) developer(s) correspondente(s) para corrigir o comportamento, mais o test-specialist correspondente quando o finding for sobre teste." },
      { "label": "Não aplicar nada agora", "description": "Ignorar os findings por enquanto." },
      { "label": "Outro", "description": "Especificar outra abordagem manualmente." }
    ]
  }]
}
```

Based on the user's choice:
- **Aplicar todos** → spawn `backend-developer` + `frontend-developer` + `backend-test-specialist` + `frontend-test-specialist` in parallel via Task tool
- **Code Review** → spawn `backend-developer` + `frontend-developer` in parallel via Task tool
- **QA** → spawn the matching developer(s) (`backend-developer`, `frontend-developer`) via Task tool to fix the behavior, plus the matching test specialist when a finding is about a missing or wrong test and `TESTS_REQUIRED` is not `no`. A test is never changed to accept the behavior QA rejected.
- **Não aplicar nada agora** → end the review
- **Outro** → ask the user to describe their desired approach, then adapt accordingly

**After the resolution agent(s) complete**, output exactly one line naming what was resolved — the code review findings, the QA findings, or both — matching the option chosen.

## Session close (mandatory)

After the phases above complete — including any resolution agents. When a sprint task was resolved, first set it `[x] Done` if no BLOCKER is open, per `spec-gate` § Task Resolution:

1. **Session summary** — append this session's contribution to today's entry in `.dev-team-agents/user-data/session-summary.md`: one `### <agent-name>` sub-heading per agent that acted, each with **Done** / **Decisions** / **Next**. Create today's entry if none exists; never overwrite another agent's sub-heading. Skip only if no file was created or modified.
2. **Lessons learned (automatic)** — load `.dev-team-agents/skills/shared/feature-learn/SKILL.md` and run its scoped promotion pass; skip silently if it finds nothing to promote.
3. **Visual check** — if UI changed, ask the **Visual Check Gate** from the interaction-patterns skill loaded above; under a run, the changed screens go under the report's **Screens to check** instead.
4. **Hand off** — under a run, the steps were committed as checkpoints: close with autopilot § Morning Report, which ends the run. Attended, the working tree is left dirty on purpose. Close with one line naming the next step: `/devteam:commit` to group and commit the changes, then `/devteam:pr` when the branch is ready for review.

---

**PLAN GATE:** Applies to Phase 1 and to the resolution agents re-spawned after findings — both write files. It does NOT apply to Phase 3's `code-reviewer`/`qa-specialist` handoff, which the command spawns automatically ("no user confirmation") because it's pure review/validation that produces a report, not a file change.
1. Read `.dev-team-agents/resolved/preferences.json` → `language` field (default: `en`). Use that language for all responses, plans, and questions directed at the user.
2. Present a structured plan following `.dev-team-agents/skills/shared/plan-mode/SKILL.md` and wait for explicit user approval before executing any file operation, command, or decision.
3. Do not execute and then explain — plan first, execute second. If the user says "just do it": write the plan anyway, explain it protects both parties, and wait for approval.

Task: $ARGUMENTS
