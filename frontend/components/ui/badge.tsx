import type { HTMLAttributes } from "react";
import { cn } from "@/lib/utils";

type Tone = "soft" | "gold" | "plum" | "preview";

/** Small status label. `gold` = champagne on plum (on-dark decorative use, 7.7:1). */
export function Badge({
  tone = "soft",
  className,
  ...props
}: HTMLAttributes<HTMLSpanElement> & { tone?: Tone }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-label-sm uppercase",
        tone === "soft" && "bg-lavender text-muted-gray",
        tone === "gold" && "bg-primary-container text-champagne",
        tone === "plum" && "bg-primary-container text-ivory",
        tone === "preview" && "bg-tertiary-fixed text-on-tertiary-fixed",
        className,
      )}
      {...props}
    />
  );
}
