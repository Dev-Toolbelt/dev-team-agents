---
description: Security audit or vulnerability analysis
argument-hint: [scope or concern]
---

Load `.dev-team-agents/skills/shared/current-context/SKILL.md` and restrict all work to the active branch/worktree scope unless $ARGUMENTS requests broader. Load `.dev-team-agents/skills/shared/interaction-patterns/SKILL.md` and use `AskUserQuestion` for every question with a finite set of answers — never a plain-text prompt.

**Agent base path:** `.claude/agents/dev-team/` — the agents named below all live there, one file per agent name; spawn each by name with the Task tool.

---

**MANDATORY:** Use the Task tool to spawn the agents below in parallel. Do NOT handle this task in the main context — always delegate. The only exceptions are a user who explicitly asks not to use agents, and the full audit mode below.

Every Task spawn prompt below MUST end with, verbatim: "Close with a plain, concise report only: files changed (paths, no diffs), key decisions and why, and anything the user must know. Do not paste full file contents, command logs, or a play-by-play of intermediate steps."

Follow `.dev-team-agents/skills/shared/scoped-test-execution/SKILL.md` § Checks Handoff for your role. This audit has no implementer, so it does not run the handoff set.

- `security-specialist` — vulnerability analysis, OWASP, threat modeling, LGPD/GDPR compliance. Its spawn prompt names `.dev-team-agents/skills/security/owasp-top-10/SKILL.md` and `.dev-team-agents/skills/security/security-checklist/SKILL.md` as its first reads, whatever the size of the change
- `software-architect` — architectural security implications and design mitigations

**Tracker** (only when `BACKLOG_LOCATION` is set, not `local`, and names a conforming adapter, per `.dev-team-agents/skills/shared/tracker-protocol/SKILL.md` § Adapter Selection): a finding the user wants tracked is filed only by this command, through the `security_finding` event of § Events. Every spawn prompt says not to write to the tracker and to report the findings as the event inputs. Under an unattended or autopilot run, its remote writes are deferred per § Consent.

---

**PLAN GATE — mandatory for every spawned agent (see FULL AUDIT MODE below):**
1. Read `.dev-team-agents/resolved/preferences.json` → `language` field (default: `en`). Use that language for all responses, plans, and questions directed at the user.
2. Present a structured plan following `.dev-team-agents/skills/shared/plan-mode/SKILL.md` and wait for explicit user approval before executing any file operation, command, or decision.
3. Do not execute and then explain — plan first, execute second. If the user says "just do it": write the plan anyway, explain it protects both parties, and wait for approval.

**FULL AUDIT MODE:** when $ARGUMENTS matches the Full audit row of `.dev-team-agents/skills/security/third-party-security-skills/SKILL.md` § Routing, this conversation runs that skill's § Full Audit Mode as the parent instead of the two spawns above. Its profile-and-budget approval is the PLAN GATE approval for every agent the workflow spawns: say so in each spawn prompt, and end each one with the spawn-prompt closing sentence above.

Task: $ARGUMENTS
