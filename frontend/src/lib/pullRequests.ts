import { fmtUtcDate } from "./format";

/** Display label for a PR: its title, or `#<number>` when `gh` couldn't supply one. */
export function prLabel(row: { title: string; number: number }): string {
  return row.title || `#${row.number}`;
}

export const PR_TRACKING_NOT_STARTED =
  "PR tracking hasn't started yet. PRs appear here once the Claude Code hook is on people's machines.";

/** Empty-state copy for a PR list: tracking not started vs. a range with no PRs. */
export function prEmptyLabel(trackingSince: string | null): string {
  if (trackingSince === null) return PR_TRACKING_NOT_STARTED;
  return `No PRs Claude opened in this range. PR tracking started ${fmtUtcDate(trackingSince)}.`;
}
