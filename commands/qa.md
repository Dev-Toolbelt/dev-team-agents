---
description: Validate feature behavior against acceptance criteria
argument-hint: <feature to validate>
---

Load `.dev-team-agents/skills/shared/current-context/SKILL.md` and restrict all work to the active branch/worktree scope unless $ARGUMENTS requests broader. Load `.dev-team-agents/skills/shared/interaction-patterns/SKILL.md` and use `AskUserQuestion` for every question with a finite set of answers — never a plain-text prompt.

If $ARGUMENTS links a spec or names a sprint task (`TASK-NNN`), load `.dev-team-agents/skills/shared/spec-gate/SKILL.md` and resolve it per § Task Resolution, then pass them as that section says — the verdict is against those scenarios, plus the Spec Sync Gate. With no spec for an existing feature, load the same skill and make its § Retroactive Spec offer first; when declined, validate against what $ARGUMENTS describes and say so in the report.

---

**MANDATORY:** Use the Task tool to spawn the agent below. Do NOT handle this task in the main context — always delegate. The only exception is if the user explicitly asks not to use agents.

Every Task spawn prompt below MUST end with, verbatim: "Close with a plain, concise report only: files changed (paths, no diffs), key decisions and why, and anything the user must know. Do not paste full file contents, command logs, or a play-by-play of intermediate steps."

Before spawning, follow `.dev-team-agents/skills/shared/scoped-test-execution/SKILL.md` § Checks Handoff for your role (owner or not).

- `qa-specialist` at `.claude/agents/dev-team/qa-specialist.md` — validate feature behavior, acceptance criteria, regression, and end-to-end correctness

## After the agent returns

If UI changed, ask the **Visual Check Gate** from the interaction-patterns skill loaded above, built from the agent's **Screens to check** list.

**Tracker** (only when `BACKLOG_LOCATION` is set, not `local`, and names a conforming adapter, per `.dev-team-agents/skills/shared/tracker-protocol/SKILL.md` § Adapter Selection): when the validated work has a tracker key — named in $ARGUMENTS, or the resolved task's `**Issue**` — this command runs the `qa` event of § Events with the agent's verdict; a FAIL whose bug is security-relevant goes through the `security_finding` event instead. The spawn prompt says not to write to the tracker and to report the verdict, the scenarios checked and the bugs found as the event inputs. Under an unattended or autopilot run, its remote writes are deferred per § Consent.

---

**PLAN GATE — mandatory for every spawned agent:**
1. Read `.dev-team-agents/resolved/preferences.json` → `language` field (default: `en`). Use that language for all responses, plans, and questions directed at the user.
2. Present a structured plan following `.dev-team-agents/skills/shared/plan-mode/SKILL.md` and wait for explicit user approval before executing any file operation, command, or decision.
3. Do not execute and then explain — plan first, execute second. If the user says "just do it": write the plan anyway, explain it protects both parties, and wait for approval.

Task: $ARGUMENTS
