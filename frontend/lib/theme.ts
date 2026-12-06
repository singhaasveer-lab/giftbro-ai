"use client";

import { useSyncExternalStore } from "react";
import { THEME_KEY, THEME_CHANGING_CLASS, type ResolvedTheme, type ThemePreference } from "./theme-boot";

/**
 * The site theme. The preference ("light", "dark" or "system") is the ONLY thing kept in browser storage for it, and only once the person
 * chooses one. What is actually shown is `data-theme` on <html>, which every colour token in globals.css follows.
 * The first paint is handled before React by the inline script in lib/theme-boot.ts.
 */
const listeners = new Set<() => void>();
let memory: ThemePreference | null = null; // used when storage is blocked: the choice then lasts for this visit

const isPreference = (v: unknown): v is ThemePreference => v === "light" || v === "dark" || v === "system";
const darkQuery = () => window.matchMedia("(prefers-color-scheme: dark)");

export function getPreference(): ThemePreference {
  if (memory) return memory;
  try {
    const v = window.localStorage.getItem(THEME_KEY);
    return isPreference(v) ? v : "system";
  } catch {
    return "system";
  }
}
export const resolveTheme = (p: ThemePreference): ResolvedTheme => (p === "system" ? (darkQuery().matches ? "dark" : "light") : p);

function apply(theme: ResolvedTheme, animate: boolean) {
  const root = document.documentElement;
  if (root.dataset.theme === theme) return;
  if (animate) {
    root.classList.add(THEME_CHANGING_CLASS); // colours glide for a moment; reduced motion makes this instant (globals.css)
    window.setTimeout(() => root.classList.remove(THEME_CHANGING_CLASS), 450);
  }
  root.dataset.theme = theme;
  root.style.colorScheme = theme;
}

export function setPreference(p: ThemePreference) {
  try {
    window.localStorage.setItem(THEME_KEY, p);
    memory = null;
  } catch {
    memory = p;
  }
  apply(resolveTheme(p), true);
  listeners.forEach((l) => l());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  const query = darkQuery();
  const follow = () => {
    apply(resolveTheme(getPreference()), true);
    listener();
  };
  const other = (e: StorageEvent) => {
    if (e.key === THEME_KEY || e.key === null) follow(); // changed in another tab
  };
  query.addEventListener("change", follow); // "System" follows the device while the page is open
  window.addEventListener("storage", other);
  follow();
  return () => {
    listeners.delete(listener);
    query.removeEventListener("change", follow);
    window.removeEventListener("storage", other);
  };
}

/** `null` while the server renders and during hydration, so server and browser markup always agree. */
export function useTheme(): { preference: ThemePreference | null; resolved: ResolvedTheme | null } {
  const snapshot = useSyncExternalStore(
    subscribe,
    () => `${getPreference()}:${resolveTheme(getPreference())}`,
    () => "",
  );
  if (!snapshot) return { preference: null, resolved: null };
  const [preference, resolved] = snapshot.split(":") as [ThemePreference, ResolvedTheme];
  return { preference, resolved };
}
