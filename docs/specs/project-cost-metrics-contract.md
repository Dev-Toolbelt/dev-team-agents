---
spec: project-cost-metrics.md
---

## Contract — Project token and cost metrics

### Ownership and trust boundary

The CLI owns usage normalization, price lookup, snapshots, monetary arithmetic, aggregation and
ranking. The desktop app invokes only CLI reads, validates their JSON and formats the returned
values. It does not read trace files, fetch prices, infer a missing rate or recompute a business
total. All data stays machine-local.

Prices are USD public API list-rate estimates. They are not invoices and do not include
subscriptions, credits, promotions, discounts, negotiated prices, taxes or currency conversion.

### Shared monetary objects

All monetary values are base-10 JSON strings. Rates are USD per one million tokens. A missing rate
is `null`, never numeric zero.

```json
{
  "known_usd": "0.01234",
  "state": "known",
  "priced_tokens": 1240,
  "total_tokens": 1240,
  "basis": "snapshot"
}
```

`state` is `known` when every non-zero token category in the population has a trusted rate,
`partial` when at least one but not all categories can be priced, and `unknown` when none can be
priced. `basis` is `snapshot`, `legacy_current_catalog` or `unavailable`. An aggregate with both
snapshot and legacy priced parts uses `legacy_current_catalog`; project-level pricing metadata uses
`mixed` when both bases occur.

A per-model cost part adds `provider`, nullable `model`, `tokens`, `total_tokens`,
`cache_read_tokens`, nullable `source`, nullable `as_of`, and optional `cache_savings_usd`.
`source` and `as_of` describe that part's rate snapshot. Aggregate cost objects do not promise one
source/date; the project-level `pricing` object exposes the first available source/date as
representative metadata, while every model part retains its own provenance.

A grouped `tasks graph` entry, one per `(provider, model)`, adds optional `calls`: the number of usage
segments grouped into it. The app shows `-` when `calls` is absent. When the grouped segments
disagree on rate snapshot, the entry carries one `source` and one `as_of` (the same convention as the
project-level `pricing` object). Grouped `tokens` and `cache_read_tokens` are `null` when the sum
overflows the token cap. Segments with no priceable model (`model: null`) group into one entry per
provider; the app does not display those entries.

### Execution trace span

New spans add `pricing_schema: 1` and `usage_segments`. Existing `model`, `usage`, `tokens` and
`usage_complete` fields remain compatible. A read never writes a snapshot into a legacy span.

```json
{
  "pricing_schema": 1,
  "usage_segments": [
    {
      "provider": "codex",
      "model": "openai/gpt-5.6-sol",
      "usage": {
        "input": 1000,
        "output": 200,
        "cache_read": 400,
        "cache_write": 0
      },
      "context_tier": 1400,
      "price_snapshot": {
        "currency": "USD",
        "per_million": {
          "input": "1.25",
          "output": "10",
          "cache_read": "0.125"
        },
        "source": "models.dev_cache",
        "as_of": "2026-12-02",
        "context_tier": 0
      }
    }
  ]
}
```

The four usage categories are non-negative safe integers. Capture accepts at most 1,000 provider
segments per activity and at most `9,007,199,254,740,991` tokens per category. Truncation, an
invalid counter or a provider aggregate that cannot be attributed adds an unpriceable segment;
therefore the monetary state becomes `partial` or `unknown` instead of overstating coverage. A
segment may carry `incomplete: true`; it is never priced.

The only tariff source is OpenCode's local `models.json` cache, read at capture time with a 32 MiB
limit. A model must match its provider-qualified catalog key exactly. Required input/output rates
and any optional cache rate must be finite, non-negative and bounded. A context tier selects the
greatest catalog threshold not exceeding the segment context. No source rate is embedded or guessed
by the harness.

Claude Code segments are the final value of each streamed assistant message id; Codex segments are
deltas between cumulative counters under the active turn-context model; OpenCode segments are
deduplicated assistant messages from the child session. These provider records feed the same
provider-neutral snapshot and cost calculation.

### `devteam tasks graph --project <id> --json`

This is an additive extension of ADR-0063 schema 1. Existing graph errors and notices are unchanged;
missing price is a data state, not a command failure.

- Activity nodes add `cost`, descendant-inclusive `subtree_cost`, and `model_costs`.
- `model_costs` holds one entry per `(provider, model)`, combined by the CLI from the node's usage segments, with an optional `calls` count of the segments merged; a consumer must accept its absence (older CLIs list one entry per segment).
- The main node has no own activity cost and uses `subtree_cost` for the session total.
- Turn and session groups add `cost`, equal to the sum of their descendant activity costs.
- Token and cost aggregates come only from trace spans; board-only fallback nodes remain unavailable.

