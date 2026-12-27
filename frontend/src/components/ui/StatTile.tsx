import { ArrowDown, ArrowUp } from "lucide-react";
import type { ReactNode } from "react";

export interface StatTileDelta {
  value: string;
  direction: "up" | "down";
  /** Whether this direction is a good outcome (colors green) or bad (colors red) — independent of arrow direction (e.g. "up" in errors is bad). */
  good: boolean;
}

export interface StatTileProps {
  label: string;
  value: ReactNode;
  sub?: ReactNode;
  delta?: StatTileDelta;
  /** Renders a pulsing live dot next to the label (Overview "Today" strip, DESIGN-NOTES §4) — pass `false`/omit once data is degraded to swap to the static amber dot via `liveDegraded`. */
  live?: boolean;
  /** When `live` is set and the backing payload is degraded, the dot turns solid amber and stops pulsing instead of green (DESIGN-NOTES §4). */
  liveDegraded?: boolean;
  className?: string;
}

/**
 * KPI stat tile — the workhorse widget across every page (Overview KPIs,
 * User Detail impact, Seat Adoption summary, etc). Value is `21-26px/600`
 * per DESIGN-NOTES §1; `delta` renders a small up/down arrow + text colored
 * green/red by `good`, not by `direction` (an "up" error count is bad).
 */
export function StatTile({
  label,
  value,
  sub,
  delta,
  live,
  liveDegraded = false,
  className,
}: StatTileProps) {
  const ArrowIcon = delta?.direction === "up" ? ArrowUp : ArrowDown;
  return (
    <div
      className={[
        "flex flex-col gap-1.5 rounded-card border border-hairline bg-card p-3.5",
        className ?? "",
      ].join(" ")}
    >
      <div className="flex items-center gap-1.5 text-[11.5px] font-medium text-muted">
        {live !== undefined && (
          <span
            aria-hidden="true"
            className="h-[7px] w-[7px] flex-none rounded-full"
            style={{
              background: liveDegraded ? "var(--amber)" : "var(--green)",
              animation: liveDegraded
                ? "none"
                : "livepulse 2s ease-in-out infinite",
            }}
          />
        )}
        <span>{label}</span>
      </div>
      <div className="text-[26px] font-semibold leading-[1.1] tracking-tight text-primary">
        {value}
      </div>
      {delta && (
        <div
          className="flex items-center gap-1 text-[11px] font-medium"
          style={{ color: delta.good ? "var(--green)" : "var(--red)" }}
        >
          <ArrowIcon size={10} strokeWidth={1.8} />
          <span>{delta.value}</span>
        </div>
      )}
      {!delta && sub && <div className="text-[11px] text-faint">{sub}</div>}
    </div>
  );
}
