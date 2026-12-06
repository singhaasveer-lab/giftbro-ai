"use client";

import { useEffect, useState } from "react";

/**
 * Whole seconds left until `until` (a Date.now()-style timestamp), ticking four times a second so it never drifts. Never below 0.
 * Mount it fresh for each deadline (give the component a `key`), so the first render is already correct.
 */
export function useCountdown(until: number | null): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (until === null) return;
    const id = setInterval(() => {
      const t = Date.now();
      setNow(t);
      if (t >= until) clearInterval(id);
    }, 250);
    return () => clearInterval(id);
  }, [until]);
  return until === null ? 0 : Math.max(0, Math.ceil((until - now) / 1000));
}
