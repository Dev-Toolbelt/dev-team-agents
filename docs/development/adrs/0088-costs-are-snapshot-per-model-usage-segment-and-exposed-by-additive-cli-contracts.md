# ADR-0088: Costs are snapshot per model usage segment and exposed by additive CLI contracts

**Date:** 2026-12-02
**Status:** Accepted
**Deciders:** dev-team-agents maintainers
**Applies to:** `scripts/lib/devteam/usage.py`, `scripts/lib/devteam/trace.py`, `scripts/lib/devteam/graph.py`, `scripts/lib/devteam/insights.py`, `opencode/plugin/dev-team-agents.ts`, `app/src/shared/api.ts`, `app/src/cli/operations.ts`, `app/src/renderer/screens/Canvas*`, `app/src/renderer/screens/ProjectMetrics.tsx`

## Context

Execution traces keep provider-neutral token counts but flatten an activity to one model and have no stable
monetary interpretation. Calculating in the renderer would duplicate provider and price rules, while applying
the current catalog on every read would change historical totals after a price update. Provider records can
also contain multiple models and context-dependent rates. Costs must remain honest when usage or pricing is
missing, and the desktop app remains a pure CLI client under ADR-0011 and ADR-0015.

## Decision

1. Provider readers normalize request-level usage into segments keyed by provider, canonical model and effective
   price tier while retaining the existing aggregate fields for compatibility.
2. A newly settled segment snapshots its USD-per-million rates, source and catalog date. Cost uses decimal
   arithmetic over input, output, cache-read and cache-write tokens and is rounded only for presentation.
3. A legacy span is estimated from the current catalog without being rewritten and is marked
   `legacy_current_catalog`. Missing rates produce partial or unknown coverage, never zero.
4. `tasks graph` and `insights report` expose additive cost and coverage fields. The app consumes them and does
   not re-price activities. Every cost surface calls the result an API-list-price estimate, not a bill.
5. A safety limit that excludes a trace is part of the response contract: trace coverage becomes incomplete and
   an otherwise-known project total cost becomes partial. The desktop must show that state rather than silently
   presenting the included subset as complete.
6. A chart date range is an inclusive UTC view over the trend only. Project totals, rankings, coverage and the
   first recorded activity remain full-history facts. The CLI returns the normalized period and its granularity;
   the renderer never re-aggregates activities.
7. The compatibility agent projection retains provider-qualified identities. A separate bounded projection for
   the dashboard aggregates only names from the installed Dev Team Agents catalog, across providers and kinds,
   and excludes provider built-ins and project-specific agents.

## Consequences

### Positive
- Historical estimates for new activities remain stable when catalog prices change.
- One provider-neutral calculation feeds Canvas and project metrics.
- Multiple models and cache categories are attributed without double counting.

### Negative
- Existing traces cannot recover request-level tiers and remain explicitly approximate.
- Price snapshots enlarge machine-local traces and require catalog maintenance.
- A trace beyond the report's documented safety bound is excluded as a visible coverage gap rather than read
  without a resource limit.

### Neutral
- Subscription, credit, discount and negotiated billing remains outside the system; displayed USD is a list-rate estimate.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Re-price every read from the current catalog | Historical totals drift and the word “spent” becomes misleading. |
| Calculate in React | Duplicates pricing rules, violates the CLI-client boundary and makes parity hard to test. |
| Store one cost beside an aggregate model | Cannot represent multiple models, token categories or context tiers. |

## Amendments

### 2026-12-03: bounded trend periods and canonical agent ranking

The Metrics refinement adds `history_started_at`, paired UTC trend bounds, explicit trend-period metadata and a
top-10 catalog-derived Dev Team Agents projection. These are additive fields. The original provider-qualified
`agents` rows remain available, so older consumers keep their existing attribution contract.
