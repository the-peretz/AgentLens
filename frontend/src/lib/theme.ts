export type Theme = "dark" | "light";

const STORAGE_KEY = "theme";
const DEFAULT_THEME: Theme = "dark";

function isTheme(value: string | null): value is Theme {
  return value === "dark" || value === "light";
}

/** Reads the theme currently applied to <html data-theme="...">, defaulting to dark. */
export function getTheme(): Theme {
  const current = document.documentElement.dataset.theme;
  return isTheme(current ?? null) ? (current as Theme) : DEFAULT_THEME;
}

/** Applies the theme to <html data-theme="..."> and persists it to localStorage. */
export function setTheme(theme: Theme): void {
  document.documentElement.dataset.theme = theme;
  localStorage.setItem(STORAGE_KEY, theme);
}

/**
 * Initializes theme on app start: reads localStorage, falls back to dark,
 * and applies it to the document. Safe to call once at startup.
 */
export function initTheme(): Theme {
  const stored = localStorage.getItem(STORAGE_KEY);
  const theme = isTheme(stored) ? stored : DEFAULT_THEME;
  document.documentElement.dataset.theme = theme;
  return theme;
}
