import type {
  CostEstimate,
  ProjectMetricCoverage,
  ProjectMetricDistribution,
  ProjectMetricCostRow,
  ProjectMetricTrendPeriod,
  ProjectMetrics,
} from "./api.js";

const unknownCost: CostEstimate = {
  known_usd: null,
  state: "unknown",
  priced_tokens: 0,
  total_tokens: 0,
  basis: "unavailable",
  source: null,
  as_of: null,
};
const record = (value: unknown): value is Record<string, unknown> =>
  value !== null && typeof value === "object" && !Array.isArray(value);
const count = (value: unknown) =>
  typeof value === "number" && Number.isSafeInteger(value) && value >= 0
    ? value
    : 0;
const optionalCount = (value: unknown) =>
  typeof value === "number" && Number.isSafeInteger(value) && value >= 0
    ? value
    : null;
const averageNumber = (value: unknown) =>
  typeof value === "number" &&
  Number.isFinite(value) &&
  value >= 0 &&
  value <= Number.MAX_SAFE_INTEGER
    ? value
    : null;
const text = (value: unknown, max: number) =>
  typeof value === "string" && value.length > 0 && value.length <= max
    ? value
    : null;
const decimal = (value: unknown) =>
  typeof value === "string" && /^\d+(?:\.\d+)?$/.test(value) ? value : null;
const signedDecimal = (value: unknown) =>
  typeof value === "string" && /^-?\d+(?:\.\d+)?$/.test(value) ? value : null;
const MAX_ROWS = 500;
const MAX_TREND_ROWS = 366;
const MAX_DISTRIBUTION_ROWS = 200;

function isoTimestamp(value: unknown): string | null {
  if (typeof value !== "number" || !Number.isSafeInteger(value) || value < 0)
    return null;
  const timestamp = new Date(value * 1000);
  return Number.isNaN(timestamp.getTime()) ? null : timestamp.toISOString();
}

function isoDate(value: unknown): string | null {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value))
    return null;
  const parsed = new Date(`${value}T00:00:00.000Z`);
  return Number.isNaN(parsed.getTime()) ||
    parsed.toISOString().slice(0, 10) !== value
    ? null
    : value;
}

function trendPeriod(value: unknown): ProjectMetricTrendPeriod | null {
  if (!record(value)) return null;
  const from = isoDate(value.from);
  const to = isoDate(value.to);
  const granularity = value.granularity;
  if (
    from === null ||
    to === null ||
    from > to ||
    value.timezone !== "UTC" ||
    !["day", "month", "year"].includes(String(granularity))
  )
    return null;
  return {
    from,
    to,
    granularity: granularity as ProjectMetricTrendPeriod["granularity"],
    timezone: "UTC",
  };
}

function tokenOrder(
  rows: readonly ProjectMetricDistribution[],
): ProjectMetricDistribution[] {
  return [...rows].sort((left, right) => {
    if (left.tokens === null && right.tokens !== null) return 1;
    if (left.tokens !== null && right.tokens === null) return -1;
    return (
      (right.tokens ?? 0) - (left.tokens ?? 0) ||
      left.name.localeCompare(right.name)
    );
  });
}

function cost(value: unknown): CostEstimate {
  if (
    !record(value) ||
    !["known", "partial", "unknown"].includes(String(value.state))
  )
    return unknownCost;
  const basis = value.basis;
  return {
    known_usd: decimal(value.known_usd),
    state: value.state as CostEstimate["state"],
    priced_tokens: optionalCount(value.priced_tokens),
    total_tokens: optionalCount(value.total_tokens),
    basis:
      basis === "snapshot" ||
      basis === "legacy_current_catalog" ||
      basis === "unavailable"
        ? basis
        : "unavailable",
    source: text(value.source, 256),
    as_of: text(value.as_of, 64),
  };
}

function cacheCost(value: unknown): CostEstimate {
  const parsed = cost(value);
  return record(value)
    ? { ...parsed, known_usd: signedDecimal(value.known_usd) }
    : parsed;
}

function coverageState(
  value: unknown,
): ProjectMetricCoverage & { valid: boolean } {
  if (!record(value))
    return { priced: 0, total: 0, percent: null, valid: true };
  const priced = optionalCount(value.known);
  const total = optionalCount(value.total);
  if (priced === null || total === null || priced > total)
    return { priced: 0, total: 0, percent: null, valid: false };
  return {
    priced,
    total,
    percent: total === 0 ? null : (priced / total) * 100,
    valid: true,
  };
}

function coverage(value: unknown): ProjectMetricCoverage {
  const result = coverageState(value);
  return {
    priced: result.priced,
    total: result.total,
    percent: result.percent,
  };
}

function decimalCost(value: unknown, covered?: unknown): CostEstimate {
  if (record(value) && "state" in value) return cost(value);
  const known = record(value) ? decimal(value.known_usd) : decimal(value);
  const rateCoverage = coverageState(record(value) ? value.coverage : covered);
  const state =
    known === null || !rateCoverage.valid
      ? "unknown"
      : rateCoverage.total > rateCoverage.priced
        ? "partial"
        : "known";
  return { ...unknownCost, known_usd: known, state };
}

