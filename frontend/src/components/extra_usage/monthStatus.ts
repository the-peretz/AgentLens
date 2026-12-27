import type { ExtraUsageMonthsResponse } from "../../api/types";

type MonthRow = ExtraUsageMonthsResponse["months"][number];

/** Suffix for a month in the picker and chips. A closed month with any
 *  incomplete team is read from an export taken on its last day, which
 *  claude.ai's lag leaves short. */
export function monthSuffix(m: MonthRow): string {
  if (m.is_partial) return " (so far)";
  return m.teams.some((t) => !t.complete) ? " (provisional)" : "";
}
