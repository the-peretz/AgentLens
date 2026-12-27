import { useEffect, useState } from "react";

/**
 * Reads the design-token CSS variables (`src/styles/tokens.css`) so Recharts
 * primitives follow the active theme (dark by default, `light` via
 * `data-theme="light"` on `<html>`) without ever hard-coding a hex value in a
 * chart component.
 *
 * Re-theming: `lib/theme.ts`'s `setTheme`/`ThemeToggle` flips
 * `document.documentElement.dataset.theme` but doesn't re-render React (it's
 * a plain DOM mutation, not state) — so a naive "read CSS vars once" hook
 * would leave charts showing stale dark-mode colors after a toggle to light.
 * `useChartTheme` observes that attribute via `MutationObserver` and
 * re-reads + re-renders whenever it changes, rather than requiring
 * `lib/theme.ts` to emit a custom event (simpler: one observer here, zero
 * coupling back into the theme module).
 */

/**
 * Dark-theme copies of the design tokens, used only when `tokens.css` is not
 * resolvable (SSR/no-document, or an empty custom property).
 *
 * Exported so `styles/__tests__/tokens.a11y.test.ts` can assert these stay in
 * sync with `tokens.css`: `faint` feeds axis tick TEXT, so a stale copy here
 * would emit sub-AA label text in exactly the one place the CSS-only contrast
 * test cannot see.
 */
export const FALLBACKS = {
  c1: "#4cc3dd",
  c2: "#8b8ef6",
  c3: "#e8a15c",
  c4: "#56b98a",
  c5: "#d97fb0",
  c6: "#b9c25c",
  hair: "#222839",
  hair2: "#2e3549",
  faint: "#7a839d",
  panel: "#12151d",
  text: "#e6e9f0",
  green: "#46c07f",
  red: "#e5605a",
  amber: "#d9a83c",
} as const;

/** The 6-hue categorical chart palette, in order (`--c1`..`--c6`). */
export const CHART_PALETTE_VARS = [
  "--c1",
  "--c2",
  "--c3",
  "--c4",
  "--c5",
  "--c6",
] as const;

function readVar(name: string, fallback: string): string {
  if (typeof document === "undefined") return fallback;
  const value = getComputedStyle(document.documentElement)
    .getPropertyValue(name)
    .trim();
  return value || fallback;
}

/** Returns the current 6-hue categorical palette as CSS color strings. */
export function chartPalette(): string[] {
  return [
    readVar("--c1", FALLBACKS.c1),
    readVar("--c2", FALLBACKS.c2),
    readVar("--c3", FALLBACKS.c3),
    readVar("--c4", FALLBACKS.c4),
    readVar("--c5", FALLBACKS.c5),
    readVar("--c6", FALLBACKS.c6),
  ];
}

/** Picks a palette color by index, wrapping around for >6 series. */
export function chartColor(index: number): string {
  const palette = chartPalette();
  return palette[index % palette.length]!;
}

export interface ChartTheme {
  palette: string[];
  grid: string;
  gridStrong: string;
  axis: string;
  tooltipBg: string;
  tooltipBorder: string;
  tooltipText: string;
  green: string;
  red: string;
  amber: string;
}

function readChartTheme(): ChartTheme {
  return {
    palette: chartPalette(),
    grid: readVar("--hair", FALLBACKS.hair),
    gridStrong: readVar("--hair2", FALLBACKS.hair2),
    axis: readVar("--faint", FALLBACKS.faint),
    tooltipBg: readVar("--panel", FALLBACKS.panel),
    tooltipBorder: readVar("--hair", FALLBACKS.hair),
    tooltipText: readVar("--text", FALLBACKS.text),
    green: readVar("--green", FALLBACKS.green),
    red: readVar("--red", FALLBACKS.red),
    amber: readVar("--amber", FALLBACKS.amber),
  };
}

/**
 * Snapshot of every theme-derived value a chart needs. Re-reads and
 * re-renders when `<html data-theme>` changes (see module docblock) so
 * charts follow a live theme toggle, not just their initial mount theme.
 */
export function useChartTheme(): ChartTheme {
  const [theme, setTheme] = useState<ChartTheme>(() => readChartTheme());

  useEffect(() => {
    if (
      typeof document === "undefined" ||
      typeof MutationObserver === "undefined"
    )
      return;
    const observer = new MutationObserver(() => setTheme(readChartTheme()));
    observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["data-theme"],
    });
    return () => observer.disconnect();
  }, []);

  return theme;
}

/** Shared Recharts `<Tooltip contentStyle/labelStyle/itemStyle>` matching the mockups' compact card. */
export function tooltipStyle(theme: ChartTheme) {
  return {
    contentStyle: {
      background: theme.tooltipBg,
      border: `1px solid ${theme.tooltipBorder}`,
      borderRadius: 8,
      fontSize: 12,
      padding: "6px 10px",
      color: theme.tooltipText,
      boxShadow: "none",
    },
    labelStyle: {
      color: theme.axis,
      fontSize: 11,
      marginBottom: 2,
    },
    itemStyle: {
      color: theme.tooltipText,
      padding: 0,
    },
  };
}
