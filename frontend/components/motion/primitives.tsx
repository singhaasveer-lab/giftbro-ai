"use client";

import { motion, useInView, useMotionValue, animate, useReducedMotion, useTransform } from "motion/react";
import { useEffect, useRef, type ReactNode } from "react";
import { cn } from "@/lib/utils";
import { variants, viewport, transition, duration, delay as delayTokens } from "@/lib/motion-tokens";
import { InView } from "@/components/motion-primitives/in-view";
import { TextEffect } from "@/components/motion-primitives/text-effect";

/* ------------------------------------------------------------------ */
/* FadeIn / SlideIn                                                    */
/* ------------------------------------------------------------------ */

type BaseProps = { children: ReactNode; className?: string; delay?: number };

export function FadeIn({ children, className, delay = 0, y = 12 }: BaseProps & { y?: number }) {
  return (
    <motion.div
      className={className}
      initial={{ opacity: 0, y }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ ...transition.enter, delay }}
    >
      {children}
    </motion.div>
  );
}

const offsets = {
  left: { x: -24, y: 0 },
  right: { x: 24, y: 0 },
  up: { x: 0, y: 24 },
  down: { x: 0, y: -24 },
} as const;

export function SlideIn({
  children,
  className,
  delay = 0,
  from = "left",
}: BaseProps & { from?: keyof typeof offsets }) {
  return (
    <motion.div
      className={className}
      initial={{ opacity: 0, ...offsets[from] }}
      animate={{ opacity: 1, x: 0, y: 0 }}
      transition={{ ...transition.enter, delay }}
    >
      {children}
    </motion.div>
  );
}

/* ------------------------------------------------------------------ */
/* StaggerContainer / StaggerItem                                      */
/* ------------------------------------------------------------------ */

export function StaggerContainer({
  children,
  className,
  inView = false,
  stagger = delayTokens.stagger,
}: {
  children: ReactNode;
  className?: string;
  inView?: boolean;
  stagger?: number;
}) {
  const container = {
    hidden: {},
    visible: { transition: { staggerChildren: stagger, delayChildren: delayTokens.section } },
  };
  return (
    <motion.div
      className={className}
      variants={container}
      initial="hidden"
      {...(inView ? { whileInView: "visible", viewport } : { animate: "visible" })}
    >
      {children}
    </motion.div>
  );
}

export function StaggerItem({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <motion.div className={className} variants={variants.fadeUp}>
      {children}
    </motion.div>
  );
}

/* ------------------------------------------------------------------ */
/* RevealOnScroll                                                      */
/* ------------------------------------------------------------------ */

export function RevealOnScroll({ children, className, delay = 0 }: BaseProps) {
  return (
    <InView
      once
      viewOptions={{ margin: "0px 0px -80px 0px" }}
      variants={{ hidden: { opacity: 0, y: 24 }, visible: { opacity: 1, y: 0 } }}
      transition={{ ...transition.cascade, delay }}
    >
      <div className={className}>{children}</div>
    </InView>
  );
}

/* ------------------------------------------------------------------ */
/* AnimatedCounter                                                     */
/* ------------------------------------------------------------------ */

export function AnimatedCounter({
  value,
  className,
  format = (n: number) => Math.round(n).toLocaleString("en-IN"),
}: {
  value: number;
  className?: string;
  format?: (n: number) => string;
}) {
  const ref = useRef<HTMLSpanElement>(null);
  const inView = useInView(ref, { once: true });
  const reduce = useReducedMotion();
  const mv = useMotionValue(0);
  const text = useTransform(mv, format);

  useEffect(() => {
    if (!inView) return;
    if (reduce) {
      mv.set(value);
      return;
    }
    const controls = animate(mv, value, { duration: duration.complex * 1.6, ease: "easeOut" });
    return () => controls.stop();
  }, [inView, value, reduce, mv]);

  // aria-label carries the final value so assistive tech never reads intermediate numbers
  return (
    <span ref={ref} className={cn("tabular-nums", className)} aria-label={format(value)} role="text">
      <motion.span aria-hidden>{text}</motion.span>
    </span>
  );
}

/* ------------------------------------------------------------------ */
/* TextReveal (hero headline)                                          */
/* ------------------------------------------------------------------ */

export function TextReveal({
  text,
  className,
  as = "h1",
}: {
  text: string;
  className?: string;
  as?: "h1" | "h2" | "p";
}) {
  // Motion-Primitives <TextEffect>; reduced motion is handled by <MotionConfig reducedMotion="user">
  // (transform/blur presets degrade to opacity) and the heading keeps a plain aria-label.
  return (
    <TextEffect as={as} per="word" preset="fade-in-blur" speedReveal={1.1} className={className}>
      {text}
    </TextEffect>
  );
}
