import { useChartTheme } from "./charts/chartTheme";
import { FAMILY_ORDER, familyColors } from "./modelFamilies";

export function ModelMixBar({
  families,
  total,
}: {
  families: Record<string, number>;
  total: number;
}) {
  const theme = useChartTheme();
  const colors = familyColors(theme);
  if (!total) return <span className="text-xs text-faint">no data</span>;
  const present = FAMILY_ORDER.filter((f) => families[f]);
  return (
    <div
      className="flex h-2 w-32 overflow-hidden rounded-full"
      role="img"
      aria-label={present
        .map((f) => `${f} ${Math.round((families[f]! / total) * 100)}%`)
        .join(", ")}
    >
      {present.map((f) => (
        <div
          key={f}
          data-testid="model-segment"
          data-family={f}
          title={`${f}: ${Math.round((families[f]! / total) * 100)}%`}
          style={{
            width: `${(families[f]! / total) * 100}%`,
            background: colors[f],
          }}
        />
      ))}
    </div>
  );
}
