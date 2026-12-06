"use client";

import type { ReactNode } from "react";
import { Tilt } from "@/components/motion-primitives/tilt";
import { useFinePointer } from "@/lib/use-fine-pointer";

/** Gentle pointer tilt (Motion-Primitives Tilt) on fine pointers only; static on touch and reduced motion. */
export function ArtworkTilt({ children }: { children: ReactNode }) {
  const fine = useFinePointer();
  if (!fine) return <>{children}</>;
  return (
    <Tilt rotationFactor={4} isRevese springOptions={{ stiffness: 200, damping: 26 }}>
      {children}
    </Tilt>
  );
}
