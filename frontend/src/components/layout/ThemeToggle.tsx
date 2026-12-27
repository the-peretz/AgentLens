import { useState } from "react";
import { Moon, Sun } from "lucide-react";
import { getTheme, setTheme } from "../../lib/theme";

/** Icon-button that flips between dark/light theme, persisting via lib/theme.ts. */
export function ThemeToggle() {
  const [theme, setThemeState] = useState(() => getTheme());

  function toggle() {
    const next = theme === "dark" ? "light" : "dark";
    setTheme(next);
    setThemeState(next);
  }

  return (
    <button
      type="button"
      onClick={toggle}
      aria-label={
        theme === "dark" ? "Switch to light theme" : "Switch to dark theme"
      }
      className="flex h-[26px] w-[26px] flex-none items-center justify-center rounded-[7px] border border-hairline text-muted hover:text-primary"
    >
      {theme === "dark" ? (
        <Sun size={14} strokeWidth={1.6} />
      ) : (
        <Moon size={14} strokeWidth={1.6} />
      )}
    </button>
  );
}
