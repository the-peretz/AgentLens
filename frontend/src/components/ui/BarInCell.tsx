export interface BarInCellProps {
  /** 0-1 fraction of the bar's own scale (NOT necessarily a percentage-of-100 — callers normalize, e.g. `rate * 5` for failure-rate bars per the mockup). */
  fraction: number;
  color?: string;
  /** Optional trailing label rendered to the right of the bar track (e.g. "18.4%"). */
  label?: string;
  labelColor?: string;
  className?: string;
}

/**
 * Track+fill progress bar used pervasively for sessions/invocations/success
 * rate/failure rate (DESIGN-NOTES §1, §4 "bar-in-cell"). Two nested divs: a
 * `--panel2` track and a colored fill sized by `fraction` (clamped 0-1).
 */
export function BarInCell({
  fraction,
  color = "var(--accent)",
  label,
  labelColor,
  className,
}: BarInCellProps) {
  const pct = Math.max(0, Math.min(1, fraction)) * 100;
  return (
    <span className={["flex items-center gap-2", className ?? ""].join(" ")}>
      <span className="block h-[5px] flex-1 overflow-hidden rounded-[3px] bg-card-alt">
        <span
          className="block h-full rounded-[3px]"
          style={{ width: `${pct}%`, background: color }}
        />
      </span>
      {label && (
        <span
          className="flex-none text-right text-[11.5px] font-semibold"
          style={{ color: labelColor ?? color, minWidth: 40 }}
        >
          {label}
        </span>
      )}
    </span>
  );
}
