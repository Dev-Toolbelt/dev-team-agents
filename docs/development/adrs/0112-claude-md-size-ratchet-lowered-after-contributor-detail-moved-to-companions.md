# ADR-0112: The CLAUDE.md size ratchet drops to 330/350 lines after more contributor detail moved to companions

**Date:** 2026-12-15
**Status:** Accepted; amends ADR-0104
**Deciders:** dev-team-agents maintainers
**Applies to:** `CLAUDE.md`, `AGENTS.md`, `CLAUDE-md/*.md`, `helpers/size-limits.sh`

## Context

ADR-0104 moved the authoring standards into a lazily loaded companion and set the `CLAUDE.md`
ratchet to warn at 520 and fail at 560 lines. By 2026-12-15 the file was back to 485 lines /
40,877 bytes, about 11K tokens in every session of this repository (18.5% of sampled sub-agent
spans carried it). Most of the growth was contributor detail of the same kind ADR-0104 moved out:
machine-local records, the v3 store narrative, plugins, the integrated updater, agent memory, push
and CI, and the orphan scan.

## Decision

Apply ADR-0104's rule to those sections too. Each keeps its rule and its emphasis in `CLAUDE.md`
as a short summary with a `→ See` pointer; the detail moves verbatim into a `CLAUDE-md/` companion
(`agent-memory.md`, `integrated-updater.md`, `machine-local-records.md`, `plugins.md`,
`push-and-ci.md`, `orphan-skill-scan.md`, `skill-registry.md`, `preferences-mirrors.md`,
`v3-store.md`). The Commit Rule and the pre-compact marker blocks stay byte-identical.

The ratchet in `helpers/size-limits.sh` moves to **warn at 330, fail at 350 lines** (baseline 307
lines / 22,665 bytes). `AGENTS.md` stays pointer-only and no longer quotes a size.

**The plan's target of at most 20K characters was missed and the result is accepted.** The file
ends at about 22.6K bytes. Getting below 20K would mean moving rules whose force has to stay in the
always-loaded file (the Provider Parity Rule, the Scoped Review table, the Commit Rule and the
pre-compact block, which hooks and markers depend on). The ratchet holds the result where it is.

ADR-0104's other decisions hold: companions load by trigger, rules are never restated, and the
two user-invocable tables consumed by `orphan-skill-scan.sh` stay inline.

## Consequences

**Positive:** about 4.5K fewer tokens in every session of this repository on every provider.

**Negative:** a contributor follows one more pointer for the moved detail.

**Risks:** a summary that drops a rule's force. Mitigation: the move was verbatim and each summary
keeps the rule; the ratchet stops regrowth.

## Alternatives Considered

| Alternative | Why rejected |
|---|---|
| Keep 520/560 | Lets the file grow back by 200+ lines before anything fails |
| Edit ADR-0104 in place | It is Accepted; the lifecycle records a change with a new ADR |
