import { Cell, Pie, PieChart, ResponsiveContainer } from "recharts";
import { useChartTheme } from "./chartTheme";
import { fmtPct } from "../../lib/format";

export interface DonutProps {
  /** 0-1 fraction (e.g. accept_rate, adoption_rate) — NOT 0-100. */
  pct: number;
  /** Center label; defaults to the formatted percentage. */
  value?: string;
  color?: string;
  size?: number;
  thickness?: number;
}

/**
 * Ring/donut chart for a single 0-1 rate — Seat Adoption's adoption rate,
 * User Detail's edit-accept rate (DESIGN-NOTES §4). Rendered as a 2-slice
 * pie (filled + track) with a centered percentage label, matching the
 * mockups' hand-rolled `stroke-dasharray` SVG-donut trick.
 */
export function Donut({
  pct,
  value,
  color,
  size = 120,
  thickness = 12,
}: DonutProps) {
  const theme = useChartTheme();
  const fill = color ?? theme.palette[0];
  const clamped = Math.max(0, Math.min(1, pct));
  const data = [
    { name: "value", amount: clamped },
    { name: "rest", amount: 1 - clamped },
  ];
  const label = value ?? fmtPct(clamped);
  const outerRadius = size / 2;
  const innerRadius = outerRadius - thickness;

  return (
    <div style={{ width: size, height: size, position: "relative" }}>
      <ResponsiveContainer width="100%" height="100%">
        <PieChart>
          <Pie
            data={data}
            dataKey="amount"
            nameKey="name"
            startAngle={90}
            endAngle={-270}
            innerRadius={innerRadius}
            outerRadius={outerRadius}
            stroke="none"
            isAnimationActive={false}
          >
            <Cell fill={fill} />
            <Cell fill={theme.gridStrong} />
          </Pie>
        </PieChart>
      </ResponsiveContainer>
      <div
        className="pointer-events-none absolute inset-0 flex items-center justify-center text-[15px] font-semibold text-primary"
        style={{ letterSpacing: "-0.02em" }}
      >
        {label}
      </div>
    </div>
  );
}
