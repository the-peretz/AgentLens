import { useMemo, useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { apiDownload } from "../api/client";
import { useUsage } from "../api/hooks";
import type { UsageGroupBy, UsageSeriesPoint } from "../api/types";
import { Sparkline } from "../components/charts/Sparkline";
import {
  tooltipStyle,
  useChartTheme,
  type ChartTheme,
} from "../components/charts/chartTheme";
import { Card } from "../components/ui/Card";
import { DataTable, type Column } from "../components/ui/DataTable";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import { ChartSkeleton, TableSkeleton } from "../components/ui/Skeletons";
import { fmtPct, fmtTokens, fmtUsd } from "../lib/format";
import { useDateRange } from "../lib/useDateRange";
import { usePageTitle } from "../lib/usePageHeader";
import { useTelemetry } from "../lib/telemetry";
import { useViewer } from "../lib/viewer";

interface DailyUsage {
  date: string;
  [key: string]: string | number;
}

interface UsageSummary {
  key: string;
  cost_usd: number;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  cache_creation_tokens: number;
  trend: Array<{ date: string; value: number }>;
}

const tokenFields = [
  ["input_tokens", "Input", "input"],
  ["output_tokens", "Output", "output"],
  ["cache_read_tokens", "Cache read", "cache-read"],
  ["cache_creation_tokens", "Cache creation", "cache-creation"],
] as const;

type TokenField = (typeof tokenFields)[number];

/** Cache read is green (`c4`); cache creation is orange (`c3`) per the Usage design. */
const tokenPaletteIndices = [0, 1, 3, 2] as const;

interface LegendEntry {
  label: string;
  color: string;
  paletteIndex?: number;
  testId?: string;
}

function calendarDates(from: string, to: string): string[] {
  const cursor = new Date(`${from}T00:00:00Z`);
  const end = new Date(`${to}T00:00:00Z`);
  const dates: string[] = [];

  while (cursor <= end) {
    dates.push(cursor.toISOString().slice(0, 10));
    cursor.setUTCDate(cursor.getUTCDate() + 1);
  }
  return dates;
}

function aggregateUsage(
  series: UsageSeriesPoint[],
  range: { from: string; to: string },
) {
  const keys = [...new Set(series.map((point) => point.key))].sort();
  const daily = new Map<string, DailyUsage>(
    calendarDates(range.from, range.to).map((date) => [
      date,
      {
        date,
        ...Object.fromEntries(keys.map((key) => [key, 0])),
        ...Object.fromEntries(tokenFields.map(([field]) => [field, 0])),
      },
    ]),
  );
  const summaries = new Map<string, UsageSummary>(
    keys.map((key) => [
      key,
      {
        key,
        cost_usd: 0,
        input_tokens: 0,
        output_tokens: 0,
        cache_read_tokens: 0,
        cache_creation_tokens: 0,
        trend: [],
      },
    ]),
  );

  for (const point of series) {
    const day = daily.get(point.date);
    const summary = summaries.get(point.key);
    if (!day || !summary) continue;

    day[point.key] = (day[point.key] as number) + point.cost_usd;
    for (const [field] of tokenFields) {
      day[field] = (day[field] as number) + point[field];
    }

    summary.cost_usd += point.cost_usd;
    summary.input_tokens += point.input_tokens;
    summary.output_tokens += point.output_tokens;
    summary.cache_read_tokens += point.cache_read_tokens;
    summary.cache_creation_tokens += point.cache_creation_tokens;
  }

  const dailyRows = [...daily.values()];
  const summaryRows = [...summaries.values()]
    .map((row) => ({
      ...row,
      trend: dailyRows.map((day) => ({
        date: day.date,
        value: day[row.key] as number,
      })),
    }))
    .sort((a, b) => b.cost_usd - a.cost_usd);
  const totals = summaryRows.reduce(
    (all, row) => ({
      input_tokens: all.input_tokens + row.input_tokens,
      cache_read_tokens: all.cache_read_tokens + row.cache_read_tokens,
    }),
    { input_tokens: 0, cache_read_tokens: 0 },
  );

  return { dailyRows, keys, summaryRows, totals };
}

function GroupToggle({
  groupBy,
  onChange,
}: {
  groupBy: UsageGroupBy;
  onChange: (group: UsageGroupBy) => void;
}) {
  const { hasUsage } = useTelemetry();
  if (!hasUsage("model-") || !hasUsage("")) return null;
  return (
    <div
      role="group"
      aria-label="Usage grouping"
      className="inline-flex rounded-lg border border-hairline bg-page p-0.5 text-[12px] font-medium"
    >
      {(["model", "user"] as const).map((group) => {
        const active = group === groupBy;
        return (
          <button
            key={group}
            type="button"
            aria-pressed={active}
            onClick={() => onChange(group)}
            className={[
              "rounded-md px-3 py-1.5 transition-colors",
              active
                ? "bg-accent-soft text-accent"
                : "text-muted hover:bg-card-alt hover:text-primary",
            ].join(" ")}
          >
            By {group}
          </button>
        );
      })}
    </div>
  );
}

function ChartLegend({ entries }: { entries: LegendEntry[] }) {
  return (
    <div
      role="group"
      aria-label="Token breakdown legend"
      className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-muted"
    >
      {entries.map((entry) => (
        <span key={entry.label} className="flex items-center gap-1.5">
          <span
            aria-hidden="true"
            className="h-2 w-2 rounded-[2px]"
            data-testid={entry.testId}
            data-palette-index={entry.paletteIndex}
            style={{ background: entry.color }}
          />
          {entry.label}
        </span>
      ))}
    </div>
  );
}

function CostLegend({
  entries,
  onToggle,
}: {
  entries: Array<LegendEntry & { visible: boolean }>;
  onToggle: (key: string) => void;
}) {
  return (
    <div
      role="group"
      aria-label="Cost series legend"
      className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-muted"
    >
      {entries.map((entry) => (
        <button
          key={entry.label}
          type="button"
          aria-pressed={entry.visible}
          onClick={() => onToggle(entry.label)}
          className={[
            "flex items-center gap-1.5 rounded px-0.5 text-left transition-opacity",
            entry.visible ? "" : "opacity-45 line-through",
          ].join(" ")}
        >
          <span
            aria-hidden="true"
            className="h-2 w-2 rounded-[2px]"
            style={{ background: entry.color }}
          />
          {entry.label}
        </button>
      ))}
    </div>
  );
}

function StackedCostChart({
  data,
  keys,
  keyColors,
  theme,
}: {
  data: DailyUsage[];
  keys: string[];
  keyColors: Map<string, string>;
  theme: ChartTheme;
}) {
  const highestDailyCost = Math.max(
    0,
    ...data.map((day) =>
      keys.reduce((total, key) => total + (day[key] as number), 0),
    ),
  );
  const axisDecimals = highestDailyCost < 1 ? 4 : highestDailyCost < 10 ? 2 : 0;

  return (
    <div aria-hidden="true" className="h-[220px]">
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart
          data={data}
          margin={{ top: 4, right: 8, bottom: 0, left: 0 }}
        >
          <CartesianGrid stroke={theme.grid} vertical={false} />
          <XAxis
            dataKey="date"
            tick={{ fontSize: 10, fill: theme.axis }}
            axisLine={{ stroke: theme.grid }}
            tickLine={false}
          />
          <YAxis
            tick={{ fontSize: 10, fill: theme.axis }}
            axisLine={false}
            tickLine={false}
            tickFormatter={(value) => fmtUsd(value, { decimals: axisDecimals })}
            width={56}
          />
          <Tooltip
            {...tooltipStyle(theme)}
            formatter={(value: number) => fmtUsd(value, { decimals: 4 })}
          />
          {keys.map((key) => (
            <Area
              key={key}
              type="monotone"
              dataKey={key}
              name={key}
              stackId="cost"
              stroke={keyColors.get(key)}
              fill={keyColors.get(key)}
              fillOpacity={0.55}
              isAnimationActive={false}
            />
          ))}
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}

function StackedTokenChart({
  fields,
  data,
  theme,
}: {
  fields: TokenField[];
  data: DailyUsage[];
  theme: ChartTheme;
}) {
  return (
    <div aria-hidden="true" className="h-[190px]">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 4, right: 8, bottom: 0, left: 0 }}>
          <CartesianGrid stroke={theme.grid} vertical={false} />
          <XAxis
            dataKey="date"
            tick={{ fontSize: 10, fill: theme.axis }}
            axisLine={{ stroke: theme.grid }}
            tickLine={false}
          />
          <YAxis
            tick={{ fontSize: 10, fill: theme.axis }}
            axisLine={false}
            tickLine={false}
            tickFormatter={fmtTokens}
            width={48}
          />
          <Tooltip
            {...tooltipStyle(theme)}
            formatter={(value: number) => fmtTokens(value)}
          />
          {fields.map(([field, label], index) => (
            <Bar
              key={field}
              dataKey={field}
              name={label}
              stackId="tokens"
              fill={
                theme.palette[tokenPaletteIndices[index] % theme.palette.length]
              }
              isAnimationActive={false}
            />
          ))}
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

function DailyUsageAccessibleTable({
  data,
  keys,
  id,
  fields,
}: {
  fields: TokenField[];
  data: DailyUsage[];
  keys: string[];
  id: string;
}) {
  return (
    <div id={id} className="sr-only">
      <table aria-label="Daily usage chart data">
        <caption>
          Daily usage values represented in the charts
        </caption>
        <thead>
          <tr>
            <th scope="col">Date</th>
            {keys.map((key) => (
              <th key={key} scope="col">
                {key}
              </th>
            ))}
            {fields.map(([, label]) => (
              <th key={label} scope="col">
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {data.map((day) => (
            <tr key={String(day.date)}>
              <th scope="row">{day.date}</th>
              {keys.map((key) => {
                const value = day[key];
                return (
                  <td key={key}>
                    {typeof value === "number"
                      ? fmtUsd(value, { decimals: 4 })
                      : "No usage recorded"}
                  </td>
                );
              })}
              {fields.map(([field]) => (
                <td key={field}>{fmtTokens(day[field] as number)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function summaryColumns(
  fields: TokenField[],
  groupLabel: string,
  keyColors: Map<string, string>,
): Column<UsageSummary>[] {
  return [
    {
      key: "key",
      header: groupLabel,
      width: "minmax(180px, 1.4fr)",
      render: (row) => (
        <span className="flex items-center gap-2 font-mono text-[11.5px] text-primary">
          <span
            aria-hidden="true"
            className="h-2 w-2 rounded-[2px]"
            style={{ background: keyColors.get(row.key) }}
          />
          {row.key}
        </span>
      ),
    },
    {
      key: "cost_usd",
      header: "Cost",
      width: "110px",
      align: "right",
      sortValue: (row) => row.cost_usd,
      render: (row) => (
        <span className="font-medium tabular-nums text-primary">
          {fmtUsd(row.cost_usd)}
        </span>
      ),
    },
    ...fields.map(([field, label]) => ({
      key: field,
      header: label,
      width: "112px",
      align: "right" as const,
      sortValue: (row: UsageSummary) => row[field],
      render: (row: UsageSummary) => (
        <span className="tabular-nums text-muted">{fmtTokens(row[field])}</span>
      ),
    })),
    {
      key: "trend",
      header: "Trend",
      width: "92px",
      render: (row) => (
        <span aria-hidden="true">
          <Sparkline data={row.trend} color={keyColors.get(row.key)} />
        </span>
      ),
    },
  ];
}

export function Usage() {
  usePageTitle("Usage");
  const { isAdmin } = useViewer();
  const range = useDateRange();
  const { has, hasUsage } = useTelemetry();
  const [selected, setGroupBy] = useState<UsageGroupBy>("model");
  const groupBy = !hasUsage("model-") ? "user" : !hasUsage("") ? "model" : selected;
  const prefix = groupBy === "model" ? "model-" : "";
  const showCost = isAdmin && has(prefix + "billing");
  const fields = tokenFields.filter(([, , signal]) => has(prefix + signal));
  const [hiddenCostKeys, setHiddenCostKeys] = useState<Set<string>>(
    () => new Set(),
  );
  const usage = useUsage(range, groupBy);
  const theme = useChartTheme();
  const groupLabel = groupBy === "model" ? "Model" : "User";
  const aggregates = useMemo(
    () => aggregateUsage(usage.data?.series ?? [], range),
    [usage.data, range],
  );
  const cacheDenominator =
    aggregates.totals.input_tokens + aggregates.totals.cache_read_tokens;
  const cacheHitRatio =
    cacheDenominator > 0
      ? aggregates.totals.cache_read_tokens / cacheDenominator
      : 0;

  if (usage.isError && (!usage.data || usage.isLoading)) {
    return (
      <div className="flex w-full max-w-[1400px] flex-col gap-3.5">
        <GroupToggle groupBy={groupBy} onChange={setGroupBy} />
        <ErrorState label="Couldn't load usage data" />
      </div>
    );
  }

  if (usage.isLoading && !usage.data) {
    return (
      <div className="flex w-full max-w-[1400px] flex-col gap-3.5">
        <div className="flex items-center justify-between">
          <GroupToggle groupBy={groupBy} onChange={setGroupBy} />
          <div className="h-16 w-60 animate-pulse rounded-card bg-card-alt" />
        </div>
        <ChartSkeleton height={220} />
        <ChartSkeleton height={190} />
        <TableSkeleton rows={5} />
      </div>
    );
  }

  if (!usage.data) {
    return (
      <div className="flex w-full max-w-[1400px] flex-col gap-3.5">
        <GroupToggle groupBy={groupBy} onChange={setGroupBy} />
        <ErrorState label="Couldn't load usage data" />
      </div>
    );
  }
  if (usage.data.series.length === 0) {
    return (
      <div className="flex w-full max-w-[1400px] flex-col gap-3.5">
        <GroupToggle groupBy={groupBy} onChange={setGroupBy} />
        <EmptyState
          label="No usage data in range"
          sub={`${range.from} to ${range.to}`}
        />
      </div>
    );
  }

  const keyColors = new Map(
    aggregates.keys.map((key, index) => [
      key,
      theme.palette[index % theme.palette.length]!,
    ]),
  );
  const visibleCostKeys = aggregates.keys.filter(
    (key) => !hiddenCostKeys.has(key),
  );
  const costLegend = aggregates.keys.map((key) => ({
    label: key,
    color: keyColors.get(key)!,
    visible: !hiddenCostKeys.has(key),
  }));
  const tokenLegend = fields.map(([field, label], index) => ({
    label,
    color: theme.palette[tokenPaletteIndices[index] % theme.palette.length]!,
    paletteIndex: tokenPaletteIndices[index],
    testId: `usage-legend-${field}`,
  }));

  function toggleCostKey(key: string) {
    setHiddenCostKeys((previous) => {
      const next = new Set(previous);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }

  return (
    <div className="flex w-full max-w-[1400px] flex-col gap-3.5">
      <div className="flex flex-wrap items-center gap-3">
        <GroupToggle groupBy={groupBy} onChange={setGroupBy} />
        <div className="flex-1" />
        {/* Inline pill, not a StatTile: Usage.dc.html:52-57 specifies a
            single-row `display:flex;align-items:center;gap:12px` band, not the
            stacked label/value/sub of the shared tile. */}
        {has(prefix + "input") && has(prefix + "cache-read") && <div className="flex items-center gap-3 rounded-card border border-hairline bg-card px-4 py-2.5">
          <span className="text-[11px] text-faint">Cache-hit ratio</span>
          <span className="text-[18px] font-semibold text-success tabular-nums">
            {fmtPct(cacheHitRatio)}
          </span>
          <span className="text-[10.5px] text-faint">
            cache_read ÷ (input + cache_read)
          </span>
        </div>}
      </div>

      {usage.isRefetchError && (
        <div
          role="status"
          className="rounded-card border border-hairline bg-card-alt px-3 py-2 text-[12px] text-muted"
        >
          Couldn't refresh usage data — showing previously loaded results.
        </div>
      )}

      {showCost && (
        <Card
          title={`Cost per day by ${groupLabel.toLowerCase()}`}
          actions={<CostLegend entries={costLegend} onToggle={toggleCostKey} />}
        >
          <StackedCostChart
            data={aggregates.dailyRows}
            keys={visibleCostKeys}
            keyColors={keyColors}
            theme={theme}
          />
        </Card>
      )}

      {fields.length > 0 && <Card
        title="Token breakdown per day"
        actions={<ChartLegend entries={tokenLegend} />}
      >
        <StackedTokenChart fields={fields} data={aggregates.dailyRows} theme={theme} />
      </Card>}

      <DataTable
        columns={summaryColumns(fields, groupLabel, keyColors).filter(
          (c) => showCost || (c.key !== "cost_usd" && c.key !== "trend"),
        )}
        rows={aggregates.summaryRows}
        defaultSort={
          showCost
            ? { key: "cost_usd", direction: "desc" }
            : { key: fields[0]?.[0] ?? "key", direction: "desc" }
        }
        rowKey={(row) => row.key}
        exportName={`usage-by-${groupBy}`}
        onExport={() =>
          apiDownload("/api/export/usage", {
            from: range.from,
            to: range.to,
            group_by: groupBy,
          })
        }
        caption={`Grouped by ${groupLabel.toLowerCase()} · totals for ${range.from} to ${range.to}`}
      />
      <DailyUsageAccessibleTable
        data={aggregates.dailyRows}
        keys={showCost ? visibleCostKeys : []}
        id="usage-daily-data"
        fields={fields}
      />
    </div>
  );
}
