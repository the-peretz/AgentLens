import type { ChartTheme } from "./charts/chartTheme";

/**
 * Fixed display order so bars are visually comparable between table rows.
 * Exported so other model-family visualizations (e.g. UserDetail's
 * "Models over time" stacked area chart) can stack/color series in the same
 * order as this bar, rather than maintaining a second copy that could drift.
 */
export const FAMILY_ORDER = [
  "opus",
  "sonnet",
  "haiku",
  "fable",
  "unknown",
] as const;


export function familyColors(theme: ChartTheme): Record<string, string> {
  return {
    opus: theme.palette[0]!,
    sonnet: theme.palette[1]!,
    haiku: theme.palette[2]!,
    fable: theme.palette[3]!,
    unknown: theme.axis,
  };
}
