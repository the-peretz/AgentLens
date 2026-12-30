import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router";

const DEFAULT_DAYS = 30;

/**
 * Formats a Date as a `YYYY-MM-DD` string using its UTC calendar date. Data is
 * stored by UTC date and the API's "today" is the UTC date, so ranges built from
 * the viewer's local date would miss (or run past) the newest day.
 */
function toIsoDate(d: Date): string {
  return d.toISOString().slice(0, 10);
}

function today(): Date {
  if (import.meta.env.MODE === "tour") return new Date(import.meta.env.VITE_TOUR_DATE + "T12:00:00Z");
  return new Date();
}

/** The `from`/`to` of a preset: the last `days` days ending today, in UTC. */
export function presetRange(days: number): { from: string; to: string } {
  const to = today();
  const from = new Date(to);
  from.setUTCDate(from.getUTCDate() - days);
  return { from: toIsoDate(from), to: toIsoDate(to) };
}

const ISO_DATE_RE = /^\d{4}-\d{2}-\d{2}$/;


export function isValidIsoDate(value: unknown): value is string {
  if (typeof value !== "string" || !ISO_DATE_RE.test(value)) return false;
  const year = Number(value.slice(0, 4));
  const month = Number(value.slice(5, 7));
  const day = Number(value.slice(8, 10));
  const parsed = new Date(year, month - 1, day);
  return (
    parsed.getFullYear() === year &&
    parsed.getMonth() === month - 1 &&
    parsed.getDate() === day
  );
}

export interface DateRange {
  from: string;
  to: string;
  /**
   * Sets the range in the URL (`?from&to`). The API 422s on `from > to`; this
   * hook enforces the invariant client-side by clamping `from` to `to` when
   * `from > to`, rather than silently no-op'ing the whole call — a caller
   * that lets a user drag a "from" date past "to" still ends up with a valid,
   * visibly-consistent range instead of stale state.
   */
  setRange(from: string, to: string): void;
  /** Sets the range to the last `days` days ending today (`from=today-days`, `to=today`). */
  preset(days: number): void;
}

/**
 * Reads/writes the global date-range from the URL search params (`?from&to`),
 * defaulting to the last 30 days (computed at call time) when absent.
 */
export function useDateRange(): DateRange {
  const [searchParams, setSearchParams] = useSearchParams();

  const { from, to } = useMemo(() => {
    const rawFrom = searchParams.get("from");
    const rawTo = searchParams.get("to");
    const defaults = presetRange(DEFAULT_DAYS);
    const resolvedFrom = isValidIsoDate(rawFrom) ? rawFrom : defaults.from;
    const resolvedTo = isValidIsoDate(rawTo) ? rawTo : defaults.to;
    return resolvedFrom > resolvedTo
      ? { from: resolvedTo, to: resolvedTo }
      : { from: resolvedFrom, to: resolvedTo };
  }, [searchParams]);

  const setRange = useCallback(
    (nextFrom: string, nextTo: string) => {
      const [clampedFrom, clampedTo] =
        nextFrom > nextTo ? [nextTo, nextTo] : [nextFrom, nextTo];
      setSearchParams((prev) => {
        const next = new URLSearchParams(prev);
        next.set("from", clampedFrom);
        next.set("to", clampedTo);
        return next;
      });
    },
    [setSearchParams],
  );

  const preset = useCallback(
    (days: number) => {
      const { from, to } = presetRange(days);
      setRange(from, to);
    },
    [setRange],
  );

  return { from, to, setRange, preset };
}
