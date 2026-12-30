---
description: Fix a bug — auto-routes to backend, frontend, or mobile
argument-hint: <bug description>
---

Load `.dev-team-agents/skills/shared/current-context/SKILL.md` and restrict all work to the active branch/worktree scope unless $ARGUMENTS requests broader. Load `.dev-team-agents/skills/shared/interaction-patterns/SKILL.md` and use `AskUserQuestion` for every question with a finite set of answers — never a plain-text prompt.

Load `.dev-team-agents/skills/shared/spawn-classifier/SKILL.md` and apply its decision tree to $ARGUMENTS to determine which conditional agents below to spawn.

**Agent base path:** `.claude/agents/dev-team/` — the agents named below all live there, one file per agent name; spawn each by name with the Task tool.

If the bug links a spec (`docs/specs/<feature>.md`) or names a sprint task (`TASK-NNN`), load `.dev-team-agents/skills/shared/spec-gate/SKILL.md` and resolve it per § Task Resolution (it flips the task's status as that section says); a non-trivial bug in an existing feature with no spec gets the § Retroactive Spec offer first — treat its Given/When/Then as the fix boundary and ask rather than assume when something isn't covered. This also loads its § Test-First Derivation rule, used below.

**Tracker** (only when `BACKLOG_LOCATION` is set, not `local`, and names a conforming adapter, per `.dev-team-agents/skills/shared/tracker-protocol/SKILL.md` § Adapter Selection): before the first spawn, this command runs the `start` event of § Events for the tracker key $ARGUMENTS names, or for the resolved task's `**Issue**`. With no key, first offer to create a `bug` task for this fix (§ Entities and Fields, § Consent), then start it; a security-relevant bug goes through the `security_finding` event instead. The branch is decided before that spawn per the `start` row (the active non-base branch `current-context` resolved, otherwise a new branch named from the key per § Conventions), passed as `BRANCH` in every spawn prompt, and recorded by the Start comment. Every spawn prompt says not to write to the tracker and to report the event inputs instead. Under an unattended or autopilot run, its remote writes are deferred per § Consent.

**MANDATORY:** Use the Task tool to spawn the agents below. Do NOT write code directly in the main context — always delegate. The only exception is if the user explicitly asks not to use agents.

Every Task spawn prompt below MUST end with, verbatim: "Close with a plain, concise report only: files changed (paths, no diffs), key decisions and why, and anything the user must know. Do not paste full file contents, command logs, or a play-by-play of intermediate steps."

**Test gate:** resolve `TESTS_REQUIRED` per `.dev-team-agents/skills/shared/auto-routing/SKILL.md` § Test Gate.

**Layout preview.** On a layout-shaped task, ask the **Layout Preview Gate** from the interaction-patterns skill loaded above before the first spawn.

**If `TESTS_REQUIRED=no`:** Phase 1 — spawn based on where the bug lives (in parallel if both apply):
- `backend-developer` — fix backend issues (spawn if the bug is in server-side code)
- `frontend-developer` — fix frontend issues (spawn if the bug is in client-side code)
- `mobile-developer` — diagnose and fix bugs in mobile-specific code (spawn if the bug is in mobile code: ios/, android/, *.swift, *.kt, App.tsx, pubspec.yaml, *.dart)

Write no tests. The developer still reproduces the bug before editing and repeats the same steps after the fix (`scoped-test-execution` § Proof of Behavior).

**If `TESTS_REQUIRED=yes` (or the key is absent — default to running tests):** test-first — a failing regression test is written before the fix, per track:

- Phase 1a — spawn the test author(s) for the touched track(s) (`backend-test-specialist`, `frontend-test-specialist`, and/or `mobile-developer` in a tests-only spawn for Flutter/native) to write a test that reproduces the bug and fails against the current (broken) code with the reported symptom, not a setup error. Derive the repro from the bug description in `$ARGUMENTS` as an implicit Given (repro state) / When (triggering action) / Then (expected correct behavior) — or from the linked spec's Given/When/Then if one exists, per the loaded skill's Test-First Derivation rule. If the expected correct behavior is ambiguous from the description alone, stop and ask via `AskUserQuestion` rather than guessing an assertion.
- Phase 1b — after Phase 1a's tests are committed red, spawn the matching developer agent(s) in parallel to fix the bug until those tests and the ones covering the touched code and its direct dependents are green:
  - `backend-developer` (if backend was touched)
  - `frontend-developer` (if frontend was touched)
  - `mobile-developer` (if mobile was touched — same detection signals as above)

## Next step (mandatory)

Before the review, follow `.dev-team-agents/skills/shared/scoped-test-execution/SKILL.md` § Checks Handoff for your role (owner or not).

After the agents complete, if code changed, run the **Review Next-Step Gate** from the interaction-patterns skill loaded above.

Then, if the fix touched UI, ask the **Visual Check Gate** from the same skill — after the review and any applied findings.

When a sprint task was resolved: after the review returns with no open BLOCKER, set it `[x] Done` per `spec-gate` § Task Resolution (which also runs the `implemented` check). If the user declined the review, leave it `[~] In progress` and say so.

---

**PLAN GATE — mandatory for every spawned agent:**
1. Read `.dev-team-agents/resolved/preferences.json` → `language` field (default: `en`). Use that language for all responses, plans, and questions directed at the user.
2. Present a structured plan following `.dev-team-agents/skills/shared/plan-mode/SKILL.md` and wait for explicit user approval before executing any file operation, command, or decision.
3. Do not execute and then explain — plan first, execute second. If the user says "just do it": write the plan anyway, explain it protects both parties, and wait for approval.

Task: $ARGUMENTS
