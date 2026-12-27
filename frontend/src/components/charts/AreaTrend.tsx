import { useId } from "react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { useChartTheme, tooltipStyle } from "./chartTheme";

export interface AreaTrendPoint {
  date: string;
  value: number;
}

export interface AreaTrendProps {
  data: AreaTrendPoint[];
  color?: string;
  height?: number;
  /** Formats the Y-axis tick / tooltip value (e.g. `fmtUsd`); defaults to the raw number. */
  formatValue?: (n: number) => string;
}

/**
 * Single-series area+line chart matching the Overview "Cost trend" widget
 * (DESIGN-NOTES §4): low-opacity fill (13%) under a solid stroke, hairline
 * gridlines, no axis line/tick marks beyond the labels themselves.
 */
export function AreaTrend({
  data,
  color,
  height = 190,
  formatValue,
}: AreaTrendProps) {
  const theme = useChartTheme();
  const stroke = color ?? theme.palette[0];
  const fmt = formatValue ?? ((n: number) => String(n));
  const gradientId = `area-trend-fill-${useId()}`;

  return (
    <div style={{ width: "100%", height }}>
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart
          data={data}
          margin={{ top: 4, right: 8, bottom: 0, left: 0 }}
        >
          <defs>
            <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={stroke} stopOpacity={0.13} />
              <stop offset="100%" stopColor={stroke} stopOpacity={0.13} />
            </linearGradient>
          </defs>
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
            tickFormatter={fmt}
            width={48}
          />
          <Tooltip {...tooltipStyle(theme)} formatter={(v: number) => fmt(v)} />
          <Area
            type="monotone"
            dataKey="value"
            stroke={stroke}
            strokeWidth={1.8}
            fill={`url(#${gradientId})`}
            dot={false}
            activeDot={{ r: 3 }}
            isAnimationActive={false}
          />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}
