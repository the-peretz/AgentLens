import {
  Bar,
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { useChartTheme, tooltipStyle } from "./chartTheme";

export interface DivergingBarsOverlay {
  /** Field on each `up`/`down` row read for this overlay line's value. */
  key: string;
  color?: string;
  label?: string;
}

export interface DivergingBarsProps {
  /** Rows for the upward (positive/added) bars, keyed by `xKey`. */
  up: Array<Record<string, unknown>>;
  /** Rows for the downward (negative/removed) bars — values are plotted negative regardless of sign in the input. */
  down: Array<Record<string, unknown>>;
  upKey: string;
  downKey: string;
  xKey?: string;
  upColor?: string;
  downColor?: string;
  /** Line series overlaid on top of the diverging bars (e.g. commits + PRs, resolution #5). */
  overlays?: DivergingBarsOverlay[];
  height?: number;
}

/**
 * Diverging bar chart: `up` values grow from a mid baseline upward, `down`
 * values grow downward from the same baseline (Impact "Daily code churn",
 * DESIGN-NOTES §4) — plus any number of line overlays (both commits AND PRs
 * per the plan's binding resolution #5, not just commits like the mockup).
 * Merges `up`/`down`/overlay rows by `xKey` into one dataset; `down` values
 * are negated so Recharts renders them below the zero reference line.
 */
export function DivergingBars({
  up,
  down,
  upKey,
  downKey,
  xKey = "date",
  upColor,
  downColor,
  overlays = [],
  height = 220,
}: DivergingBarsProps) {
  const theme = useChartTheme();
  const upFill = upColor ?? theme.green;
  const downFill = downColor ?? theme.red;

  const byX = new Map<string, Record<string, unknown>>();
  for (const row of up) {
    const x = String(row[xKey]);
    byX.set(x, { ...byX.get(x), [xKey]: x, up: Number(row[upKey] ?? 0) });
  }
  for (const row of down) {
    const x = String(row[xKey]);
    byX.set(x, {
      ...byX.get(x),
      [xKey]: x,
      down: -Math.abs(Number(row[downKey] ?? 0)),
    });
  }
  for (const overlay of overlays) {
    for (const row of up) {
      const x = String(row[xKey]);
      if (overlay.key in row) {
        byX.set(x, {
          ...byX.get(x),
          [xKey]: x,
          [overlay.key]: Number(row[overlay.key] ?? 0),
        });
      }
    }
    for (const row of down) {
      const x = String(row[xKey]);
      if (overlay.key in row) {
        byX.set(x, {
          ...byX.get(x),
          [xKey]: x,
          [overlay.key]: Number(row[overlay.key] ?? 0),
        });
      }
    }
  }
  const merged = Array.from(byX.values());

  return (
    <div style={{ width: "100%", height }}>
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart
          data={merged}
          margin={{ top: 4, right: 8, bottom: 0, left: 0 }}
        >
          <CartesianGrid stroke={theme.grid} vertical={false} />
          <XAxis
            dataKey={xKey}
            tick={{ fontSize: 10, fill: theme.axis }}
            axisLine={{ stroke: theme.grid }}
            tickLine={false}
          />
          <YAxis
            yAxisId="bars"
            tick={{ fontSize: 10, fill: theme.axis }}
            axisLine={false}
            tickLine={false}
            width={40}
          />
          {overlays.length > 0 && (
            <YAxis
              yAxisId="overlay"
              orientation="right"
              hide
              domain={["auto", "auto"]}
            />
          )}
          <ReferenceLine yAxisId="bars" y={0} stroke={theme.grid} />
          <Tooltip {...tooltipStyle(theme)} />
          <Bar
            yAxisId="bars"
            dataKey="up"
            name="Added"
            fill={upFill}
            radius={[2, 2, 0, 0]}
            maxBarSize={10}
            isAnimationActive={false}
          />
          <Bar
            yAxisId="bars"
            dataKey="down"
            name="Removed"
            fill={downFill}
            radius={[0, 0, 2, 2]}
            maxBarSize={10}
            isAnimationActive={false}
          />
          {overlays.map((overlay, i) => (
            <Line
              key={overlay.key}
              yAxisId="overlay"
              type="monotone"
              dataKey={overlay.key}
              name={overlay.label ?? overlay.key}
              stroke={
                overlay.color ?? theme.palette[(i + 1) % theme.palette.length]
              }
              strokeWidth={1.6}
              dot={false}
              isAnimationActive={false}
            />
          ))}
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}
