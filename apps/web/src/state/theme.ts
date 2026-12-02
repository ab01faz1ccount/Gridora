// Light/dark theme of the interface chrome. The choice is remembered (guarded, see prefs.ts) and
// applied as data-theme on <html>; the sheet area keeps its own light tokens (see brand.css).
import { create } from "zustand";
import { readFlag, writeFlag } from "./prefs";

export type Theme = "dark" | "light";

/** Duration of the colour cross-fade, shared with the toggle icon so both move at one pace. */
export const THEME_MS = 520;

export function applyTheme(theme: Theme, animate = false): void {
  const root = document.documentElement;
  root.dataset.theme = theme;
  if (animate) {
    root.classList.add("theme-anim");
    window.setTimeout(() => root.classList.remove("theme-anim"), THEME_MS + 80);
  }
}

interface ThemeState {
  theme: Theme;
  toggle: () => void;
}

export const useTheme = create<ThemeState>((set, get) => ({
  theme: readFlag("dark") ? "dark" : "light", // white is the default
  toggle: () => {
    const next: Theme = get().theme === "dark" ? "light" : "dark";
    set({ theme: next });
    writeFlag("dark", next === "dark");
    applyTheme(next, true);
  },
}));

/** Called once at start-up so the first paint already has the remembered theme. */
export function initTheme(): void {
  applyTheme(useTheme.getState().theme);
}