export function asProjectMetrics(
  body: Record<string, unknown>,
): ProjectMetrics | string {
  const raw = body.project_metrics;
  if (!record(raw) || !record(raw.summary))
    return "no `project_metrics` (update the devteam CLI)";
  if (
    (Array.isArray(raw.status_costs) && raw.status_costs.length > MAX_ROWS) ||
    (Array.isArray(raw.top_completed) && raw.top_completed.length > 5) ||
    (Array.isArray(raw.trend) && raw.trend.length > MAX_TREND_ROWS) ||
    [raw.providers, raw.models, raw.agents, raw.devteam_agents].some(
      (value) => Array.isArray(value) && value.length > MAX_DISTRIBUTION_ROWS,
    )
  )
    return "project_metrics contains more rows than this app version can safely display";
  const summary = raw.summary;
  const averageTokens = record(summary.average_completed_tokens)
    ? summary.average_completed_tokens
    : {};
  const average = record(summary.average_completed_cost)
    ? summary.average_completed_cost
    : {};
  const activityRows = (value: unknown): ProjectMetricCostRow[] =>
    !Array.isArray(value)
      ? []
      : value.flatMap((entry, index) => {
          if (!record(entry)) return [];
          const activity = record(entry.activity) ? entry.activity : entry;
          const id =
            [
              text(activity.project_id, 128),
              text(activity.session_id, 128),
              text(activity.span_id, 128),
            ]
              .filter(Boolean)
              .join(":") || String(index);
          const agent =
            text(activity.agent, 128) ?? text(entry.label, 128) ?? "Activity";
          return [
            {
              id,
              label: agent,
              status:
                text(activity.status, 32) ??
                text(entry.status, 32) ??
                "unknown",
              tokens: optionalCount(entry.tokens),
              agent,
              ...cost(entry.estimated_cost),
            },
          ];
        });
  const distributions = (value: unknown): ProjectMetricDistribution[] =>
    !Array.isArray(value)
      ? []
      : value.flatMap((entry) => {
          if (!record(entry)) return [];
          const name = text(entry.id, 128) ?? text(entry.agent, 128);
          if (name === null) return [];
          const rowCoverage = record(entry.coverage) ? entry.coverage : {};
          return [
            {
              name,
              activities: count(entry.invocations ?? entry.activities),
              sessions: count(entry.sessions),
              tokens: optionalCount(entry.tokens),
              average_tokens_completed: averageNumber(
                entry.average_completed_tokens,
              ),
              average_cost_completed: decimalCost(
                entry.average_completed_cost_usd,
              ),
              pricing_coverage: coverage(rowCoverage.pricing),
              ...cost(entry.estimated_cost),
            },
          ];
        });
  const allCoverage = record(raw.coverage) ? raw.coverage : {};
  const percentiles = record(raw.percentiles) ? raw.percentiles : {};
  const percentileTokens = record(percentiles.tokens) ? percentiles.tokens : {};
  const percentileCost = record(percentiles.estimated_cost)
    ? percentiles.estimated_cost
    : {};
  const excluded = record(raw.top_completed_excluded)
    ? raw.top_completed_excluded
    : {};
  const cached = cacheCost(raw.cache_savings);
  const pricing = record(raw.pricing) ? raw.pricing : {};
  const traceCoverage = record(raw.trace_coverage) ? raw.trace_coverage : {};
  const excludedTraces = record(body.excluded_traces)
    ? body.excluded_traces
    : {};
  const excludedTraceCount = count(excludedTraces.total);
  const timestamp = isoTimestamp(raw.as_of);
  return {
    as_of: timestamp,
    history_started_at: isoTimestamp(raw.history_started_at),
    summary: {
      average_tokens_completed: averageNumber(averageTokens.value),
      average_cost_completed: decimalCost(average),
      average_cost_denominator: count(average.denominator),
      average_token_denominator:
        count(averageTokens.denominator) ||
        coverage(averageTokens.coverage).priced,
      total_tokens: optionalCount(summary.tokens),
      total_cost: cost(summary.estimated_cost),
      completed_activities: count(summary.completed_activities),
      all_activities: count(summary.activities),
    },
    coverage: {
      usage: coverage(allCoverage.token_activities),
      pricing: coverage(allCoverage.fully_priced_activities),
    },
    trend: Array.isArray(raw.trend)
      ? raw.trend.flatMap((item) =>
          record(item)
            ? [
                {
                  label: text(item.label, 64) ?? "Unknown period",
                  activities: count(item.activities),
                  tokens: optionalCount(item.tokens),
                  ...cost(item.estimated_cost),
                },
              ]
            : [],
        )
      : [],
    trend_period: trendPeriod(raw.trend_period),
    status_costs: activityRows(raw.status_costs),
    providers: tokenOrder(distributions(raw.providers)),
    models: tokenOrder(distributions(raw.models)),
    top_completed: activityRows(raw.top_completed),
    top_completed_excluded: count(excluded.partial) + count(excluded.unknown),
    agents: distributions(raw.agents),
    devteam_agents: Array.isArray(raw.devteam_agents)
      ? tokenOrder(distributions(raw.devteam_agents)).slice(0, 10)
      : null,
    percentiles: {
      p50_tokens: optionalCount(percentileTokens.p50),
      p90_tokens: optionalCount(percentileTokens.p90),
      p50_cost: decimalCost(percentileCost.p50),
      p90_cost: decimalCost(percentileCost.p90),
      denominator: count(percentileTokens.denominator),
    },
    cache_savings: {
      ...cached,
      saved_usd: cached.known_usd,
      cached_tokens: record(raw.cache_savings)
        ? optionalCount(raw.cache_savings.cached_tokens)
        : 0,
    },
    pricing: {
      source: text(pricing.source, 256),
      as_of: text(pricing.as_of, 64),
      basis: text(pricing.basis, 64),
    },
    trace_coverage: {
      included: count(traceCoverage.included),
      excluded: excludedTraceCount,
      size_limit: count(excludedTraces.size_limit),
    },
  };
}