The app keeps the existing graph bounds: 2,000 groups, 5,000 nodes, 10,000 edges, 50 notices and
50 model-cost parts per node. It marks a graph truncated when a structural graph bound is exceeded;
malformed additive costs are dropped rather than converted to zero.

### `devteam insights report --project <id> --json`

The existing report gains this additive object. It returns aggregates and bounded rankings, never
raw project activities.

```json
{
  "project_metrics": {
    "as_of": 1796169600,
    "history_started_at": 1793577600,
    "summary": {
      "activities": 12,
      "completed_activities": 8,
      "tokens": 4500000,
      "estimated_cost": {
        "known_usd": "6.09",
        "state": "partial",
        "priced_tokens": 4200000,
        "total_tokens": 4500000,
        "basis": "snapshot"
      },
      "average_completed_tokens": {
        "value": 520000.0,
        "coverage": { "known": 7, "total": 8 }
      },
      "average_completed_cost": {
        "known_usd": "0.58",
        "denominator": 6,
        "coverage": { "known": 6, "total": 8 }
      }
    },
    "coverage": {
      "token_activities": { "known": 11, "total": 12 },
      "fully_priced_activities": { "known": 9, "total": 12 }
    },
    "trace_coverage": { "included": 4, "excluded": 0 },
    "status_costs": [],
    "providers": [],
    "models": [],
    "top_completed": [],
    "top_completed_excluded": { "partial": 1, "unknown": 1 },
    "agents": [],
    "devteam_agents": [],
    "percentiles": {
      "tokens": { "p50": 400000, "p90": 900000, "denominator": 7 },
      "estimated_cost": { "p50": "0.4", "p90": "1.2", "denominator": 6 }
    },
    "cache_savings": {
      "known_usd": "1.89",
      "state": "partial",
      "cached_tokens": 1100000,
      "coverage": { "known": 8, "total": 9 }
    },
    "pricing": {
      "source": "models.dev_cache",
      "as_of": "2026-12-02",
      "basis": "mixed"
    },
    "trend_period": {
      "from": "2026-12-01",
      "to": "2026-12-02",
      "granularity": "day",
      "timezone": "UTC"
    },
    "trend": []
  },
  "excluded_traces": { "total": 0, "size_limit": 0 }
}
```

Array row schemas are:

| Field | Actual row shape |
|---|---|
| `status_costs[]` | `{status, activities, tokens, estimated_cost}` |
| `providers[]`, `models[]` | `{id, activities, tokens, estimated_cost}` |
| `top_completed[]` | `{activity: {project_id, session_id, span_id, agent, status, provider, model, ended_at}, tokens, estimated_cost}` |
| `agents[]` | `{id, agent, provider, kind, activities, invocations, sessions, tokens, estimated_cost, average_completed_tokens, average_completed_cost_usd, coverage: {tokens, pricing}}` |
| `devteam_agents[]` | `{id, agent, activities, invocations, sessions, tokens, estimated_cost, average_completed_tokens, average_completed_cost_usd, coverage: {tokens, pricing}}` |
| `trend[]` | `{label, activities, tokens, estimated_cost}` |

Every `estimated_cost` uses the shared monetary object. Every coverage object is
`{known: non-negative integer, total: non-negative integer}` with `known <= total`.

Population rules are fixed:

- `summary.tokens` and `summary.estimated_cost` include every activity status with recorded usage.
  `trace_coverage` reports the included/excluded trace population. If any trace is excluded, an
  otherwise-known total estimated cost is downgraded to `partial` so the visible sum cannot imply
  complete project coverage.
- Average tokens uses completed activities with known usage. Average cost uses completed activities
  whose cost state is `known`. Each average publishes its own denominator and completed population.
- Token p50/p90 uses the same completed known-usage population as average tokens. Cost p50/p90 uses
  the same completed fully priced population as average cost. Both use nearest rank: sort ascending
  and select `ceil(p * n)`, one-based.
- `top_completed` contains at most five completed, fully priced activities ordered by cost, end time
  and stable span identity, all descending. `top_completed_excluded` counts partial and unknown
  completed activities separately.
- `status_costs` has one row per recorded status. `providers` and `models` aggregate per-model cost
  parts. `providers` and `models` are ordered by known token total descending, then unavailable
  totals, with stable identifier ties. `agents` remains keyed by provider, kind and agent name and
  reports activities/invocations, distinct sessions, all-status tokens/cost, completed averages and
  token/pricing coverage.
- `devteam_agents` aggregates those same measures by canonical agent name across provider and kind,
  includes only names present in the installed Dev Team Agents catalog, excludes provider built-ins
  and project-specific agents even when their names resemble a framework agent, and returns at most
  10 rows. Rows are ordered by known token total descending, then unavailable totals, with stable
  agent-name ties. `agents` remains additive compatibility data.
