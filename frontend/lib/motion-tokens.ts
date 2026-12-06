/**
 * Central motion tokens. Every animated component imports from here so timing, easing,
 * springs and variants are defined exactly once.
 *
 * Values follow the Stitch motion specification
 * (design-reference/.../giftbro_ai_signature_gift_reveal_motion_experience):
 *   micro     150ms  ease-out                      hover lifts, toggles, tooltips
 *   standard  300ms  cubic-bezier(0.22, 1, 0.36, 1)  modals, drawers
 *   complex   750ms  cubic-bezier(0.16, 1, 0.3, 1)   card cascades, 3D tilt
 *   ritual    2400ms staggered                    gift reveal
 *   spring    stiffness 180, damping 24, mass 1
 *
 * Rule: animate transform + opacity only (layout animation is opt-in via `layout`).
 * Reduced motion is applied globally through <MotionConfig reducedMotion="user">.
 */
import type { Transition, Variants } from "motion/react";

type Bezier = [number, number, number, number];

export const duration = {
  micro: 0.15,
  standard: 0.3,
  complex: 0.75,
  ritual: 2.4,
} as const;

export const delay = {
  stagger: 0.06,
  section: 0.1,
} as const;

export const ease = {
  micro: "easeOut" as const,
  standard: [0.22, 1, 0.36, 1] as Bezier,
  complex: [0.16, 1, 0.3, 1] as Bezier,
  exit: [0.4, 0, 1, 1] as Bezier,
};

/** Stitch spring: stiffness 180, damping 24, mass 1 ("controlled snap, zero jitter"). */
export const spring = {
  stitch: { type: "spring", stiffness: 180, damping: 24, mass: 1 } as Transition,
  snappy: { type: "spring", stiffness: 420, damping: 34 } as Transition,
  press: { type: "spring", stiffness: 600, damping: 30 } as Transition,
};

/** Raw spring options for useSpring (no `type`). */
export const springOptions = {
  stitch: { stiffness: 180, damping: 24, mass: 1 },
  tilt: { stiffness: 200, damping: 20 },
  magnet: { stiffness: 180, damping: 16, mass: 0.4 },
};

export const transition = {
  micro: { duration: duration.micro, ease: ease.micro } as Transition,
  enter: { duration: duration.standard, ease: ease.standard } as Transition,
  cascade: { duration: duration.complex, ease: ease.complex } as Transition,
  exit: { duration: duration.micro, ease: ease.exit } as Transition,
};

/** Interaction geometry from the Stitch playground. */
export const interaction = {
  tilt: { card: 8, hero: 14, scale: 1.04, perspective: 600 }, // hero = spec maximum
  magnetic: { factor: 0.35, clamp: 18 },
};

export const variants = {
  fade: {
    hidden: { opacity: 0 },
    visible: { opacity: 1, transition: transition.enter },
    exit: { opacity: 0, transition: transition.exit },
  } satisfies Variants,
  fadeUp: {
    hidden: { opacity: 0, y: 16 },
    visible: { opacity: 1, y: 0, transition: transition.enter },
    exit: { opacity: 0, y: 8, transition: transition.exit },
  } satisfies Variants,
  cascadeItem: {
    hidden: { opacity: 0, y: 24 },
    visible: { opacity: 1, y: 0, transition: transition.cascade },
  } satisfies Variants,
  scaleIn: {
    hidden: { opacity: 0, scale: 0.96 },
    visible: { opacity: 1, scale: 1, transition: spring.stitch },
    exit: { opacity: 0, scale: 0.98, transition: transition.exit },
  } satisfies Variants,
  stagger: {
    hidden: {},
    visible: { transition: { staggerChildren: delay.stagger, delayChildren: delay.section } },
  } satisfies Variants,
};

export const hover = {
  lift: { y: -4, transition: spring.snappy },
  scale: { scale: 1.02, transition: spring.snappy },
};

export const tap = {
  press: { scale: 0.97, transition: spring.press },
};

export const viewport = { once: true, margin: "-80px" } as const;

/**
 * GiftBro 2.0 motion tokens (DESIGN.md section 7). New components import ONLY from `gb`.
 * The legacy tokens above stay until the old screens are migrated (removal register section 1).
 */
export const gb = {
  duration: { micro: 0.14, standard: 0.28, complex: 0.6, cinematic: 1.8 },
  ease: [0.16, 1, 0.3, 1] as Bezier,
  spring: { type: "spring", stiffness: 220, damping: 26, mass: 0.9 } as Transition,
  stagger: { line: 0.12, word: 0.04, char: 0.025, item: 0.07 },
} as const;

export const gbTransition = {
  micro: { duration: gb.duration.micro, ease: gb.ease } as Transition,
  standard: { duration: gb.duration.standard, ease: gb.ease } as Transition,
  complex: { duration: gb.duration.complex, ease: gb.ease } as Transition,
  cinematic: { duration: gb.duration.cinematic, ease: gb.ease } as Transition,
};
