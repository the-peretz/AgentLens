import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { ExtraUsageMonthsResponse } from "../../api/types";
import { tooltipStyle, useChartTheme } from "../charts/chartTheme";
import { fmtMonthShort, fmtUsd } from "../../lib/format";
import { monthSuffix } from "./monthStatus";

interface MonthlyTrendProps {
  months: ExtraUsageMonthsResponse["months"];
  /** The month currently shown below, highlighted; null in window mode. */
  selected: string | null;
  onSelect(month: string): void;
}

/**
 * Extra spend per calendar month, stacked by team. Clicking a month selects
 * it. Stacking is safe: team spend is per team plan, so the bars' heights are
 * the org totals (unlike api cost, which repeats per team).
 */
export function MonthlyTrend({
  months,
  selected,
  onSelect,
}: MonthlyTrendProps) {
  const theme = useChartTheme();
  const teams = [
    ...new Set(months.flatMap((m) => m.teams.map((t) => t.org_name))),
  ].sort();
  const data = months.map((m) => ({
    month: m.month,
    label: `${fmtMonthShort(m.month)}${monthSuffix(m)}`,
    ...Object.fromEntries(m.teams.map((t) => [t.org_name, t.spend_usd])),
  }));

  return (
    <section
      aria-label="Monthly extra spend"
      className="rounded-card border border-hairline bg-card px-4 py-3"
    >
      <h2 className="text-[13px] font-semibold text-primary">
        Monthly extra spend
      </h2>
      <p className="mb-2 text-[11.5px] text-faint">
        All teams, stacked by team · click a month to open it
      </p>
      <div style={{ width: "100%", height: 200 }}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart
            data={data}
            margin={{ top: 4, right: 8, bottom: 0, left: 0 }}
            onClick={(state) => {
              const index = state?.activeTooltipIndex;
              if (typeof index === "number" && data[index])
                onSelect(data[index].month);
            }}
          >
            <CartesianGrid stroke={theme.grid} vertical={false} />
            <XAxis
              dataKey="label"
              tick={{ fontSize: 10, fill: theme.axis }}
              axisLine={{ stroke: theme.grid }}
              tickLine={false}
            />
            <YAxis
              tick={{ fontSize: 10, fill: theme.axis }}
              axisLine={false}
              tickLine={false}
              tickFormatter={(n: number) => fmtUsd(n)}
              width={56}
            />
            <Tooltip
              {...tooltipStyle(theme)}
              formatter={(v: number) => fmtUsd(v)}
            />
            <Legend wrapperStyle={{ fontSize: 11 }} />
            {teams.map((team, i) => (
              <Bar
                key={team}
                dataKey={team}
                stackId="spend"
                fill={theme.palette[i % theme.palette.length]}
                maxBarSize={36}
                isAnimationActive={false}
                cursor="pointer"
              />
            ))}
          </BarChart>
        </ResponsiveContainer>
      </div>
      {/* Keyboard/screen-reader path to the same action as clicking a bar. */}
      <ul className="mt-2 flex flex-wrap gap-2" aria-label="Months">
        {months.map((m) => (
          <li key={m.month}>
            <button
              type="button"
              aria-pressed={selected === m.month}
              onClick={() => onSelect(m.month)}
              className={[
                "rounded-full border px-2.5 py-1 text-[11px] font-medium tabular-nums",
                selected === m.month
                  ? "border-accent bg-accent-bg text-accent"
                  : "border-hairline text-muted hover:bg-card-alt",
              ].join(" ")}
            >
              {fmtMonthShort(m.month)} {m.month.slice(0, 4)}
              {monthSuffix(m)} · {fmtUsd(m.total_spend_usd)}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