- `history_started_at` is the earliest valid activity `started_at` no later than `as_of`; for an
  activity without such a start, its valid non-future `ended_at` is the fallback candidate. It is
  `null` when no candidate exists. It is computed from the full project population even when the
  trend has a requested interval.
- Trend rows use UTC activity completion dates. With no explicit trend interval, the report keeps
  its backward-compatible adaptive full-history series: daily rows coalesce to months after 31
  buckets, then to years after 366 monthly buckets; more than 366 yearly buckets are refused.
  With an explicit inclusive interval, it
  fills every UTC bucket in that interval, uses days for intervals of at most 90 days, months when
  the inclusive month count is at most 366, and years otherwise. A range that would still require
  more than 366 yearly buckets is refused instead of truncated. Empty buckets have zero activities,
  tokens and estimated cost; an activity whose usage or price is missing still lowers the bucket's
  coverage/state and is never represented as known zero. `trend_period` publishes the normalized
  bounds, selected granularity and `timezone: "UTC"`. The series contains at most 366 rows.
- Cache savings compares cache-read input with the same segment's ordinary input rate. Coverage is
  the number of segments with cache-read tokens whose saving is known over all such segments;
  `cached_tokens` includes only the known-saving segments. A negative catalog difference is retained
  rather than rewritten as a saving of zero.

Trace files larger than 64 MiB are excluded from metric populations and counted by both the bounded
top-level `excluded_traces` reason summary and `project_metrics.trace_coverage`. Malformed traces and
traces beyond the existing 500-span writer cap are rejected by both readers and counted under
`excluded_traces.span_limit`; byte-limit exclusions use `size_limit`, and `total` sums both. The report does not fetch
or emit off-machine telemetry.

### Desktop bridge `projectMetrics(projectId, range?)`

The main process accepts one project id matching `[A-Za-z0-9._:-]{1,128}` and an optional
`{from, to}` range whose values are real `YYYY-MM-DD` dates with `from <= to`. A range is passed only
as the paired `--trend-from <from> --trend-to <to>` arguments to
`devteam insights report --project <id>`; one missing bound or an invalid/reversed date is refused.
The bounds are inclusive UTC calendar dates and filter only `project_metrics.trend`; summaries,
coverage, rankings, distributions, percentiles, history start and suggestions retain the full
project population. The desktop's initial range is the first day of the current UTC month through
the current UTC date. The bridge returns the existing `OperationResult` envelope. An
older CLI without `project_metrics` is reported as unsupported/unavailable; it is never presented as
zero usage.

The app refuses an oversized projection rather than silently truncating it: more than 500 status
rows, five Top rows, 366 trend rows, or 200 provider, model or agent rows makes the Metrics read fail.
Malformed optional rows are dropped, malformed coverage becomes unknown, strings are length-bounded,
and counts must be non-negative safe integers. Derived token totals outside this range are `null`
(unavailable), including pricing token coverage; monetary subtotals remain decimal strings with a
`partial` state. Canvas token totals use its existing `0` plus `usage_complete=false` unavailable
representation. Arithmetic means accept finite non-negative fractions within the safe range. It renders a coverage warning whenever
`trace_coverage.excluded` is non-zero. The desktop projection also carries the top-level
`excluded_traces.size_limit` count into its typed `trace_coverage` object. The other project tabs
remain usable when Metrics cannot load.

### Error Format

Existing CLI `--json` and desktop `OperationResult` contracts (ADR-0011 and ADR-0014).

### Dependency Order

Pricing/usage normalization and snapshot persistence land before graph/insights aggregation. Both
additive CLI views land before desktop parsers, Canvas rendering and Project Metrics. Focused backend
and frontend tests are owned with their respective layer; the repository scoped-review gate runs
last.

### Open Points

- none

### Amendment Log

- 2026-12-02 | software-architect | Initial interface contract | Approved full project cost metrics scope
- 2026-12-02 | software-architect | Reconciled the contract with implemented JSON, populations, provenance and defensive limits | Architecture conformance review
- 2026-12-03 | software-architect | Added bounded UTC trend ranges, project-history start and the canonical Dev Team Agents ranking | User-approved Metrics dashboard refinement
- 2026-12-05 | software-architect (board and canvas UX polish) | tasks graph model_costs grouped per (provider, model) with optional calls | plan-board-canvas-ux-polish.md D2, ADR-0063 amendment 2026-12-05

### Review boundary clarifications

- Captured usage, model and price snapshots are immutable across duplicate completion events, including OpenCode hook replays.
- Claude retains at most 1,000 unique message identities during scanning; oversized lines are read with a byte bound. Truncation yields an incomplete segment instead of a complete zero.
- Catalog models with more than 64 price tiers cannot produce a snapshot.
- Optional OpenCode reasoning/cache counters default to zero only when absent; present invalid values remain incomplete.
