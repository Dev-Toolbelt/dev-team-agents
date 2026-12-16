# ADR-0113: Agents emit no run banner; execution evidence is the spawn result and the trace span

**Date:** 2026-12-15
**Status:** Accepted; amends ADR-0062 decision 4
**Deciders:** dev-team-agents maintainers
**Relates to:** [ADR-0062](0062-an-orchestrator-persona-runs-as-the-main-session-and-a-subagentstop-gate-supervises-spawned-agents.md), [ADR-0035](0035-planning-sequence-owned-by-the-main-conversation-per-scope-backlog-and-routing-in-every-provider-s-instruction-file.md), [ADR-0041](0041-execution-trace-kept-beside-the-task-board-record-as-one-span-per-agent-spawn.md), [ADR-0018](0018-the-task-board-is-captured-by-hooks-into-a-machine-local-per-session-record.md)
**Applies to:** `scripts/hooks/lib/subagent-supervision.sh`, `skills/architecture/orchestration/SKILL.md`, `skills/shared/model-identity/SKILL.md`, `helpers/agent-lint.sh`, `scripts/lib/render_provider.py`

## Context

Every agent printed a `| Agent | Tier | Model | Effort |` table at the start and again under
`**Ran on:**` at the end, and the orchestration rules used the returned banner as proof that a
spawned agent ran and as the source of its model. The user asked to remove it from every agent and
sub-agent on every provider. The banner was also unreliable as proof: ADR-0018 measured closing
banners at 0 of 6 multi-message runs, and an orchestrator could type one. The model it showed was
what the agent believed, not what ran.

## Decision

1. **No banner.** No agent or command on claude, opencode or codex carries `## Model Identity`, a
   `<!-- run-banner -->` block, `**Ran on:**` or a closing `## Before You Finish` for it.
   `render_run_banner()` is removed from the renderer. `agent-lint` forbids the markers in agents
   and commands, the agent size cap returns to 200 lines, and a test iterating `ALL_PROVIDERS`
   checks that no rendered agent, command or `.codex/agents/*.toml` contains them. The
   `[DEVTEAM:SESSION_BANNER]` session-start echo is a different banner and is unchanged.
2. **Proof an agent ran** is the spawn tool's own result in the orchestrator's conversation, which
   the harness produces and the orchestrator cannot write. No result, or an error result, is
   `NOT RUN`. The ADR-0041 trace span is the second witness for the app, `devteam trace` and the
   benchmark. Composing a result that was not received stays forbidden.
3. **Model and tier** come from the trace span (Claude hook payload `agent_model`, Codex rollout,
   opencode transcript usage) and from the agent's `tier:` frontmatter through
   `scripts/lib/tiers.json`. Neither is shown in chat. The consolidated summary's Agents table keeps
   agent and result, without a Model column.
4. **The SubagentStop gate (amends ADR-0062 decision 4)** no longer holds an agent for a missing
   banner. It holds a finished `agents/` agent once on an empty final message, and a reviewer or QA
   agent once on a missing `review-result` marker. Everything else in decision 4 holds: built-in
   agents are never held, at most one block per stop, a dedicated Claude Code entry and the Codex
   `subagent-stop/00-supervision.sh`, and no gate on opencode, which has no stop event.
5. **Deprecation.** `model-identity` becomes a stub that says to emit nothing, for one minor
   version per the Immutability Contract, then it is removed. `orphan-skill-scan.sh` allowlists it
   until then, and the benchmark refuses a task that requires it.

## Effect on other ADRs

- **ADR-0062:** status becomes "Accepted; amended by ADR-0113". Its positive consequence about
  catching missing banners now reads as catching empty reports and missing review markers.
- **ADR-0035:** its decision is unchanged. One rejected alternative cited "run-banner evidence";
  that evidence is now the spawn result and the trace span, which a sub-agent run still provides
  and a main-conversation run would not, so the rejection stands.
- **ADR-0041:** the trace becomes the only record of which model ran.
- **ADR-0018:** no change; its measurement is one reason for this decision.

## Consequences

**Positive:** about 0.1-0.15K fewer input tokens and two fewer 40-60 token tables of output per
span (estimated +$0.3-0.6/day with fewer gate holds), and a proof of execution the orchestrator
cannot fake.

**Negative:** the model is no longer visible in chat; the user reads it in the app or
`devteam trace`.

**Risks:** a phantom "done" from an agent that never ran. Mitigation: the proof is the
harness-written spawn result and the no-composing rule keeps its wording. An agent that keeps
printing the table from a project `.agents/` override: the stub tells it to stop, and the lint
and render test cover shipped files.

## Alternatives Considered

| Alternative | Why rejected |
|---|---|
| Keep a Model column filled from the trace span | Not asked for; the model stays available in the app and `devteam trace` |
| No SubagentStop gate for non-reviewers | An empty final report is the cheapest failure to catch and the costliest to miss |
| Delete `model-identity` now | Breaks a project override that still loads it; the contract asks for one minor version |
