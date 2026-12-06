"use client";

import { ArrowUp } from "lucide-react";
import { useReducedMotion } from "motion/react";
import { GbButton } from "@/components/gb";

/**
 * A call to action that leads back to the homepage's single conversation starter instead of
 * rendering a second one: it scrolls to `#start-conversation` and focuses its input.
 */
export function StartAgain({ children }: { children: React.ReactNode }) {
  const reduce = useReducedMotion();
  return (
    <GbButton
      variant="ai"
      size="lg"
      className="mt-10 max-w-full whitespace-normal"
      onClick={() => {
        const form = document.getElementById("start-conversation");
        form?.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "center" });
        document.getElementById("home-prompt")?.focus({ preventScroll: true });
      }}
    >
      {children} <ArrowUp size={18} aria-hidden />
    </GbButton>
  );
}
