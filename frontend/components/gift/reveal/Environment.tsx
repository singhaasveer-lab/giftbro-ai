"use client";

/* eslint-disable @next/next/no-img-element -- local decorative SVG artwork from /public/reveal */
import { GRAIN } from "./parts";

/**
 * The reveal's room: a warm cream environment with a soft spotlight, delicate paper grain, a gentle
 * vignette and two large, faint paper forms. Gradients and local artwork only. No lines, grids or borders.
 */
export function Environment() {
  return (
    <div aria-hidden className="pointer-events-none absolute inset-0 overflow-hidden" data-testid="reveal-environment">
      <div className="absolute inset-0" style={{ background: "radial-gradient(ellipse 70% 55% at 50% 46%, rgba(255,251,242,0.95) 0%, rgba(255,251,242,0.55) 38%, rgba(242,235,221,0) 70%)" }} />
      <div className="absolute inset-0" style={{ background: "radial-gradient(ellipse 120% 90% at 50% 50%, rgba(242,235,221,0) 55%, rgba(89,38,56,0.09) 100%)" }} />
      <img src="/reveal/petal-sage.svg" alt="" draggable={false} className="absolute select-none" style={{ left: "-6vmin", bottom: "-10vmin", width: "46vmin", opacity: 0.32, transform: "rotate(28deg)" }} />
      <img src="/reveal/petal-powder.svg" alt="" draggable={false} className="absolute select-none" style={{ right: "-7vmin", top: "-8vmin", width: "42vmin", opacity: 0.38, transform: "rotate(-142deg)" }} />
      <div className="absolute inset-0" style={{ backgroundImage: GRAIN, backgroundSize: "220px 220px", opacity: 0.4 }} />
    </div>
  );
}
