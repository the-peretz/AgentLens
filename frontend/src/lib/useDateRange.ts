import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router";

const DEFAULT_DAYS = 30;

/**
 * Formats a Date as a `YYYY-MM-DD` string using its LOCAL calendar date, not
 * `toISOString()` (which reads the UTC date). For a negative-offset timezone
 * (e.g. US) in the evening, the UTC date has already rolled over to
 * "tomorrow" while the user's local calendar date is still "today" — using
 * `toISOString()` there would produce a `to` date one day in the future,
 * which the from<=to invariant would then have to silently clamp away.
 */
function toIsoDate(d: Date): string {
  const year = d.getFullYear();
  const month = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function today(): Date {
  if (import.meta.env.MODE === "tour") return new Date(import.meta.env.VITE_TOUR_DATE + "T12:00:00");
  return new Date();
}

function daysAgo(days: number, from: Date = today()): Date {
  const d = new Date(from);
  d.setDate(d.getDate() - days);
  return d;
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
    const resolvedFrom = isValidIsoDate(rawFrom)
      ? rawFrom
      : toIsoDate(daysAgo(DEFAULT_DAYS));
    const resolvedTo = isValidIsoDate(rawTo) ? rawTo : toIsoDate(today());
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
      const to = today();
      const from = daysAgo(days, to);
      setRange(toIsoDate(from), toIsoDate(to));
    },
    [setRange],
  );

  return { from, to, setRange, preset };
}
