"use client";

import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { useEffect, useRef, type CSSProperties, type ElementType, type ReactNode } from "react";
import { cn } from "@/lib/utils";
import { gb, gbTransition } from "@/lib/motion-tokens";

/**
 * Motion wrappers for GiftBro 2.0, built on Motion for React + Motion-Primitives.
 *
 * ENTRANCE ANIMATIONS OF SERVER-RENDERED TEXT (Rise, KineticHeading, RevealWords) are plain CSS and follow one rule: the server and the
 * browser render the SAME markup, the content is visible by default, and motion is added only inside `prefers-reduced-motion:
 * no-preference` (globals.css). So nothing depends on JavaScript to become readable, and there is nothing for hydration to disagree
 * about. Never choose server-rendered props or styles from `useReducedMotion()`: the server cannot know the preference.
 */

/** Section/element entrance when scrolled into view. Content that is on screen at load, or that never gets JavaScript, is simply shown. */
export function Rise({
  children,
  delay = 0,
  as = "div",
  className,
}: {
  children: ReactNode;
  delay?: number;
  as?: ElementType;
  className?: string;
}) {
  const inner = useRef<HTMLDivElement>(null);
  const Tag = as;
  useEffect(() => {
    const el = inner.current;
    const still = window.matchMedia("(prefers-reduced-motion: reduce)");
    // only what is still below the screen may wait for its entrance: nothing a person can already see is ever hidden
    if (!el || still.matches || !("IntersectionObserver" in window) || el.getBoundingClientRect().top < window.innerHeight) return;
    el.dataset.rise = "waiting";
    const seen = new IntersectionObserver(
      ([entry]) => {
        if (!entry.isIntersecting) return;
        el.dataset.rise = "shown";
        seen.disconnect();
      },
      { threshold: 0.15 },
    );
    seen.observe(el);
    const settle = () => {
      if (!still.matches) return;
      seen.disconnect();
      delete el.dataset.rise; // motion was switched off while the page was open: show it, and keep it shown
    };
    still.addEventListener("change", settle);
    return () => {
      seen.disconnect();
      still.removeEventListener("change", settle);
      delete el.dataset.rise;
    };
  }, []);
  return (
    <Tag className={className}>
      <div ref={inner} style={{ "--gb-delay": `${delay}s` } as CSSProperties}>
        {children}
      </div>
    </Tag>
  );
}

/**
 * Text that rises and sharpens word by word. Screen readers get the sentence once; the animated words are hidden from them. Without
 * motion (or without CSS animations at all) it is ordinary visible text.
 */
export function RevealWords({
  text,
  as: Tag = "p",
  className,
  delay = 0,
  step = gb.stagger.word,
  duration = gb.duration.complex,
  per = "word",
}: {
  text: string;
  as?: "p" | "span";
  className?: string;
  /** Seconds before the first word starts, and between words. */
  delay?: number;
  step?: number;
  duration?: number;
  per?: "word" | "char";
}) {
  const pieces = per === "char" ? [...text] : text.split(/(\s+)/);
  return (
    <Tag className={className}>
      <span className="sr-only">{text}</span>
      {pieces.map((piece, i) => (
        <span
          key={`${i}-${piece}`}
          aria-hidden="true"
          data-word=""
          className="gb-word inline-block whitespace-pre"
          style={{ animationDelay: `${(delay + i * step).toFixed(3)}s`, animationDuration: `${duration}s` }}
        >
          {piece}
        </span>
      ))}
    </Tag>
  );
}

/** Staggered list container + item. */
export function Stagger({ children, className, gap = gb.stagger.item }: { children: ReactNode; className?: string; gap?: number }) {
  return (
    <motion.div
      className={className}
      initial="hidden"
      animate="visible"
      variants={{ hidden: {}, visible: { transition: { staggerChildren: gap } } }}
    >
      {children}
    </motion.div>
  );
}
export function StaggerItem({ children, className }: { children: ReactNode; className?: string }) {
  const reduce = useReducedMotion();
  return (
    <motion.div
      className={className}
      variants={{
        hidden: reduce ? { opacity: 0 } : { opacity: 0, y: 20 },
        visible: { opacity: 1, y: 0, transition: reduce ? { duration: gb.duration.micro } : gbTransition.complex },
      }}
    >
      {children}
    </motion.div>
  );
}

export type KineticLine = { text: string; className?: string };

/**
 * Kinetic typography for important headings: each line rises and sharpens word by word, lines staggered 120ms. Static when motion is
 * reduced (a CSS decision: the markup never changes).
 */
export function KineticHeading({
  lines,
  as: Tag = "h1",
  className,
  delay = 0,
  per = "word",
}: {
  lines: KineticLine[];
  as?: "h1" | "h2" | "h3";
  className?: string;
  delay?: number;
  per?: "word" | "char";
}) {
  return (
    <Tag className={className}>
      {lines.map((l, i) => (
        <RevealWords
          key={i}
          as="span"
          text={l.text}
          per={per}
          delay={delay + i * gb.stagger.line}
          step={per === "char" ? 0.03 : 0.042}
          duration={0.9}
          className={cn("block", l.className)}
        />
      ))}
    </Tag>
  );
}

/**
 * Price ticker. Shows ONLY the value it is given (the real backend price). When the value changes
 * (e.g. a refreshed offer), the characters that differ roll in from below; on first appearance the digits
 * rise in one by one. No count-up from zero: no intermediate number is ever shown, so nothing
 * that is not a real price can be read.
 */
export function PriceTicker({ value, className, label }: { value: string; className?: string; label?: string }) {
  const reduce = useReducedMotion();
  if (reduce) {
    return (
      <span className={cn("tnum", className)}>
        {value}
      </span>
    );
  }
  const chars = [...value];
  return (
    <span className={cn("tnum", className)} aria-label={label ?? value} role="img" data-price-ticker={value}>
      <AnimatePresence mode="popLayout" initial>
        {chars.map((ch, i) => (
          <motion.span
            key={`${i}-${ch}`}
            aria-hidden
            className="inline-block whitespace-pre"
            initial={{ opacity: 0, y: "0.5em", filter: "blur(4px)" }}
            animate={{ opacity: 1, y: 0, filter: "blur(0px)", transition: { ...gbTransition.complex, delay: i * 0.03 } }}
            exit={{ opacity: 0, y: "-0.5em", transition: gbTransition.micro }}
          >
            {ch}
          </motion.span>
        ))}
      </AnimatePresence>
    </span>
  );
}
