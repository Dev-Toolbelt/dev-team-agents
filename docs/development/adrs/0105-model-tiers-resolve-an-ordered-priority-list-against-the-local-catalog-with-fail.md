# ADR-0105: Model tiers resolve an ordered priority list against the local catalog with fail-open

**Date:** 2026-12-14  
**Status:** Proposed  
**Deciders:** dev-team-agents maintainers  
**Applies to:** `scripts/lib/tiers.json`, `scripts/lib/devteam/model_availability.py`, `scripts/lib/render_provider.py`, `helpers/agent-lint.sh`, `docs/providers.md`, `docs/install-opencode.md`, `docs/install-codex.md`

## Context

Agents and commands declare one of four tiers. `scripts/lib/tiers.json` held a single model id per tier per provider, and the renderer pinned that exact id into every emitted agent and command artifact. Pinned ids go stale when providers launch new models; one provider already uses fixed aliases to avoid that. Machines also differ — a model configured on one host may be absent on another — and the installer had no way to avoid emitting an id the local environment could not run.

## Decision

We will change each tier's provider value from a single id to an ordered priority list; a plain string stays valid and means a one-item list. At render time the resolver picks the first entry the provider's local catalog reports as available: a CLI catalog listing for two providers, a fixed alias set for the third. Catalog probes are cached per process, bounded by a timeout, and skippable with `DEVTEAM_MODEL_AVAILABILITY=off`. When a probe fails, is unverifiable, or no listed entry matches, the renderer emits one deduplicated warning on stderr and uses index 0 (fail-open). Lint rejects malformed values so a broken `tiers.json` fails the render instead of pinning a wrong id. Source-agent mirrors carry index 0 only.

## Rationale

"Available" means *listed by the local catalog*, not authenticated or within quota — auth and quota are runtime concerns, and probing them would make an otherwise deterministic install stateful and slow. Fail-open was chosen over fail-closed because an offline or partially configured machine must still be able to install; a warning records the degraded choice without blocking setup. A single string kept its meaning so existing tier entries need no migration. Index 0 remains the stable primary that mirrors and documentation display, while the rest of the list is install-time fallback only.

## Consequences

### Positive
- Rendered artifacts adapt to the models actually installed on the machine.
- Offline and partially configured machines still install; the degraded choice is visible as a warning.
- Malformed priority values fail lint instead of silently resolving to a wrong model.
- `DEVTEAM_MODEL_AVAILABILITY=off` gives tests and deterministic installs a probe-free path.

### Negative
- Fail-open can pin a model that is listed but not runnable; only a warning signals it.
- Catalogs are a snapshot at install time, so re-running install is required to re-evaluate the list.
- Source-agent mirrors hold only index 0, so they cannot express the fallback chain.

### Neutral
- Runtime fallback on a failed request remains the provider's own concern, not the renderer's.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Keep one pinned id per tier per provider | Ids go stale on model launches; no adaptation to what is installed. |
| Fail closed — abort install when nothing is available | An offline or partially configured machine could not install at all. |
| Resolve the model at agent runtime instead of render time | Rendering happens once; behavior would drift from the checked source mirror and break parity across providers. |
| Probe authentication or quota, not just the catalog | Slow, stateful, and out of scope for a deterministic install. |
