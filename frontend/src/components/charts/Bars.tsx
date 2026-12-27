import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { useChartTheme, tooltipStyle } from "./chartTheme";

export interface BarsProps {
  data: Array<Record<string, unknown>>;
  /** Field read for the bar height. */
  dataKey: string;
  /** Field read for the X-axis category label. */
  xKey?: string;
  color?: string;
  /** Optional fill opacity, for muted bars such as Skill Detail's daily series. */
  fillOpacity?: number;
  height?: number;
  /**
   * Per-bar color override (e.g. Overview's 3-tier red/amber/accent error
   * coloring) — receives the row and its default color, returns the color
   * to use for that bar.
   */
  colorForRow?: (row: Record<string, unknown>, defaultColor: string) => string;
  formatValue?: (n: number) => string;
}

/**
 * Single-series bar chart matching Overview "API errors", Impact churn,
 * Skills daily invocations, etc. (DESIGN-NOTES §4). Bars have no radius on
 * the bottom, a slight radius on top, per the hand-rolled mockup bars.
 */
export function Bars({
  data,
  dataKey,
  xKey = "date",
  color,
  fillOpacity = 1,
  height = 190,
  colorForRow,
  formatValue,
}: BarsProps) {
  const theme = useChartTheme();
  const fill = color ?? theme.palette[0];
  const fmt = formatValue ?? ((n: number) => String(n));

  return (
    <div style={{ width: "100%", height }}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 4, right: 8, bottom: 0, left: 0 }}>
          <CartesianGrid stroke={theme.grid} vertical={false} />
          <XAxis
            dataKey={xKey}
            tick={{ fontSize: 10, fill: theme.axis }}
            axisLine={{ stroke: theme.grid }}
            tickLine={false}
          />
          <YAxis
            tick={{ fontSize: 10, fill: theme.axis }}
            axisLine={false}
            tickLine={false}
            tickFormatter={fmt}
            width={40}
          />
          <Tooltip {...tooltipStyle(theme)} formatter={(v: number) => fmt(v)} />
          <Bar
            dataKey={dataKey}
            radius={[2, 2, 0, 0]}
            maxBarSize={18}
            isAnimationActive={false}
          >
            {data.map((row, i) => (
              <Cell
                key={i}
                fill={colorForRow ? colorForRow(row, fill) : fill}
                fillOpacity={fillOpacity}
              />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
