import { Noto_Serif_Display } from "next/font/google";

/**
 * Hero watermark face below 1024px. Noto Serif Display is a variable font with a real width axis (wdth 62.5 to 100) and
 * weights 100 to 900. next/font downloads it at build time and serves it from this site (no request to Google at runtime)
 * and generates a size-adjusted fallback so the swap causes no layout shift. At weight 700 and width 62.5% the word fits a
 * phone with no CSS transform. Weight is deliberately not passed: next/font takes the whole variable range.
 */
export const watermarkFont = Noto_Serif_Display({ subsets: ["latin"], axes: ["wdth"], variable: "--font-noto-display", display: "swap" });
