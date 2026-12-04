import { useEffect, useRef, useState } from "react";
import { BarChart3, RefreshCw } from "lucide-react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { formatTokens } from "../canvasModel.js";
import { formatMoment, formatNumber, formatUsd, regionalLocale } from "../i18n/format.js";
import { useT } from "../i18n/LanguageProvider.js";
import { Loading, Problem } from "../Problem.js";
import { unreachable } from "../useOperation.js";
import { createTranslator, type Translate } from "../../shared/i18n/index.js";
import type {
  CostEstimate,
  OperationResult,
  ProjectMetricCoverage,
  ProjectMetricCostRow,
  ProjectMetricDistribution,
  ProjectMetricRange,
  ProjectMetrics,
} from "../../shared/api.js";

type DateRange = ProjectMetricRange;
type LoadedMetrics = {
  readonly projectId: string;
  readonly range: DateRange;
  readonly result: OperationResult<ProjectMetrics>;
};

function money(t: Translate, value: string | null): string {
  if (value === null) return t("projects.metrics.na");
  const amount = Number(value);
  return Number.isFinite(amount)
    ? formatUsd(amount, regionalLocale(), { maximumFractionDigits: 4 })
    : t("projects.metrics.na");
}
function averageTokens(value: number | null): string {
  return value !== null && value < 1000
    ? formatNumber(value, regionalLocale(), { maximumFractionDigits: 2 })
    : formatTokens(value);
}
function cost(t: Translate, value: CostEstimate): string {
  if (value.state === "unknown" || value.known_usd === null) return t("projects.metrics.na");
  return value.state === "partial"
    ? t("projects.metrics.partial", { value: money(t, value.known_usd) })
    : money(t, value.known_usd);
}
function utcDate(value: Date): string {
  return value.toISOString().slice(0, 10);
}
export function currentMonthRange(now = new Date()): DateRange {
  return { from: `${utcDate(now).slice(0, 7)}-01`, to: utcDate(now) };
}
function validDate(value: string): boolean {
  const date = new Date(`${value}T00:00:00.000Z`);
  return (
    /^\d{4}-\d{2}-\d{2}$/.test(value) &&
    !Number.isNaN(date.getTime()) &&
    date.toISOString().slice(0, 10) === value
  );
}
export function validRange(value: DateRange): boolean {
  return validDate(value.from) && validDate(value.to) && value.from <= value.to;
}
function sameRange(left: DateRange, right: DateRange): boolean {
  return left.from === right.from && left.to === right.to;
}
function sortByTokens(
  rows: readonly ProjectMetricDistribution[],
): readonly ProjectMetricDistribution[] {
  return [...rows].sort((left, right) => {
    if (left.tokens === null && right.tokens !== null) return 1;
    if (left.tokens !== null && right.tokens === null) return -1;
    return (
      (right.tokens ?? 0) - (left.tokens ?? 0) ||
      left.name.localeCompare(right.name)
    );
  });
}
function coverageProgress(value: ProjectMetricCoverage): number {
  return value.percent === null ? 0 : Math.max(0, Math.min(100, value.percent));
}
function formatDate(t: Translate, value: string | null): string {
  if (value === null) return t("projects.metrics.na");
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime())
    ? t("projects.metrics.na")
    : formatMoment(parsed, regionalLocale(), {
        year: "numeric",
        month: "short",
        day: "numeric",
        timeZone: "UTC",
      });
}
function calendarDate(year: number, month: number, day: number): Date {
  const lastDay = new Date(Date.UTC(year, month + 1, 0)).getUTCDate();
  return new Date(Date.UTC(year, month, Math.min(day, lastDay)));
}

