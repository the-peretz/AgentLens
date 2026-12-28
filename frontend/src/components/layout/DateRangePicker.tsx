import { useEffect, useRef, useState } from "react";
import { Calendar } from "lucide-react";
import type { DateRange } from "../../lib/useDateRange";

const PRESETS = [7, 14, 30, 90];

/**
 * Pure formatter, defensive against malformed input: `useDateRange` already
 * validates URL-sourced `from`/`to`, but this stays defensive so a bad value
 * degrades to the raw string instead of throwing out of render.
 */
function formatRangeDate(isoDate: string): string {
  const d = new Date(`${isoDate}T00:00:00`);
  if (Number.isNaN(d.getTime())) return isoDate;
  return new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "numeric",
  }).format(d);
}

/** True when `from`/`to` exactly match `preset(days)`'s output for "today". */
function matchesPreset(
  range: Pick<DateRange, "from" | "to">,
  days: number,
): boolean {
  const to = new Date();
  const from = new Date(to);
  from.setDate(from.getDate() - days);
  const toIso = (d: Date) =>
    `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  return range.from === toIso(from) && range.to === toIso(to);
}

export interface DateRangePickerProps {
  range: DateRange;
  /** Overview and Users include a custom-date segment; other list routes use presets only. */
  showCustomRange?: boolean;
}

/**
 * Segmented date-range pill (7/14/30/90d presets) plus a custom popover with
 * two date inputs. The popover enforces `from <= to` by clamping the "from"
 * input's max to the current "to" value and vice versa, in addition to
 * `useDateRange().setRange`'s own clamp — belt and suspenders against the
 * API's 422 on `from > to`.
 */
export function DateRangePicker({
  range,
  showCustomRange = false,
}: DateRangePickerProps) {
  const [open, setOpen] = useState(false);
  const [draftFrom, setDraftFrom] = useState(range.from);
  const [draftTo, setDraftTo] = useState(range.to);
  const containerRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    setDraftFrom(range.from);
    setDraftTo(range.to);
  }, [open, range.from, range.to]);

  useEffect(() => {
    if (!open) return;
    function onClick(e: MouseEvent) {
      if (
        containerRef.current &&
        !containerRef.current.contains(e.target as Node)
      ) {
        setOpen(false);
      }
    }
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") setOpen(false);
    }
    document.addEventListener("mousedown", onClick);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onClick);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  function applyCustomRange() {
    range.setRange(draftFrom, draftTo);
    setOpen(false);
    triggerRef.current?.focus();
  }

  return (
    <div ref={containerRef} className="relative">
      <div
        role="group"
        aria-label="Date range presets"
        className="flex items-center gap-0.5 rounded-lg border border-hairline bg-surface p-0.5"
      >
        {PRESETS.map((days) => {
          const active = matchesPreset(range, days);
          return (
            <button
              key={days}
              type="button"
              onClick={() => range.preset(days)}
              aria-pressed={active}
              className={[
                "rounded-md px-1.5 sm:px-2.5 py-1 text-[12px] font-medium",
                active
                  ? "bg-accent-bg text-accent"
                  : "text-muted hover:text-primary",
              ].join(" ")}
            >
              {days}d
            </button>
          );
        })}

        {showCustomRange && (
          <>
            <div className="mx-0.5 h-4 w-px bg-hairline" aria-hidden="true" />

            <button
              ref={triggerRef}
              type="button"
              onClick={() => setOpen((o) => !o)}
              aria-expanded={open}
              aria-haspopup="dialog"
              className="flex items-center gap-1.5 rounded-md px-1.5 sm:px-2.5 py-1 text-[12px] font-medium text-muted hover:text-primary"
            >
              <Calendar size={13} strokeWidth={1.6} />
              <span>
                {formatRangeDate(range.from)} – {formatRangeDate(range.to)}
              </span>
            </button>
          </>
        )}
      </div>

      {open && (
        <div
          role="dialog"
          aria-label="Custom date range"
          className="absolute right-0 top-[calc(100%+6px)] z-10 flex flex-col gap-2.5 rounded-[10px] border border-hairline bg-card p-3 shadow-lg"
          style={{ width: 240 }}
        >
          <label className="flex flex-col gap-1 text-[11px] text-muted">
            From
            <input
              type="date"
              value={draftFrom}
              max={draftTo}
              onChange={(e) => setDraftFrom(e.target.value)}
              className="rounded-md border border-hairline bg-surface px-2 py-1 text-[12px] text-primary"
            />
          </label>
          <label className="flex flex-col gap-1 text-[11px] text-muted">
            To
            <input
              type="date"
              value={draftTo}
              min={draftFrom}
              onChange={(e) => setDraftTo(e.target.value)}
              className="rounded-md border border-hairline bg-surface px-2 py-1 text-[12px] text-primary"
            />
          </label>
          <button
            type="button"
            onClick={applyCustomRange}
            className="rounded-md bg-accent-bg px-2.5 py-1.5 text-[12px] font-medium text-accent"
          >
            Apply
          </button>
        </div>
      )}
    </div>
  );
}
