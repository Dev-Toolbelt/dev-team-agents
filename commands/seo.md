---
description: SEO quality gate — technical, on-page, Core Web Vitals, AI search (AEO/GEO)
argument-hint: [scope]
---

Load `.dev-team-agents/skills/shared/current-context/SKILL.md` and restrict all work to the active branch/worktree scope unless $ARGUMENTS requests broader. Load `.dev-team-agents/skills/shared/interaction-patterns/SKILL.md` and use `AskUserQuestion` for every question with a finite set of answers — never a plain-text prompt.

**Agent base path:** `.claude/agents/dev-team/` — the agents named below all live there, one file per agent name; spawn each by name with the Task tool.

---

**MANDATORY:** Use the Task tool to spawn the agent below. Do NOT handle this task in the main context — always delegate. The only exception is if the user explicitly asks not to use agents.

Every Task spawn prompt below MUST end with, verbatim: "Before your last paragraph, emit your run-banner table under **Ran on:** exactly as defined in your agent file's `<!-- run-banner -->` block — this is not optional. Then close with a concise report only: files changed (paths, no diffs), key decisions and why, and anything the user must know. Do not paste full file contents, command logs, or a play-by-play of intermediate steps."

**Layout preview.** On a layout-shaped task, ask the **Layout Preview Gate** from the interaction-patterns skill loaded above before the `frontend-developer` spawn below.

- `seo-specialist` — runs the full SEO Quality Gate regardless of the project's Detection Signals posture, since this command is an explicit SEO request. Scope (changed pages, or a full-site sample) follows the sampling rule in `.dev-team-agents/skills/design/seo-optimization/SKILL.md` § Audit Procedure; findings come back in its § Quality Gate Output Format. Its concise report always includes the full Quality Gate block — the finding lines are the hand-off, not an intermediate step

Also spawn if the task includes implementation of the fixes it finds (when $ARGUMENTS contains "implement", "fix", or "apply"):
- `frontend-developer` — spawned only after `seo-specialist` returns; implement the SEO fixes in code. Pass it the gate's `BLOCKER` and `ISSUE` lines (`location → fix`) as the work list — never `PASS` lines or lines tagged `unverified`, which go to the user; for stack-specific fixes it loads `.dev-team-agents/skills/design/seo-optimization/references/framework-recipes.md`

## Session close (mandatory)

After the phases above complete — including any resolution agents:

1. **Session summary** — append this session's contribution to today's entry in `.dev-team-agents/user-data/session-summary.md`: one `### <agent-name>` sub-heading per agent that acted, each with **Done** / **Decisions** / **Next**. Create today's entry if none exists; never overwrite another agent's sub-heading. Skip only if no file was created or modified.
2. **Next step** — if code changed, run the **Review Next-Step Gate** from the interaction-patterns skill loaded above.
3. **Hand off** — on **Don't review**, or when the gate is skipped, the working tree is left dirty on purpose. Close with one line naming the next step: `/devteam:commit` to group and commit the changes, then `/devteam:pr` when the branch is ready for review.

---

**PLAN GATE — mandatory for every spawned agent:**
1. Read `.dev-team-agents/resolved/preferences.json` → `language` field (default: `en`). Use that language for all responses, plans, and questions directed at the user.
2. Present a structured plan following `.dev-team-agents/skills/shared/plan-mode/SKILL.md` and wait for explicit user approval before executing any file operation, command, or decision.
3. Do not execute and then explain — plan first, execute second. If the user says "just do it": write the plan anyway, explain it protects both parties, and wait for approval.

Task: $ARGUMENTS
