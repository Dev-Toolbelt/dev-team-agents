# ADR-0110: Approval gates end a sub-agent, long gaps continue in a fresh spawn, and the main session owns implementation spawns

**Date:** 2026-12-15
**Status:** Accepted
**Deciders:** dev-team-agents maintainers
**Relates to:** [ADR-0062](0062-an-orchestrator-persona-runs-as-the-main-session-and-a-subagentstop-gate-supervises-spawned-agents.md) (SubagentStop send-back), [ADR-0064](0064-execution-agents-look-in-the-project-documents-before-asking-and-the-orchestrator-answers-what-a-document-settles.md) (the orchestrator answers what a document settles), [ADR-0058](0058-agents-run-the-commands-they-can-and-pause-only-for-interactive-steps.md), [ADR-0061](0061-the-sprint-is-the-isolation-unit-and-independent-sprints-run-in-parallel.md), [ADR-0089](0089-an-attended-session-can-run-on-autopilot-questions-are-deferred-to-a-log-and-unsafe-work-is-parked.md), [ADR-0095](0095-autopilot-runs-are-isolated-per-worktree-and-branch-and-bound-to-the-caller-s.md)
**Applies to:** `skills/architecture/orchestration/SKILL.md`, `skills/shared/interaction-patterns/SKILL.md`, `skills/shared/plan-mode/SKILL.md`, `skills/shared/token-efficiency/SKILL.md`, `skills/shared/github-actions/SKILL.md`, `agents/software-architect.md`

## Context

Devteam sub-agents cost about $1,471 at list prices over 2026-12-01..15. Cache writes were 41% of
it, and 35% of those writes were re-writes after the 5-minute prompt cache expired: 373 events,
median 155K tokens each. Every sub-agent write uses the 5-minute TTL. By cause:

| Cause | Share of re-writes |
|---|---|
| A finished sub-agent resumed by a new message after a median 13 idle minutes (plan approval, review findings, fix rounds) | 61% |
| `software-architect`, running as a sub-agent, blocked on a foreground child agent | 23% |
| Foreground sleeps, polls and test runs over 5 minutes | 13% |
| Hand-back waits | 3% |

A 1-hour TTL was modelled and rejected: globally it loses about $4.1/day, because a 1-hour write
costs 2x base input against 1.25x for a 5-minute write. A per-agent TTL for the architect is
deferred until this decision is measured.

## Decision

1. **A gate ends the sub-agent (A1).** At an approval gate, an `## Open Decisions` block or a
   review round, the sub-agent returns its report and stops. The orchestrator notes when it
   returned. Under about 4 minutes, it continues the same agent with the provider's continuation
   mechanism (`SendMessage` on Claude Code). At about 4 minutes or more, or with no continuation
   mechanism, it spawns a fresh agent of the same type whose prompt is a written hand-off: the plan
   or findings file path and the step or rows it owns, the answered decisions, the files the earlier
   agent touched, then the Fixed tail. A plan that exists only in a returned message is written to a
   file first. The stalled-agent nudge and the ADR-0062 SubagentStop send-back are not gates and keep
   using the continuation mechanism.
2. **The main session owns implementation spawns (A2).** A `software-architect` spawned as a
   sub-agent spawns no implementation agents. It returns the plan and a spawn list (agent, step,
   files, Par. group, dependencies) and stops; the main session spawns.
3. **No blocking wait over about 270 s (A3).** A foreground command's timeout stays at or under
   about 270 s. Longer test suites, builds and CI watches run in the background and are checked in
   waits of at most about 270 s each.

Canonical homes: orchestration § Continuation After a Gate (A1), `agents/software-architect.md`
(A2), `token-efficiency` rule 13 (A3). `interaction-patterns`, `plan-mode` and `github-actions` point
to them.

## Consistency with related decisions

- **ADR-0062:** the SubagentStop send-back is unchanged; it is explicitly outside the gate rule.
- **ADR-0064:** the orchestrator still answers what a document settles. The answers now reach the
  work through § Continuation After a Gate: the same agent after a short gap, else a fresh spawn
  carrying them.
- **ADR-0058:** agents still run what they can and pause only for interactive steps. The pause is
  now a return, not a wait.
- **ADR-0061:** sprint waves are spawned by the orchestrator in the main conversation; nothing in
  them resumes an idle sub-agent across a gate.
- **ADR-0089 / ADR-0095:** autopilot runs in the main session and its guard refuses run calls from
  a sub-agent. Decision Policy answers without waiting for the user, so gaps are short; the same
  threshold applies. No autopilot step resumes an idle sub-agent.

## Consequences

**Positive:** removes most of the 61% and 23% re-write causes and the foreground-wait share,
estimated at +$7-9/day. A2 also removes a nesting level the main session could not see.

**Negative:** a fresh spawn pays the first-request cost again (about 56K tokens median, mostly
cached prefix) and may repeat part of the investigation.

**Risks:** a thin hand-off makes the fresh agent redo the work. Mitigation: the hand-off names the
file, decisions and touched paths; the benchmark's arm 1 compares turns and rework against arm 0.
The 4-minute and 270-second figures are set against the 5-minute TTL; a provider TTL change
requires revisiting them.

## Alternatives Considered

| Alternative | Why rejected |
|---|---|
| Global 1-hour sub-agent TTL | Net loss of about $4.1/day on the measured mix |
| Keep sub-agents waiting at gates | The cause of 61% of re-writes |
| Let a sub-agent architect keep spawning, with a longer TTL for it only | Deferred, not rejected: revisited after the benchmark |