export function elapsedHistory(
  value: string | null,
  t: Translate = createTranslator("en"),
): { readonly calendar: string; readonly days: number } | null {
  if (value === null) return null;
  const recorded = new Date(value);
  const now = new Date();
  if (Number.isNaN(recorded.getTime())) return null;
  const start = calendarDate(
    recorded.getUTCFullYear(),
    recorded.getUTCMonth(),
    recorded.getUTCDate(),
  );
  const end = calendarDate(
    now.getUTCFullYear(),
    now.getUTCMonth(),
    now.getUTCDate(),
  );
  if (end < start) return null;
  let years = end.getUTCFullYear() - start.getUTCFullYear();
  let cursor = calendarDate(
    start.getUTCFullYear() + years,
    start.getUTCMonth(),
    start.getUTCDate(),
  );
  if (cursor > end) {
    years -= 1;
    cursor = calendarDate(
      start.getUTCFullYear() + years,
      start.getUTCMonth(),
      start.getUTCDate(),
    );
  }
  let months =
    (end.getUTCFullYear() - cursor.getUTCFullYear()) * 12 +
    end.getUTCMonth() -
    cursor.getUTCMonth();
  let monthCursor = calendarDate(
    cursor.getUTCFullYear(),
    cursor.getUTCMonth() + months,
    cursor.getUTCDate(),
  );
  if (monthCursor > end) {
    months -= 1;
    monthCursor = calendarDate(
      cursor.getUTCFullYear(),
      cursor.getUTCMonth() + months,
      cursor.getUTCDate(),
    );
  }
  const days = Math.floor((end.getTime() - monthCursor.getTime()) / 86_400_000);
  return {
    calendar: [
      years ? t("projects.metrics.unitYear", { count: years }) : "",
      months ? t("projects.metrics.unitMonth", { count: months }) : "",
      t("projects.metrics.unitDay", { count: days }),
    ]
      .filter(Boolean)
      .join(" "),
    days: Math.floor((end.getTime() - start.getTime()) / 86_400_000),
  };
}

async function loadProjectMetrics(
  projectId: string,
  range: DateRange,
): Promise<OperationResult<ProjectMetrics>> {
  const ranged = await window.devteam.projectMetrics(projectId, range);
  // A pre-range CLI reports unknown flags as usage. Keep the rest of Metrics useful and
  // make the unavailable date filtering explicit in the chart instead of blanking the page.
  return !ranged.ok && ranged.kind === "usage"
    ? window.devteam.projectMetrics(projectId)
    : ranged;
}

function useProjectMetrics(projectId: string) {
  const [range, setRange] = useState<DateRange>(() => currentMonthRange());
  const [loaded, setLoaded] = useState<LoadedMetrics | null>(null);
  const [refreshNonce, setRefreshNonce] = useState(0);
  const [refreshing, setRefreshing] = useState(true);
  const request = useRef(0);
  useEffect(() => {
    const requestId = request.current + 1;
    request.current = requestId;
    setRefreshing(true);
    void loadProjectMetrics(projectId, range).then(
      (result) => {
        if (request.current !== requestId) return;
        setLoaded({ projectId, range, result });
        setRefreshing(false);
      },
      (error: unknown) => {
        if (request.current !== requestId) return;
        setLoaded({ projectId, range, result: unreachable(error) });
        setRefreshing(false);
      },
    );
  }, [projectId, range.from, range.to, refreshNonce]);
  return {
    range,
    setRange,
    visible: loaded?.projectId === projectId ? loaded : null,
    refreshing,
    reload: () => setRefreshNonce((value) => value + 1),
  };
}

function MetricCard({
  label,
  value,
  detail,
}: {
  label: string;
  value: string;
  detail?: string | undefined;
}) {
  return (
    <section className="rounded-xl border bg-card p-4 shadow-sm">
      <p className="text-xs font-medium text-muted-foreground">{label}</p>
      <p className="mt-1 text-2xl font-semibold tabular-nums">{value}</p>
      {detail ? (
        <p className="mt-1 text-xs text-muted-foreground">{detail}</p>
      ) : null}
    </section>
  );
}

