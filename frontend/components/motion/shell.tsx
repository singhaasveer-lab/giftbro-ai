"use client";

import { MotionConfig, motion, useReducedMotion } from "motion/react";
import type { ReactNode } from "react";
import { TextShimmer } from "@/components/motion-primitives/text-shimmer";

/** Global provider: honours the OS reduced-motion setting for every Motion component. */
export function MotionProvider({ children }: { children: ReactNode }) {
  return <MotionConfig reducedMotion="user">{children}</MotionConfig>;
}

/** Enter-only page transition (used from app/template.tsx, which remounts per navigation).
 *  Exit animations are intentionally omitted: the Next.js App Router unmounts the old page
 *  immediately, and the available workarounds rely on private router internals. */
export function PageTransition({ children }: { children: ReactNode }) {
  return (
    // CSS only (globals.css): the page is visible in the server's HTML, and moves in only when motion is allowed
    <main id="main" className="gb-page-enter flex-1">
      {children}
    </main>
  );
}

/** LoadingAnimation: transform/opacity only; static under reduced motion. */
export function LoadingAnimation({ label = "Loading" }: { label?: string }) {
  const reduce = useReducedMotion();
  return (
    <div role="status" className="flex items-center gap-3 text-sm text-on-surface-variant">
      <motion.span
        aria-hidden
        className="block h-5 w-5 rounded-full border-2 border-primary-container/25 border-t-primary-container"
        animate={reduce ? undefined : { rotate: 360 }}
        transition={{ duration: 0.9, repeat: Infinity, ease: "linear" }}
      />
      {reduce ? (
        label
      ) : (
        <TextShimmer
          duration={1.8}
          className="[--base-color:#6e6675] [--base-gradient-color:#2d1b2d]"
        >
          {label}
        </TextShimmer>
      )}
    </div>
  );
}
