import { Line, LineChart, ResponsiveContainer } from "recharts";
import { useChartTheme } from "./chartTheme";

export interface SparklinePoint {
  date: string;
  value: number;
}

export interface SparklineProps {
  data: SparklinePoint[];
  color?: string;
  width?: number;
  height?: number;
}

/**
 * Minimal inline trend line for a DataTable cell (Usage summary table's
 * per-model "Trend" column, DESIGN-NOTES §4) — no axes, no grid, no
 * tooltip, just the stroke.
 */
export function Sparkline({
  data,
  color,
  width = 80,
  height = 24,
}: SparklineProps) {
  const theme = useChartTheme();
  const stroke = color ?? theme.palette[0];

  return (
    <div style={{ width, height }}>
      <ResponsiveContainer width="100%" height="100%">
        <LineChart
          data={data}
          margin={{ top: 2, right: 2, bottom: 2, left: 2 }}
        >
          <Line
            type="monotone"
            dataKey="value"
            stroke={stroke}
            strokeWidth={1.5}
            dot={false}
            isAnimationActive={false}
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
