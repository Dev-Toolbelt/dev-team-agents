// @vitest-environment jsdom
import "./setup.js";
import "@testing-library/jest-dom/vitest";

import { readFileSync } from "node:fs";

import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { asProjectMetrics } from "../../src/shared/projectMetrics.js";
import {
  currentMonthRange,
  elapsedHistory,
  ProjectMetrics,
  validRange,
} from "../../src/renderer/screens/ProjectMetrics.js";
import type { ProjectMetrics as ProjectMetricsView } from "../../src/shared/api.js";
import { fakeBridge, installBridge, ok } from "./support.js";

const fixture = JSON.parse(
  readFileSync("../tests/fixtures/project-cost-metrics.json", "utf8"),
) as Record<string, unknown>;
const parsedFixtureMetrics = asProjectMetrics(fixture);
if (typeof parsedFixtureMetrics === "string")
  throw new Error(parsedFixtureMetrics);
const metrics: ProjectMetricsView = parsedFixtureMetrics;

function metricsForRange(range: {
  readonly from: string;
  readonly to: string;
}): ProjectMetricsView {
  const backend = metrics.agents[0];
  const frontend = metrics.agents[1];
  if (backend === undefined || frontend === undefined)
    throw new Error("fixture needs two agents");
  return {
    ...metrics,
    history_started_at: "2026-01-01T00:00:00.000Z",
    trend_period: {
      ...range,
      granularity: "day" as const,
      timezone: "UTC" as const,
    },
    devteam_agents: [
      { ...backend, name: "backend-developer", tokens: 500 },
      { ...frontend, name: "frontend-developer", tokens: 200 },
    ],
  };
}

afterEach(cleanup);

