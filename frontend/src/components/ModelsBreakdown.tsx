import { fmtUsd } from "../lib/format";
import { Card } from "./ui/Card";
import { EmptyState } from "./ui/EmptyState";

export interface ModelsBreakdownRow {
  model: string;
  requests: number;
  /** Null for non-admin viewers (server-side redaction). */
  cost_usd: number | null;
}

/** The "Models" card: one row per model. Cost shows (and rows sort by it) only when `showCost`. */
export function ModelsBreakdown({
  models,
  showCost,
}: {
  models: ModelsBreakdownRow[];
  showCost: boolean;
}) {
  const rows = showCost
    ? [...models].sort((a, b) => (b.cost_usd ?? 0) - (a.cost_usd ?? 0))
    : models;
  return (
    <Card title="Models">
      {rows.length === 0 ? (
        <EmptyState label="No model usage recorded" />
      ) : (
        <ul className="flex flex-col gap-1.5">
          {rows.map((m) => (
            <li key={m.model} className="flex items-center gap-3 text-[12.5px]">
              <span className="min-w-0 flex-1 truncate font-mono text-[11.5px] text-primary">
                {m.model}
              </span>
              {showCost && (
                <span className="w-20 text-right tabular-nums text-muted">
                  {fmtUsd(m.cost_usd)}
                </span>
              )}
              <span className="w-28 text-right tabular-nums text-faint">
                {m.requests.toLocaleString()} requests
              </span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
