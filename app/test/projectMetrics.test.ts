import { readFileSync } from "node:fs";

import { describe, expect, it } from "vitest";

import { asProjectMetrics } from "../src/shared/projectMetrics.js";

const fixture = JSON.parse(
  readFileSync(
    new URL("../../tests/fixtures/project-cost-metrics.json", import.meta.url),
    "utf8",
  ),
) as Record<string, unknown>;

describe("project cost metrics adapter", () => {
  it("[spec:project-cost-metrics#S5] retains fractional means and unavailable aggregate counts", () => {
    const raw = fixture.project_metrics as Record<string, unknown>;
    const metrics = asProjectMetrics({
      project_metrics: {
        ...raw,
        summary: {
          ...(raw.summary as Record<string, unknown>),
          tokens: null,
          average_completed_tokens: {
            value: 1.5,
            coverage: { known: 2, total: 2 },
          },
        },
      },
    });
    if (typeof metrics === "string") throw new Error(metrics);
    expect(metrics.summary.average_tokens_completed).toBe(1.5);
    expect(metrics.summary.total_tokens).toBeNull();
  });
  it("[spec:project-cost-metrics#S5] [spec:project-cost-metrics#S6] [spec:project-cost-metrics#S7] [spec:project-cost-metrics#S8] adapts the real CLI project projection without flattening cost state", () => {
    const metrics = asProjectMetrics(fixture);
    if (typeof metrics === "string") throw new Error(metrics);

    expect(metrics.summary.total_cost.state).toBe("partial");
    expect(metrics.summary.total_cost.known_usd).toBe("6.09");
    expect(metrics.summary.average_cost_denominator).toBe(3);
    expect(metrics.summary.average_token_denominator).toBe(4);
    expect(metrics.top_completed_excluded).toBe(1);
    expect(metrics.agents[0]).toMatchObject({ sessions: 3, activities: 3 });
    expect(metrics.trend.some((bucket) => bucket.state === "unknown")).toBe(
      true,
    );
  });

  it("adapts the additive UTC period, history and canonical-agent fields", () => {
    const raw = fixture.project_metrics as Record<string, unknown>;
    const metrics = asProjectMetrics({
      project_metrics: {
        ...raw,
        history_started_at: 1_796_258_093,
        trend_period: {
          from: "2026-12-01",
          to: "2026-12-03",
          granularity: "day",
          timezone: "UTC",
        },
        devteam_agents: [
          {
            id: "frontend-developer",
            activities: 1,
            tokens: 4,
            estimated_cost: {
              state: "known",
              known_usd: "1",
              priced_tokens: 4,
              total_tokens: 4,
              basis: "snapshot",
            },
          },
          {
            id: "backend-developer",
            activities: 1,
            tokens: 12,
            estimated_cost: {
              state: "known",
              known_usd: "1",
              priced_tokens: 12,
              total_tokens: 12,
              basis: "snapshot",
            },
          },
        ],
      },
    });
    if (typeof metrics === "string") throw new Error(metrics);
    expect(metrics.history_started_at).toBe("2026-12-03T00:34:53.000Z");
    expect(metrics.trend_period).toEqual({
      from: "2026-12-01",
      to: "2026-12-03",
      granularity: "day",
      timezone: "UTC",
    });
    expect(metrics.devteam_agents?.map((row) => row.name)).toEqual([
      "backend-developer",
      "frontend-developer",
    ]);
  });

  it("does not accept malformed range metadata as a selected chart period", () => {
    const metrics = asProjectMetrics({
      project_metrics: {
        ...(fixture.project_metrics as Record<string, unknown>),
        trend_period: {
          from: "2026-02-30",
          to: "2026-01-01",
          granularity: "minute",
          timezone: "America/Fortaleza",
        },
      },
    });
    if (typeof metrics === "string") throw new Error(metrics);
    expect(metrics.trend_period).toBeNull();
  });

  it("sorts canonical agents by token use, caps them at ten and keeps unavailable values last", () => {
    const agents = Array.from({ length: 12 }, (_, index) => ({
      id: `agent-${index}`,
      activities: 1,
      tokens: index === 11 ? null : index,
      estimated_cost: {
        state: "unknown",
        known_usd: null,
        priced_tokens: 0,
        total_tokens: 0,
        basis: "unavailable",
      },
    }));
    const metrics = asProjectMetrics({
      project_metrics: {
        ...(fixture.project_metrics as Record<string, unknown>),
        devteam_agents: agents,
      },
    });
    if (typeof metrics === "string") throw new Error(metrics);
    expect(metrics.devteam_agents).toHaveLength(10);
    expect(metrics.devteam_agents?.[0]?.name).toBe("agent-10");
    expect(metrics.devteam_agents?.at(-1)?.name).toBe("agent-1");
  });

  it("[spec:project-cost-metrics#S9] does not turn malformed or missing cost into a zero-dollar estimate", () => {
    const metrics = asProjectMetrics({
      project_metrics: {
        summary: { activities: 1, tokens: 2, estimated_cost: {} },
      },
    });
    if (typeof metrics === "string") throw new Error(metrics);
    expect(metrics.summary.total_cost).toMatchObject({
      state: "unknown",
      known_usd: null,
    });
  });

  it("treats an out-of-range report timestamp as unavailable", () => {
    const metrics = asProjectMetrics({
      project_metrics: {
        ...(fixture.project_metrics as Record<string, unknown>),
        as_of: Number.MAX_SAFE_INTEGER,
      },
    });
    if (typeof metrics === "string") throw new Error(metrics);
    expect(metrics.as_of).toBeNull();
  });

  it("keeps malformed coverage and non-finite token values unavailable", () => {
    const metrics = asProjectMetrics({
      project_metrics: {
        ...(fixture.project_metrics as Record<string, unknown>),
        summary: {
          ...((fixture.project_metrics as Record<string, unknown>)
            .summary as Record<string, unknown>),
          average_completed_tokens: {
            value: Number.POSITIVE_INFINITY,
            denominator: -1,
            coverage: { known: 3, total: 2 },
          },
        },
        coverage: {
          token_activities: { known: 3, total: 2 },
          fully_priced_activities: { known: Number.NaN, total: 1 },
        },
        percentiles: {
          tokens: { p50: -1, p90: Number.NaN, denominator: 2 },
          estimated_cost: {},
        },
      },
    });
    if (typeof metrics === "string") throw new Error(metrics);
    expect(metrics.summary.average_tokens_completed).toBeNull();
    expect(metrics.coverage.usage).toEqual({
      priced: 0,
      total: 0,
      percent: null,
    });
    expect(metrics.percentiles.p50_tokens).toBeNull();
    expect(metrics.percentiles.p90_tokens).toBeNull();
  });

  it("rejects an over-limit optional array instead of silently truncating it", () => {
    const metrics = asProjectMetrics({
      project_metrics: {
        ...(fixture.project_metrics as Record<string, unknown>),
        top_completed: Array.from({ length: 6 }, () => ({})),
      },
    });
    expect(metrics).toMatch(/more rows/);
  });

  it("preserves a negative cache saving without allowing negative ordinary costs", () => {
    const metrics = asProjectMetrics({
      project_metrics: {
        ...(fixture.project_metrics as Record<string, unknown>),
        cache_savings: {
          state: "known",
          known_usd: "-0.12",
          priced_tokens: 2,
          total_tokens: 2,
          basis: "snapshot",
        },
      },
    });
    if (typeof metrics === "string") throw new Error(metrics);
    expect(metrics.cache_savings.known_usd).toBe("-0.12");
  });

  it("surfaces size-limit trace exclusions from the report envelope", () => {
    const metrics = asProjectMetrics({
      ...fixture,
      excluded_traces: { total: 2, size_limit: 4_194_304 },
      project_metrics: {
        ...(fixture.project_metrics as Record<string, unknown>),
        trace_coverage: { included: 8, excluded: 2 },
      },
    });
    if (typeof metrics === "string") throw new Error(metrics);
    expect(metrics.trace_coverage).toEqual({
      included: 8,
      excluded: 2,
      size_limit: 4_194_304,
    });
  });
});
