import { useCallback, useState } from "react";

export type Theme = "light" | "dark";
export const THEME_KEY = "bt.theme";

/** The saved theme, else the device's (AC-21). */
export function pickTheme(saved: string | null, prefersDark: boolean): Theme {
  if (saved === "light" || saved === "dark") return saved;
  return prefersDark ? "dark" : "light";
}

/** The theme is the `dark` class on `<html>`; the chart reads its colours from it (AC-54). */
export function applyTheme(theme: Theme): void {
  document.documentElement.classList.toggle("dark", theme === "dark");
}

/** Applies the saved or device theme once, before the first render. */
export function initTheme(): void {
  let saved: string | null = null;
  try {
    saved = localStorage.getItem(THEME_KEY);
  } catch {
    // Storage is blocked: the choice is not kept.
  }
  applyTheme(
    pickTheme(saved, window.matchMedia?.("(prefers-color-scheme: dark)").matches ?? false),
  );
}

export function useTheme() {
  const [theme, setTheme] = useState<Theme>(() =>
    document.documentElement.classList.contains("dark") ? "dark" : "light",
  );
  const toggle = useCallback(() => {
    const next: Theme = theme === "dark" ? "light" : "dark";
    applyTheme(next);
    setTheme(next);
    try {
      localStorage.setItem(THEME_KEY, next);
    } catch {
      // Storage is blocked: the choice is not kept.
    }
  }, [theme]);
  return [theme, toggle] as const;
}