function CostTable({
  title,
  rows,
  compact = false,
}: {
  title: string;
  rows: readonly ProjectMetricCostRow[];
  compact?: boolean;
}) {
  const t = useT();
  return (
    <section className="rounded-xl border bg-card p-4 shadow-sm">
      <h3 className="mb-3 font-semibold">{title}</h3>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="border-b text-left text-muted-foreground">
            <tr>
              <th className="pb-2 font-medium">{t("projects.metrics.colActivity")}</th>
              <th className="pb-2 font-medium">{t("projects.metrics.colTokens")}</th>
              <th className="pb-2 text-right font-medium">
                {t("projects.metrics.colListRate")}
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 ? (
              <tr>
                <td colSpan={3} className="py-4 text-muted-foreground">
                  {t("projects.metrics.noActivities")}
                </td>
              </tr>
            ) : null}
            {rows.map((row) => (
              <tr key={row.id} className="border-b last:border-0">
                <td className="py-2 font-medium">
                  {row.label}
                  {compact ? null : (
                    <span className="ml-2 text-xs font-normal text-muted-foreground">
                      {row.status}
                    </span>
                  )}
                </td>
                <td className="py-2">{formatTokens(row.tokens, t)}</td>
                <td className="py-2 text-right tabular-nums">{cost(t, row)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function DistributionTable({
  title,
  rows,
  agents = false,
}: {
  title: string;
  rows: readonly ProjectMetricDistribution[];
  agents?: boolean;
}) {
  const t = useT();
  return (
    <section className="rounded-xl border bg-card p-4 shadow-sm">
      <h3 className="mb-3 font-semibold">{title}</h3>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="border-b text-left text-muted-foreground">
            <tr>
              <th className="pb-2 font-medium">{t("projects.metrics.colName")}</th>
              <th className="pb-2 font-medium">{t("projects.metrics.colActivities")}</th>
              {agents ? <th className="pb-2 font-medium">{t("projects.metrics.colSessions")}</th> : null}
              <th className="pb-2 font-medium">{t("projects.metrics.colTokens")}</th>
              <th className="pb-2 text-right font-medium">{t("projects.metrics.colEstimate")}</th>
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 ? (
              <tr>
                <td
                  colSpan={agents ? 5 : 4}
                  className="py-4 text-muted-foreground"
                >
                  {t("projects.metrics.noData")}
                </td>
              </tr>
            ) : null}
            {rows.map((row) => (
              <tr key={row.name} className="border-b last:border-0">
                <td className="py-2 font-medium">
                  {row.name}
                  {agents ? (
                    <span className="block text-xs font-normal text-muted-foreground">
                      {t("projects.metrics.completedAverage")}{" "}
                      {row.average_tokens_completed === null
                        ? t("projects.metrics.na")
                        : averageTokens(row.average_tokens_completed)}{" "}
                      · {cost(t, row.average_cost_completed)}
                    </span>
                  ) : null}
                </td>
                <td className="py-2">{row.activities}</td>
                {agents ? <td className="py-2">{row.sessions}</td> : null}
                <td className="py-2">{formatTokens(row.tokens, t)}</td>
                <td className="py-2 text-right tabular-nums">{cost(t, row)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function CoveragePanel({ metrics }: { metrics: ProjectMetrics }) {
  const t = useT();
  const summary = metrics.summary;
  const coverageRows = [
    [t("projects.metrics.tokenRecords"), metrics.coverage.usage],
    [t("projects.metrics.pricedRecords"), metrics.coverage.pricing],
  ] as const;
  return (
    <section className="rounded-xl border bg-card p-5 shadow-sm">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h3 className="font-semibold">{t("projects.metrics.coverageTitle")}</h3>
          <p className="mt-1 text-sm text-muted-foreground">
            {t("projects.metrics.coverageBody")}
          </p>
        </div>
        <p className="text-sm text-muted-foreground">
          {t("projects.metrics.completedCount", { done: summary.completed_activities, all: summary.all_activities })}
        </p>
      </div>
      <div className="mt-5 grid gap-5 lg:grid-cols-2">
        <div className="space-y-4">
          {coverageRows.map(([label, value]) => (
            <div key={label}>
              <div className="mb-1 flex justify-between gap-3 text-sm">
                <span>{label}</span>
                <span className="tabular-nums text-muted-foreground">
                  {value.priced}/{value.total}
                  {value.percent === null
                    ? ""
                    : ` · ${Math.round(value.percent)}%`}
                </span>
              </div>
              <div
                {...(value.percent === null
                  ? { role: "status", "aria-label": t("projects.metrics.unavailable", { label }) }
                  : {
                      role: "progressbar",
                      "aria-label": label,
                      "aria-valuemin": 0,
                      "aria-valuemax": 100,
                      "aria-valuenow": Math.round(coverageProgress(value)),
                    })}
                className={`overflow-hidden rounded-full bg-muted ${value.percent === null ? "h-5" : "h-2"}`}
              >
                {value.percent === null ? (
                  <span className="block px-2 text-[10px] leading-5 text-muted-foreground">
                    {t("projects.metrics.na")}
                  </span>
                ) : (
                  <div
                    className="h-full rounded-full bg-primary transition-[width]"
                    style={{ width: `${coverageProgress(value)}%` }}
                  />
                )}
              </div>
            </div>
          ))}
        </div>
        <dl className="grid grid-cols-2 gap-x-6 gap-y-4 border-l-0 lg:border-l lg:pl-6">
          <div>
            <dt className="text-xs text-muted-foreground">{t("projects.metrics.samples")}</dt>
            <dd className="mt-1 font-medium tabular-nums">
              {t("projects.metrics.samplesValue", {
                tokens: summary.average_token_denominator,
                cost: summary.average_cost_denominator,
              })}
            </dd>
          </div>
          <div>
            <dt className="text-xs text-muted-foreground">{t("projects.metrics.percentiles")}</dt>
            <dd className="mt-1 font-medium tabular-nums">
              {t("projects.metrics.percentileLine", {
                p50:
                  metrics.percentiles.p50_tokens === null
                    ? t("projects.metrics.na")
                    : formatTokens(metrics.percentiles.p50_tokens),
                p90:
                  metrics.percentiles.p90_tokens === null
                    ? t("projects.metrics.na")
                    : formatTokens(metrics.percentiles.p90_tokens),
              })}
            </dd>
          </div>
          <div>
            <dt className="text-xs text-muted-foreground">{t("projects.metrics.costPercentiles")}</dt>
            <dd className="mt-1 font-medium tabular-nums">
              {t("projects.metrics.percentileLine", {
                p50: cost(t, metrics.percentiles.p50_cost),
                p90: cost(t, metrics.percentiles.p90_cost),
              })}
            </dd>
          </div>
          <div>
            <dt className="text-xs text-muted-foreground">{t("projects.metrics.cacheSavings")}</dt>
            <dd className="mt-1 font-medium tabular-nums">
              {metrics.cache_savings.saved_usd === null
                ? t("projects.metrics.na")
                : cost(t, metrics.cache_savings)}
              {(metrics.cache_savings.cached_tokens ?? 0) > 0
                ? ` · ${formatTokens(metrics.cache_savings.cached_tokens)}`
                : ""}
            </dd>
          </div>
        </dl>
      </div>
    </section>
  );
}

function Trend({
  metrics,
  range,
  draft,
  onDraft,
  onApply,
  onCurrentMonth,
  loading,
}: {
  metrics: ProjectMetrics;
  range: DateRange;
  draft: DateRange;
  onDraft: (value: DateRange) => void;
  onApply: () => void;
  onCurrentMonth: () => void;
  loading: boolean;
}) {
  const t = useT();
  const [detail, setDetail] = useState<ProjectMetrics["trend"][number] | null>(
    null,
  );
  const matchingPeriod =
    metrics.trend_period !== null && sameRange(metrics.trend_period, range);
  const maximum = Math.max(1, ...metrics.trend.map((item) => item.tokens ?? 0));
  const selected =
    detail ?? metrics.trend.find((item) => item.tokens !== null) ?? null;
  const invalid = !validRange(draft);
  const tickIndexes = new Set(
    Array.from({ length: 5 }, (_, index) =>
      Math.round((Math.max(metrics.trend.length - 1, 0) * index) / 4),
    ),
  );
  const tickLabels = [...tickIndexes]
    .map((index) => metrics.trend[index]?.label)
    .filter((label): label is string => label !== undefined);
  return (
    <section className="rounded-xl border bg-card p-5 shadow-sm">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h3 className="font-semibold">{t("projects.metrics.trendTitle")}</h3>
          <p className="mt-1 text-sm text-muted-foreground">
            {t("projects.metrics.trendBody")}
          </p>
        </div>
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            if (!invalid) onApply();
          }}
        >
          <div className="grid gap-1">
            <Label htmlFor="trend-from" className="text-xs">
              {t("projects.metrics.from")}
            </Label>
            <Input
              id="trend-from"
              type="date"
              value={draft.from}
              onChange={(event) =>
                onDraft({ ...draft, from: event.target.value })
              }
            />
          </div>
          <div className="grid gap-1">
            <Label htmlFor="trend-to" className="text-xs">
              {t("projects.metrics.to")}
            </Label>
            <Input
              id="trend-to"
              type="date"
              value={draft.to}
              onChange={(event) =>
                onDraft({ ...draft, to: event.target.value })
              }
            />
          </div>
          <Button type="submit" size="sm" disabled={invalid || loading}>
            {t("projects.common.apply")}
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={loading}
            onClick={onCurrentMonth}
          >
            {t("projects.metrics.currentMonth")}
          </Button>
        </form>
      </div>
      {invalid ? (
        <p role="alert" className="mt-3 text-sm text-destructive">
          {t("projects.metrics.invalidDates")}
        </p>
      ) : null}
      <div className="mt-4 rounded-lg border bg-muted/20 p-4">
        <div className="flex flex-wrap justify-between gap-2 text-sm">
          <span className="font-medium">
            {t("projects.metrics.rangeLine", { from: range.from, to: range.to })}
          </span>
          <span className="text-muted-foreground">
            {t("projects.metrics.buckets", { granularity: metrics.trend_period?.granularity ?? t("projects.metrics.adaptive") })}
          </span>
        </div>
        {loading || !matchingPeriod ? (
          <div className="flex h-60 items-center justify-center text-sm text-muted-foreground">
            {metrics.trend_period === null && !loading
              ? t("projects.metrics.updateCli")
              : t("projects.metrics.updating")}
          </div>
        ) : metrics.trend.length === 0 ||
          metrics.trend.every((item) => item.activities === 0) ? (
          <div className="flex h-60 items-center justify-center text-sm text-muted-foreground">
            {t("projects.metrics.noPeriod")}
          </div>
        ) : (
          <>
            <div
              className="relative mt-4 h-60 border-b border-border"
              aria-label={t("projects.metrics.chart")}
            >
              <span
                className="absolute -left-1 -top-5 text-[10px] text-muted-foreground"
                aria-hidden="true"
              >
                {formatTokens(maximum)}
              </span>
              {[25, 50, 75].map((percent) => (
                <span
                  key={percent}
                  aria-hidden="true"
                  className="absolute inset-x-0 border-t border-dashed border-border/70"
                  style={{ bottom: `${percent}%` }}
                />
              ))}
              <div
                className="relative grid h-full items-end gap-1"
                style={{
                  gridTemplateColumns: `repeat(${metrics.trend.length}, minmax(0, 1fr))`,
                }}
              >
                {metrics.trend.map((item) => {
                  const unknown = item.tokens === null;
                  const height = unknown
                    ? 12
                    : item.tokens === 0
                      ? 0
                      : Math.max(3, ((item.tokens ?? 0) / maximum) * 100);
                  const label = unknown
                    ? t("projects.metrics.barUnknown", { label: item.label, activities: item.activities, cost: cost(t, item) })
                    : t("projects.metrics.bar", { label: item.label, tokens: formatTokens(item.tokens), activities: item.activities, cost: cost(t, item) });
                  return (
                    <button
                      key={item.label}
                      type="button"
                      aria-label={label}
                      title={label}
                      className="group flex h-full min-w-0 items-end justify-center focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                      onFocus={() => setDetail(item)}
                      onMouseEnter={() => setDetail(item)}
                    >
                      <span
                        className={
                          unknown
                            ? "w-full max-w-12 rounded-t bg-muted-foreground/50"
                            : "w-full max-w-12 rounded-t bg-primary/85 group-hover:bg-primary"
                        }
                        style={{ height: `${height}%` }}
                      />
                    </button>
                  );
                })}
              </div>
            </div>
            <div className="mt-2 flex justify-between gap-2 text-[10px] text-muted-foreground">
              {tickLabels.map((label) => (
                <span key={label} className="min-w-0 truncate text-center">
                  {label}
                </span>
              ))}
            </div>
            <div className="mt-2 text-center text-xs text-muted-foreground">
              {selected === null
                ? t("projects.metrics.na")
                : selected.label + " · " + (selected.tokens === null ? t("projects.metrics.na") : formatTokens(selected.tokens)) + " · " + cost(t, selected)}
            </div>
          </>
        )}
      </div>
    </section>
  );
}

function Dashboard({
  metrics,
  range,
  setRange,
  refreshing,
}: {
  metrics: ProjectMetrics;
  range: DateRange;
  setRange: (value: DateRange) => void;
  refreshing: boolean;
}) {
  const t = useT();
  const [draft, setDraft] = useState(range);
  const history = elapsedHistory(metrics.history_started_at, t);
  const summary = metrics.summary;
  const kpis = [
    [
      t("projects.metrics.kpiAvgTokens"),
      summary.average_tokens_completed === null
        ? t("projects.metrics.na")
        : averageTokens(summary.average_tokens_completed),
      undefined,
    ],
    [
      t("projects.metrics.kpiAvgCost"),
      cost(t, summary.average_cost_completed),
      undefined,
    ],
    [t("projects.metrics.kpiTotalTokens"), formatTokens(summary.total_tokens, t), undefined],
    [t("projects.metrics.kpiTotalCost"), cost(t, summary.total_cost), undefined],
    [
      t("projects.metrics.kpiSince"),
      formatDate(t, metrics.history_started_at),
      history === null
        ? undefined
        : t("projects.metrics.sinceDetail", { calendar: history.calendar, days: formatNumber(history.days, regionalLocale()) }),
    ],
  ] as const;
  const failed = metrics.status_costs.filter((row) =>
    ["failed", "interrupted", "cancelled", "canceled"].includes(row.status),
  );
  const apply = () => {
    if (validRange(draft)) setRange(draft);
  };
  const currentMonth = () => {
    const next = currentMonthRange();
    setDraft(next);
    setRange(next);
  };
  return (
    <div className="space-y-5">
      <Alert>
        <BarChart3 className="size-4" />
        <AlertTitle>{t("projects.metrics.pricingTitle")}</AlertTitle>
        <AlertDescription>
          {t("projects.metrics.pricingBody")}
          {metrics.pricing.source ? t("projects.metrics.pricingSource", { source: metrics.pricing.source }) : ""}
          {metrics.pricing.as_of ? t("projects.metrics.pricingAsOf", { date: metrics.pricing.as_of }) : ""}.
          {metrics.pricing.basis === "legacy_current_catalog" ? t("projects.metrics.pricingLegacy") : ""}
        </AlertDescription>
      </Alert>
      {metrics.trace_coverage.excluded > 0 ? (
        <Alert>
          <AlertTitle>{t("projects.metrics.tracesTitle")}</AlertTitle>
          <AlertDescription>
            {t(metrics.trace_coverage.excluded === 1 ? "projects.metrics.tracesOne" : "projects.metrics.tracesMany", { count: metrics.trace_coverage.excluded })}
          </AlertDescription>
        </Alert>
      ) : null}
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
        {kpis.map(([label, value, detail]) => (
          <MetricCard key={label} label={label} value={value} detail={detail} />
        ))}
      </div>
      <Trend
        metrics={metrics}
        range={range}
        draft={draft}
        onDraft={setDraft}
        onApply={apply}
        onCurrentMonth={currentMonth}
        loading={refreshing}
      />
      <CoveragePanel metrics={metrics} />
      <CostTable
        title={t("projects.metrics.topTitle")}
        rows={metrics.top_completed}
        compact
      />
      {metrics.top_completed_excluded > 0 ? (
        <p className="-mt-3 text-xs text-muted-foreground">
          {t(metrics.top_completed_excluded === 1 ? "projects.metrics.excludedOne" : "projects.metrics.excludedMany", { count: metrics.top_completed_excluded })}
        </p>
      ) : null}
      <div className="grid gap-4 xl:grid-cols-2">
        <CostTable
          title={t("projects.metrics.failedTitle")}
          rows={failed}
        />
        <DistributionTable
          title={t("projects.metrics.agentsTitle")}
          rows={
            metrics.devteam_agents === null
              ? []
              : sortByTokens(metrics.devteam_agents).slice(0, 10)
          }
          agents
        />
        <DistributionTable
          title={t("projects.metrics.providerTitle")}
          rows={sortByTokens(metrics.providers)}
        />
        <DistributionTable
          title={t("projects.metrics.modelTitle")}
          rows={sortByTokens(metrics.models)}
        />
      </div>
      {metrics.devteam_agents === null ? (
        <p role="status" className="text-sm text-muted-foreground">
          {t("projects.metrics.updateAgentsCli")}
        </p>
      ) : null}
    </div>
  );
}

export function ProjectMetrics({
  projectId,
  active,
}: {
  projectId: string;
  active: boolean;
}) {
  const t = useT();
  const { range, setRange, visible, refreshing, reload } =
    useProjectMetrics(projectId);
  return (
    <section aria-labelledby="project-metrics-heading" className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 id="project-metrics-heading" className="text-lg font-semibold">
            {t("projects.metrics.title")}
          </h2>
          <p className="text-sm text-muted-foreground">
            {t("projects.metrics.subtitle")}
          </p>
        </div>
        <Button
          variant="outline"
          size="sm"
          onClick={reload}
          disabled={refreshing || !active}
        >
          <RefreshCw className="mr-2 size-4" aria-hidden="true" />
          {t("projects.common.refresh")}
        </Button>
      </div>
      {visible === null ? <Loading what="devteam insights report" /> : null}
      {visible?.result.ok === false ? (
        <Problem problem={visible.result} />
      ) : null}
      {visible?.result.ok === true ? (
        <Dashboard
          metrics={visible.result.data}
          range={range}
          setRange={setRange}
          refreshing={refreshing}
        />
      ) : null}
    </section>
  );
}
