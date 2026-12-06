import type { HTMLAttributes } from "react";
import { cn } from "@/lib/utils";

/** Recommendation-card surface: ivory, 2rem radius, champagne hairline, plum ambient shadow. */
export function Card({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn(
        "champagne-edge rounded-card bg-surface-container-lowest shadow-ambient",
        className,
      )}
      {...props}
    />
  );
}

/** Dark plum panel (private/curation spaces, reveal stage): champagne inner border. */
export function PlumPanel({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("plum-panel rounded-card shadow-lift", className)} {...props} />;
}
