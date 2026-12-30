---
description: Implement frontend changes
argument-hint: <task description>
---

Load `.dev-team-agents/skills/shared/current-context/SKILL.md` and restrict all work to the active branch/worktree scope unless $ARGUMENTS requests broader. Load `.dev-team-agents/skills/shared/interaction-patterns/SKILL.md` and use `AskUserQuestion` for every question with a finite set of answers — never a plain-text prompt.

Load `.dev-team-agents/skills/shared/spawn-classifier/SKILL.md` and apply its decision tree to $ARGUMENTS to determine which conditional agents below to spawn.

If the task links a spec (`docs/specs/<feature>.md`) or names a sprint task (`TASK-NNN`), load `.dev-team-agents/skills/shared/spec-gate/SKILL.md` and resolve it per § Task Resolution before anything else — a `draft` spec stops here per § Spec Status; a resolved task is marked `[~] In progress` when its agents are spawned. Every spawned agent below treats the resolved scenarios as the implementation boundary and asks rather than assumes when something isn't covered.

**Tracker** (only when `BACKLOG_LOCATION` is set, not `local`, and names a conforming adapter, per `.dev-team-agents/skills/shared/tracker-protocol/SKILL.md` § Adapter Selection): when the task carries a tracker key — named in $ARGUMENTS, or the resolved task's `**Issue**` — before the first spawn this command decides the branch per the `start` row of § Events (the active non-base branch `current-context` resolved, otherwise a new branch named from the key per § Conventions), passes it as `BRANCH` in every spawn prompt, and runs the remote part of the `start` event, whose Start comment records that branch; the local status is written above. Every spawn prompt says not to write to the tracker and to report the event inputs instead. Under an unattended or autopilot run, its remote writes are deferred per § Consent.

**Agent base path:** `.claude/agents/dev-team/` — the agents named below all live there, one file per agent name; spawn each by name with the Task tool.

**MANDATORY:** Use the Task tool to spawn the agents below. Do NOT write code directly in the main context — always delegate. The only exception is if the user explicitly asks not to use agents.

Every Task spawn prompt below MUST end with, verbatim: "Close with a plain, concise report only: files changed (paths, no diffs), key decisions and why, and anything the user must know. Do not paste full file contents, command logs, or a play-by-play of intermediate steps."

**Layout preview.** On a layout-shaped task, ask the **Layout Preview Gate** from the interaction-patterns skill loaded above before the first spawn.

**Run mode.** Once `frontend-developer`'s plan is approved (`interaction-patterns` § Sub-agent Question Relay), ask the Run mode question of `.dev-team-agents/skills/architecture/orchestration/SKILL.md` § Execution Strategy Gate when its conditions hold. On an `Autopilot…` label run `.dev-team-agents/skills/shared/autopilot/SKILL.md` § Pre-flight, which isolates the run, then its § Start with `--command frontend`, and continue the developer with the run's `WORKTREE_PATH` and `BRANCH`; the phases below then run under autopilot § Decision Policy and close with its § Morning Report instead of Session close step 3.

**If the Phase 2 test gate below resolves `TESTS_REQUIRED=yes` AND a spec was resolved:** test-first for the spec's behavioral scenarios, per the loaded spec-gate skill's § Test-First Derivation — Phase 0 spawns `frontend-test-specialist` alone to derive failing tests from the resolved scenarios and commit them red; Phase 1 then implements until they are green. Visual and styling work outside the scenarios stays test-after in Phase 2.

Phase 1 — spawn in parallel:
- `frontend-developer` — implement the frontend changes
- `ui-ux-designer` — design system adherence and visual decisions (spawn only if the task involves visual design or UX decisions)
- `seo-specialist` — SEO quality gate (spawn when the project matches a Detection Signal in `.dev-team-agents/skills/design/seo-optimization/SKILL.md` — public site, landing page, e-commerce, blog, or any indexable surface)

Phase 2 — Tests (conditional) — spawn after Phase 1 completes:

**Test gate:** resolve `TESTS_REQUIRED` per `.dev-team-agents/skills/shared/auto-routing/SKILL.md` § Test Gate. Spawn the test-specialist below **only if `TESTS_REQUIRED=yes`** (or the key is absent — default to running tests); after a Phase 0, it covers only what the derived tests do not. If `TESTS_REQUIRED=no`, **skip this phase entirely** and go straight to Phase 3.

- `frontend-test-specialist` — write or update tests for the implemented changes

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

**If findings exist**, use `AskUserQuestion` to ask the user what to do. Read `.dev-team-agents/resolved/preferences.json` → `language` (default: `en`) and present the quiz in that language:

```json
{
  "questions": [{
    "question": "Aplicar findings?",
    "header": "Findings",
    "options": [
      { "label": "Aplicar todos os findings (Recomendado)", "description": "Re-spawn frontend-developer + frontend-test-specialist para corrigir tudo." },
      { "label": "Aplicar somente findings do Code Review", "description": "Re-spawn apenas frontend-developer para corrigir os apontamentos de código." },
      { "label": "Aplicar somente findings do QA", "description": "Re-spawn frontend-developer para corrigir o comportamento, mais frontend-test-specialist quando o finding for sobre teste." },
      { "label": "Não aplicar nada agora", "description": "Ignorar os findings por enquanto." },
      { "label": "Outro", "description": "Especificar outra abordagem manualmente." }
    ]
  }]
}
```

Based on the user's choice:
- **Aplicar todos** → spawn `frontend-developer` + `frontend-test-specialist` in parallel via Task tool
- **Code Review** → spawn `frontend-developer` via Task tool to fix the findings
- **QA** → spawn `frontend-developer` via Task tool to fix the behavior, plus `frontend-test-specialist` when a finding is about a missing or wrong test and `TESTS_REQUIRED` is not `no`. A test is never changed to accept the behavior QA rejected.
- **Não aplicar nada agora** → end the review
- **Outro** → ask the user to describe their desired approach, then adapt accordingly

**After the resolution agent(s) complete**, output exactly one line naming what was resolved — the code review findings, the QA findings, or both — matching the option chosen.

## Session close (mandatory)

After the phases above complete — including any resolution agents. When a sprint task was resolved, first set it `[x] Done` if no BLOCKER is open, per `spec-gate` § Task Resolution:

1. **Session summary** — append this session's contribution to today's entry in `.dev-team-agents/user-data/session-summary.md`: one `### <agent-name>` sub-heading per agent that acted, each with **Done** / **Decisions** / **Next**. Create today's entry if none exists; never overwrite another agent's sub-heading. Skip only if no file was created or modified.
2. **Lessons learned (automatic)** — load `.dev-team-agents/skills/shared/feature-learn/SKILL.md` and run its scoped promotion pass; skip silently if it finds nothing to promote.
3. **Visual check** — if UI changed, ask the **Visual Check Gate** from the interaction-patterns skill loaded above.
4. **Hand off** — the working tree is left dirty on purpose. Close with one line naming the next step: `/devteam:commit` to group and commit the changes, then `/devteam:pr` when the branch is ready for review.

---

**PLAN GATE — mandatory for every spawned agent:**
1. Read `.dev-team-agents/resolved/preferences.json` → `language` field (default: `en`). Use that language for all responses, plans, and questions directed at the user.
2. Present a structured plan following `.dev-team-agents/skills/shared/plan-mode/SKILL.md` and wait for explicit user approval before executing any file operation, command, or decision.
3. Do not execute and then explain — plan first, execute second. If the user says "just do it": write the plan anyway, explain it protects both parties, and wait for approval.

Task: $ARGUMENTS
