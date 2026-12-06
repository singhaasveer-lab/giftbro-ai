"use client";

import { cn } from "@/lib/utils";
import { Sculpture, SCULPTURE_LABEL, type SculptureState } from "./Sculpture";

/**
 * Loading states. No spinners, no generic skeletons: waiting is shown by the sculpture
 * (thinking / searching) with a plain status line, or by banded placeholders that match the final layout.
 */
export function SculptureStatus({
  state = "thinking",
  text,
  className,
  size = "h-14 w-14",
}: {
  state?: SculptureState;
  text?: string;
  className?: string;
  size?: string;
}) {
  return (
    <div role="status" aria-live="polite" className={cn("flex items-center gap-3 text-[0.9375rem] text-ink", className)}>
      <Sculpture state={state} decorative className={cn("shrink-0", size)} />
      <span>{text ?? SCULPTURE_LABEL[state]}</span>
    </div>
  );
}

/** Banded placeholders for rows that are about to be filled with real retailer data. */
export function BandSkeleton({ rows = 3, className }: { rows?: number; className?: string }) {
  return (
    <div className={cn("space-y-2", className)} role="status" aria-label="Loading">
      {Array.from({ length: rows }, (_, i) => (
        <div
          key={i}
          className="h-14 animate-[gb-pulse_1.6s_ease-in-out_infinite] rounded-plane bg-powder-wash motion-reduce:animate-none"
          style={{ animationDelay: `${i * 140}ms` }}
        />
      ))}
    </div>
  );
}
