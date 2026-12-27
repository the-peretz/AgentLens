/**
 * Formatting helpers shared across the dashboard. All `fmt*` helpers treat
 * `null`/`undefined` input as "no data" and render an em dash ("—") — this is
 * the shared convention for `live_unavailable` degraded payloads and any
 * other absent numeric field.
 */

const DASH = "—";

type Nullish<T> = T | null | undefined;

export interface FmtUsdOptions {

  decimals?: number;
}


export function fmtUsd(n: Nullish<number>, opts?: FmtUsdOptions): string {
  if (n === null || n === undefined || Number.isNaN(n)) return DASH;
  const decimals = opts?.decimals ?? 2;
  return `$${n.toLocaleString("en-US", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  })}`;
}

/** Abbreviates a token count, e.g. `1234567` -> `"1.2M"`, `1234` -> `"1.2K"`. */
export function fmtTokens(n: Nullish<number>): string {
  if (n === null || n === undefined || Number.isNaN(n)) return DASH;
  const abs = Math.abs(n);
  if (abs >= 1_000_000)
    return `${trimTrailingZero((n / 1_000_000).toFixed(1))}M`;
  if (abs >= 1_000) return `${trimTrailingZero((n / 1_000).toFixed(1))}K`;
  return `${n}`;
}

function trimTrailingZero(s: string): string {
  return s.endsWith(".0") ? s.slice(0, -2) : s;
}

/** Humanizes a duration given in seconds, e.g. `3661` -> `"1h 1m"`, `3.4` -> `"3.4s"`. */
export function fmtDuration(seconds: Nullish<number>): string {
  if (seconds === null || seconds === undefined || Number.isNaN(seconds))
    return DASH;
  const total = Math.max(0, seconds);
  if (total < 60) {
    const rounded = Math.round(total * 10) / 10;
    return `${trimTrailingZero(rounded.toFixed(1))}s`;
  }
  const totalMinutes = Math.floor(total / 60);
  const hours = Math.floor(totalMinutes / 60);
  const minutes = totalMinutes % 60;
  if (hours > 0) return `${hours}h ${minutes}m`;
  const secs = Math.round(total % 60);
  return `${minutes}m ${secs}s`;
}

/** Humanizes a duration given in milliseconds via {@link fmtDuration}. */
export function fmtDurationMs(ms: Nullish<number>): string {
  if (ms === null || ms === undefined || Number.isNaN(ms)) return DASH;
  return fmtDuration(ms / 1000);
}

/**
 * Formats a rate given as a 0-1 fraction (the scale every `*_rate` field in
 * `api/types.ts` uses, e.g. `success_rate`, `accept_rate`, `failure_rate`,
 * `adoption_rate` — all `round(x / y, 4)` on the backend) as a percentage
 * with one decimal, e.g. `fmtPct(0.9)` -> `"90.0%"`.
 */
export function fmtPct(n: Nullish<number>): string {
  if (n === null || n === undefined || Number.isNaN(n)) return DASH;
  return `${(n * 100).toFixed(1)}%`;
}

/**
 * Parses a naive-UTC ISO timestamp string from the API (no trailing "Z") —
 * parsed as UTC by appending "Z" when missing, or as-is when an explicit
 * offset/Z is already present. Callers render the resulting Date in local
 * time.
 *
 * The backend now normalizes every timestamp it emits — including
 * `spans[].ts`, which used to leak Coralogix's raw epoch-nanosecond
 * `$m.timestamp` value — to this same naive-UTC ISO string shape
 * (`services/sessions.py`'s `_iso_from_span_ts`), so this signature no
 * longer needs to accept a raw number.
 */
export function parseUtc(iso: string): Date {
  const normalized = /[zZ]$|[+-]\d{2}:\d{2}$/.test(iso) ? iso : `${iso}Z`;
  return new Date(normalized);
}

/** Renders a naive-UTC ISO timestamp as a relative time, e.g. "5m ago". */
export function fmtRelative(
  iso: string | null | undefined,
  now: Date = new Date(),
): string {
  if (iso === null || iso === undefined) return DASH;
  const then = parseUtc(iso);
  const diffMs = now.getTime() - then.getTime();
  const diffSec = Math.round(diffMs / 1000);
  if (diffSec < 60) return "just now";
  const diffMin = Math.round(diffSec / 60);
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHr = Math.round(diffMin / 60);
  if (diffHr < 24) return `${diffHr}h ago`;
  const diffDay = Math.round(diffHr / 24);
  return `${diffDay}d ago`;
}

/**
 * Derives up to two initials from a display name or an email address. Callers
 * pass whichever they have — `user_name` when present, else the raw email
 * (per the "display user_name when present, else the email local-part"
 * convention); when given a full email this strips the `@domain` first.
 */
export function initials(nameOrEmail: Nullish<string>): string {
  const raw = (nameOrEmail ?? "").trim();
  if (!raw) return "";
  const source = raw.includes("@") ? raw.split("@")[0]! : raw;
  const parts = source.split(/[\s._-]+/).filter(Boolean);
  if (parts.length === 0) return "";
  if (parts.length === 1) return parts[0]!.slice(0, 1).toUpperCase();
  return `${parts[0]!.slice(0, 1)}${parts[1]!.slice(0, 1)}`.toUpperCase();
}

/** Deterministically hashes an email to a hue in [0, 360) for avatar colors. */
export function hueFromEmail(email: string): number {
  let hash = 0;
  for (let i = 0; i < email.length; i++) {
    hash = (hash * 31 + email.charCodeAt(i)) | 0;
  }
  return Math.abs(hash) % 360;
}

/** `YYYY-MM` -> "September 2026". Naive-UTC: parsed and rendered in UTC so
 *  the month never shifts under a non-UTC local timezone. */
export function fmtMonthYear(month: string): string {
  const [year, mon] = month.split("-").map(Number);
  return new Date(Date.UTC(year!, mon! - 1, 1)).toLocaleString("en-US", {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  });
}

/** `YYYY-MM` -> "Sep" (short month name), for the "Active in {Mon}" tile label. */
export function fmtMonthShort(month: string): string {
  const [year, mon] = month.split("-").map(Number);
  return new Date(Date.UTC(year!, mon! - 1, 1)).toLocaleString("en-US", {
    month: "short",
    timeZone: "UTC",
  });
}

/** `YYYY-MM-DD` -> "Sep 30". A bare date has no zone: read and rendered as UTC. */
export function fmtUtcDate(isoDate: string): string {
  return new Date(`${isoDate.slice(0, 10)}T00:00:00Z`).toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  });
}

/** Naive-UTC ISO timestamp -> "Sep 30, 04:00" (24-hour, rendered in UTC). The
 *  caller says "UTC"; the zone is not repeated here. */
export function fmtUtcDateTime(iso: string): string {
  return parseUtc(iso).toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
    timeZone: "UTC",
  });
}
