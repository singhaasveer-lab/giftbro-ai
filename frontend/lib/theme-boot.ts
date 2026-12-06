/** Shared by the server layout and the browser theme code (so no "use client" here). */
export type ThemePreference = "light" | "dark" | "system";
export type ResolvedTheme = "light" | "dark";
export const THEME_KEY = "giftbro-theme";
export const THEME_CHANGING_CLASS = "theme-changing";

/**
 * Runs in <head> before anything is painted, so the page never flashes the wrong theme. It is a fixed string (nothing from a request or a
 * person goes into it) and carries the request's CSP nonce. Blocked storage or an unknown value means "follow the device".
 */
export const THEME_BOOT_SCRIPT = `(function(){var p=null;try{p=window.localStorage.getItem("${THEME_KEY}")}catch(e){}var d=p==="dark"||(p!=="light"&&window.matchMedia("(prefers-color-scheme: dark)").matches);var r=document.documentElement;r.setAttribute("data-theme",d?"dark":"light");r.style.colorScheme=d?"dark":"light"})();`;
