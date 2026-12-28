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
  try {
    localStorage.setItem(STORAGE_KEY, theme);
  } catch {
    // The current document can still use the selected theme.
  }
}

/**
 * Initializes theme on app start: reads localStorage, falls back to dark,
 * and applies it to the document. Safe to call once at startup.
 */
export function initTheme(): Theme {
  let stored = null;
  try {
    stored = localStorage.getItem(STORAGE_KEY);
  } catch {
    // Browser storage may be blocked.
  }
  const theme = isTheme(stored) ? stored : DEFAULT_THEME;
  document.documentElement.dataset.theme = theme;
  return theme;
}