describe("ProjectMetrics", () => {
  it("calculates calendar history across short months, leap anniversaries and invalid records", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-03-01T12:00:00.000Z"));
    expect(elapsedHistory("2026-01-31T00:00:00.000Z")).toEqual({
      calendar: "1m 1d",
      days: 29,
    });
    vi.setSystemTime(new Date("2025-02-28T12:00:00.000Z"));
    expect(elapsedHistory("2024-02-29T00:00:00.000Z")).toEqual({
      calendar: "1y 0d",
      days: 365,
    });
    expect(elapsedHistory(null)).toBeNull();
    expect(elapsedHistory("2026-03-01T00:00:00.000Z")).toBeNull();
    expect(validRange({ from: "2026-02-30", to: "2026-03-01" })).toBe(false);
    expect(currentMonthRange(new Date("2026-03-01T00:00:00.000Z"))).toEqual({
      from: "2026-03-01",
      to: "2026-03-01",
    });
    vi.useRealTimers();
  });

  it("[spec:project-cost-metrics#S5] displays fractional means and unknown totals distinctly from zero", async () => {
    installBridge(
      fakeBridge({
        projectMetrics: () =>
          Promise.resolve(
            ok({
              ...metrics,
              summary: {
                ...metrics.summary,
                average_tokens_completed: 1.5,
                total_tokens: null,
              },
            }),
          ),
      }),
    );
    render(<ProjectMetrics projectId="project-1" active />);
    expect(await screen.findByText("1.5")).toBeInTheDocument();
    expect(screen.getByText("Total tokens").parentElement).toHaveTextContent(
      "n/a",
    );
  });
  it("renders partial totals, coverage, denominators and excluded completed work from the real CLI fixture", async () => {
    installBridge(
      fakeBridge({ projectMetrics: () => Promise.resolve(ok(metrics)) }),
    );
    render(<ProjectMetrics projectId="project-1" active />);

    await screen.findAllByText("$6.09 (partial)");
    expect(
      screen.getByRole("heading", { level: 2, name: "Metrics" }),
    ).toBeInTheDocument();
    expect(screen.getAllByText("$6.09 (partial)")).not.toHaveLength(0);
    expect(screen.getByText("Completed samples")).toBeInTheDocument();
    expect(screen.getByText(/tokens 4 · cost 3/)).toBeInTheDocument();
    expect(
      screen.getByText(/1 completed activities excluded/),
    ).toBeInTheDocument();
    expect(screen.getByText("Cache savings")).toBeInTheDocument();
  });

  it("warns when report-size exclusions leave traces out of the totals", async () => {
    installBridge(
      fakeBridge({
        projectMetrics: () =>
          Promise.resolve(
            ok({
              ...metrics,
              trace_coverage: {
                included: 8,
                excluded: 2,
                size_limit: 4_194_304,
              },
            }),
          ),
      }),
    );
    render(<ProjectMetrics projectId="project-1" active />);

    expect(
      await screen.findByText("Some traces were excluded"),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/2 traces exceeded the report size or activity limit/),
    ).toBeInTheDocument();
  });

  it("uses selected UTC dates only for the full-width chart", async () => {
    const projectMetrics = vi.fn(
      (
        _projectId: string,
        range?: { readonly from: string; readonly to: string },
      ) => Promise.resolve(ok(metricsForRange(range!))),
    );
    installBridge(fakeBridge({ projectMetrics }));
    const user = userEvent.setup();
    render(<ProjectMetrics projectId="project-1" active />);

    expect(await screen.findByText("Records since")).toBeInTheDocument();
    expect(screen.getByLabelText("Usage trend chart")).toHaveClass("h-60");
    expect(screen.getAllByText("backend-developer")).not.toHaveLength(0);
    expect(screen.queryByText(/toolu_/)).not.toBeInTheDocument();

    await user.clear(screen.getByLabelText("From (UTC)"));
    await user.type(screen.getByLabelText("From (UTC)"), "2026-11-01");
    await user.clear(screen.getByLabelText("To (UTC)"));
    await user.type(screen.getByLabelText("To (UTC)"), "2026-11-30");
    await user.click(screen.getByRole("button", { name: "Apply" }));

    await waitFor(() =>
      expect(projectMetrics).toHaveBeenLastCalledWith("project-1", {
        from: "2026-11-01",
        to: "2026-11-30",
      }),
    );
    expect(
      screen.getByText("Coverage and completed population"),
    ).toBeInTheDocument();
  });

  it("hides an older chart while a selected range is loading", async () => {
    let resolveSecond: ((value: ReturnType<typeof ok>) => void) | undefined;
    const projectMetrics = vi
      .fn()
      .mockImplementationOnce(
        (
          _projectId: string,
          range: { readonly from: string; readonly to: string },
        ) => Promise.resolve(ok(metricsForRange(range))),
      )
      .mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            resolveSecond = resolve;
          }),
      );
    installBridge(fakeBridge({ projectMetrics }));
    const user = userEvent.setup();
    render(<ProjectMetrics projectId="project-1" active />);
    await screen.findByLabelText("Usage trend chart");

    await user.clear(screen.getByLabelText("From (UTC)"));
    await user.type(screen.getByLabelText("From (UTC)"), "2026-10-01");
    await user.clear(screen.getByLabelText("To (UTC)"));
    await user.type(screen.getByLabelText("To (UTC)"), "2026-10-31");
    await user.click(screen.getByRole("button", { name: "Apply" }));

    expect(
      await screen.findByText("Updating the selected period…"),
    ).toBeInTheDocument();
    resolveSecond?.(
      ok(metricsForRange({ from: "2026-10-01", to: "2026-10-31" })),
    );
    await screen.findByLabelText("Usage trend chart");
  });

  it("keeps legacy CLI metrics visible when date-range flags are unavailable", async () => {
    const projectMetrics = vi
      .fn()
      .mockResolvedValueOnce({
        ok: false,
        kind: "usage",
        message: "unknown option",
        exitCode: 2,
        command: "devteam insights report",
        durationMs: 1,
      })
      .mockResolvedValueOnce(ok(metrics));
    installBridge(fakeBridge({ projectMetrics }));
    render(<ProjectMetrics projectId="project-1" active />);

    expect(
      await screen.findByText("Update the CLI to filter this chart by date."),
    ).toBeInTheDocument();
    expect(screen.getByText("Total estimated cost")).toBeInTheDocument();
    expect(projectMetrics).toHaveBeenCalledTimes(2);
  });

  it("explains a zero-only selected period instead of drawing a consumption bar", async () => {
    const projectMetrics = vi.fn(
      (
        _projectId: string,
        range?: { readonly from: string; readonly to: string },
      ) =>
        Promise.resolve(
          ok({
            ...metricsForRange(range!),
            trend: metrics.trend.map((item) => ({
              ...item,
              tokens: 0,
              activities: 0,
            })),
          }),
        ),
    );
    installBridge(fakeBridge({ projectMetrics }));
    render(<ProjectMetrics projectId="project-1" active />);
    expect(
      await screen.findByText("No activities in selected period."),
    ).toBeInTheDocument();
    expect(
      screen.queryByLabelText("Usage trend chart"),
    ).not.toBeInTheDocument();
  });

  it("keeps zero-token activity periods visible in the chart", async () => {
    const projectMetrics = vi.fn(
      (
        _projectId: string,
        range?: { readonly from: string; readonly to: string },
      ) =>
        Promise.resolve(
          ok({
            ...metricsForRange(range!),
            trend: metrics.trend.map((item) => ({ ...item, tokens: 0 })),
          }),
        ),
    );
    installBridge(fakeBridge({ projectMetrics }));
    render(<ProjectMetrics projectId="project-1" active />);

    expect(
      await screen.findByLabelText("Usage trend chart"),
    ).toBeInTheDocument();
    expect(screen.queryByText("No activities in selected period.")).toBeNull();
  });

  it("labels unavailable coverage instead of presenting it as zero percent", async () => {
    installBridge(
      fakeBridge({
        projectMetrics: () =>
          Promise.resolve(
            ok({
              ...metrics,
              coverage: {
                ...metrics.coverage,
                usage: { priced: 0, total: 0, percent: null },
              },
            }),
          ),
      }),
    );
    render(<ProjectMetrics projectId="project-1" active />);

    expect(
      await screen.findByRole("status", {
        name: "Token records: unavailable",
      }),
    ).toHaveTextContent("n/a");
    expect(
      screen.queryByRole("progressbar", { name: "Token records" }),
    ).toBeNull();
  });

  it("shows a retryable unavailable problem when the initial bridge call rejects", async () => {
    const projectMetrics = vi
      .fn()
      .mockRejectedValueOnce(new Error("IPC disconnected"))
      .mockResolvedValueOnce(ok(metrics));
    installBridge(fakeBridge({ projectMetrics }));
    const user = userEvent.setup();
    render(<ProjectMetrics projectId="project-1" active />);

    expect(
      await screen.findByText(/the app could not reach its own main process/),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Refresh" }));
    expect(await screen.findByText("Total estimated cost")).toBeInTheDocument();
  });

  it("replaces a failed selected range with an unavailable problem", async () => {
    const projectMetrics = vi
      .fn()
      .mockImplementationOnce(
        (
          _projectId: string,
          range: { readonly from: string; readonly to: string },
        ) => Promise.resolve(ok(metricsForRange(range))),
      )
      .mockRejectedValueOnce(new Error("IPC disconnected"));
    installBridge(fakeBridge({ projectMetrics }));
    const user = userEvent.setup();
    render(<ProjectMetrics projectId="project-1" active />);
    await screen.findByLabelText("Usage trend chart");

    await user.clear(screen.getByLabelText("From (UTC)"));
    await user.type(screen.getByLabelText("From (UTC)"), "2026-11-01");
    await user.clear(screen.getByLabelText("To (UTC)"));
    await user.type(screen.getByLabelText("To (UTC)"), "2026-11-30");
    await user.click(screen.getByRole("button", { name: "Apply" }));

    expect(
      await screen.findByText(/the app could not reach its own main process/),
    ).toBeInTheDocument();
  });

  it("[spec:project-cost-metrics#S11] keeps an unavailable metrics read contained and lets the user refresh it", async () => {
    const projectMetrics = vi
      .fn()
      .mockResolvedValueOnce({
        ok: false,
        kind: "environment",
        message: "Update the CLI",
        exitCode: 1,
        command: "devteam test",
        durationMs: 1,
      })
      .mockResolvedValueOnce(ok(metrics));
    installBridge(fakeBridge({ projectMetrics }));
    const user = userEvent.setup();
    render(<ProjectMetrics projectId="project-1" active />);

    expect(await screen.findByText("Update the CLI")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Refresh" }));
    expect(await screen.findByText("Total estimated cost")).toBeInTheDocument();
    expect(projectMetrics).toHaveBeenCalledTimes(2);
  });
});
