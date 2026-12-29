# Plan: two or more sprints run in forks, each on autopilot

**Status:** approved by the user on 2026-12-27 for stages 1 to 4. Stage 5 needs the user present.

## Context

`/devteam:sprint` runs sprints in the calling session and continues on autopilot. Forks of the
session (ADR-0130) start only on `--orchestrate`, on a plain-language request, or with `--all` and
the `native-forks` strategy, and only with the user present. The user wants two or more sprints to
use forks by default and autopilot to stay the default, in the forks too.

## Decisions

| Decision | Source |
|---|---|
| One sprint alone keeps the in-session flow with autopilot | User |
| Two or more sprints use one fork per sprint by default | User |
| Autopilot stays the default and must also cover forks | User |
| Overnight, a dependent sprint builds on its predecessor's branch. The base never gets a merge without the user | User |
| A child gets a one-use grant drawn from the parent's run | Design |
| A child has no push, draft PR or delegation right and ends no later than its parent | Design |
| Claude CLI children stay in `--permission-mode manual`; work that needs a prompt is parked | Existing rule (ADR-0130) |
| Where forks on autopilot are unavailable, the pre-flight asks once | Existing rule (ADR-0130) |
| Ending the parent run stops its children and keeps their commits. Typing in the parent only holds new forks. A crashed parent lets running children finish | Design |

## Mode selection

| Request | Result |
|---|---|
| One sprint, any strategy | In-session flow, on autopilot unless `--attended` |
| Two or more sprints, `<scope> --all`, or plain language naming several | Forks |
| No arguments | One candidate runs in the session. With several, ask which; two or more picks use forks |
| `--orchestrate` | Forks, also for one sprint and also under a stored `worktree` |
| `--attended` with forks | Forks with the user present and a yes per merge |
| Stored `sprint_execution_strategy=worktree` | In-session flow, as before |
| This session already has an active run | Start nothing and point to that run |
| `devteam workflow run`, or nobody can answer | Never forks |

## Stages

Each stage can land on its own.

1. **New default, no authorization change.** Mode selection above; shipped default `native-forks`.
   Until a surface is enabled for forks on autopilot, two or more sprints without `--attended` ask
   once: forks with the user present, or autopilot in this session. Amends ADR-0130 and ADR-0061.
2. **Launch hardening.** An agent must not arm a session by launching or messaging one with a prompt
   that starts with an activation command.
3. **Grants, disabled on every surface.** ADR-0135. A delegate verb, redemption by the prompt hook
   only, child start, branch handover, revocation, a blocking wait on children and a combined report.
4. **Orchestration without the user.** Parent and child rules, dependent-branch merges, parking and
   the morning report. Still disabled.
5. **Live probes with the user**, one surface per change: Claude Desktop, Claude CLI, opencode, Codex
   Desktop. The first failed probe leaves that surface disabled. Codex CLI cannot fork.

## Probe order (stage 5)

1. Hooks fire in the fork with their own session ID and get the brief unchanged.
2. The fork is not reported as a sub-agent.
3. A grant redeems once; a second use fails.
4. Guard, permission denial and Stop continuation work in the child.
5. The parent wakes without its run being paused.
6. Two dependent sprints finish, with one conflict and one parent stopped midway.

## Out of scope

Unattended merge into the base, flags that skip permissions or the sandbox, forks in headless
workflows, and removing the Codex `sprint-run` admission code.
