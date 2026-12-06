"use client";

import { motion, useReducedMotion } from "motion/react";
import type { HTMLAttributes } from "react";
import { cn } from "@/lib/utils";
import { gb } from "@/lib/motion-tokens";

export type SurfaceTone = "cream" | "sage" | "burgundy-wash" | "powder-wash" | "powder" | "burgundy" | "ink";
type Radius = "plane" | "slab" | "pill";

const TONE: Record<SurfaceTone, string> = {
  cream: "bg-cream text-ink",
  sage: "bg-sage-wash text-ink",
  "burgundy-wash": "bg-burgundy-wash text-ink",
  "powder-wash": "bg-powder-wash text-ink",
  powder: "bg-powder text-ink",
  burgundy: "bg-burgundy text-cream",
  ink: "bg-ink text-cream",
};
const RADIUS: Record<Radius, string> = { plane: "rounded-plane", slab: "rounded-slab", pill: "rounded-full" };

/**
 * A tonal plane. Depth comes from the wash and a tinted shadow, never from a border.
 * `lift` makes it an interactive surface: on a fine pointer it rises 3px with a deeper shadow.
 */
export function Surface({
  tone = "sage",
  radius = "slab",
  shadow = true,
  lift = false,
  className,
  children,
  ...props
}: Omit<HTMLAttributes<HTMLDivElement>, "onDrag" | "onDragStart" | "onDragEnd" | "onAnimationStart"> & {
  tone?: SurfaceTone;
  radius?: Radius;
  shadow?: boolean;
  lift?: boolean;
}) {
  const reduce = useReducedMotion();
  const cls = cn(TONE[tone], RADIUS[radius], shadow && "shadow-soft", className);
  if (!lift) {
    return (
      <div className={cls} {...props}>
        {children}
      </div>
    );
  }
  return (
    <motion.div
      className={cn(cls, "transition-shadow duration-[280ms] ease-gb hover:shadow-rise")}
      whileHover={reduce ? undefined : { y: -3 }}
      transition={gb.spring}
      {...props}
    >
      {children}
    </motion.div>
  );
}
