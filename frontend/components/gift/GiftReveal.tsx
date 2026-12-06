"use client";

import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { useEffect, useId, useRef, useState } from "react";
import { ArrowRight, RotateCcw, SkipForward } from "lucide-react";
import { GbButton } from "@/components/gb";
import type { Recommendation } from "@/lib/discovery-types";
import { makeBackgroundInert } from "@/lib/inert";
import { gb } from "@/lib/motion-tokens";
import { Environment } from "./reveal/Environment";
import { Package } from "./reveal/Package";
import { RevealCards } from "./reveal/RevealCards";

/**
 * When each stage begins, in ms after the reveal starts. Step 5 is the completed reveal: nothing
 * advances after it. The person decides when to continue ("EXPLORE MY GIFTS").
 *   0 wrapped gift appears · 1 ribbon and bow untie · 2 paper unfolds · 3 lid opens, sculpture rises ·
 *   4 recommendation tiles appear one after another · 5 completed
 */
const STEP_AT = [0, 2300, 5000, 7200, 9500, 11500];
const SETTLED = 5;
const HEADING = ["A gift for you", "Untying the ribbon", "Unfolding the wrapping", "Opening the box", "Here are your picks", "Your gifts are ready"];

/**
 * GiftReveal: signature animation 2, the Unfolding Gift Reveal.
 *
 * One coordinated composition: heading above, the 3D gift in the centre, the recommendations below and
 * the controls on their own row. It never advances by itself. Once complete it offers EXPLORE MY GIFTS
 * (continue to the results), Replay animation and Skip animation (jump to the completed state).
 * Escape closes the dialog at any time (it never skips, restarts or navigates, and no recommendation is removed); focus
 * returns to the element that opened it. While it is open everything behind it is inert.
 * The page behind is scroll-locked, so the reveal has at most one scrollbar (its own, and only when the
 * window is too short to fit it).
 *
 * It is driven by REAL data: `recommendations` are the backend's, and the parent only mounts it once a
 * non-empty result has been received (so one result set cannot start it twice). With no `recommendations`
 * it still plays the gift (the old flow passes `ready` while its request runs; the sequence waits for it).
 * Reduced motion: no gift or movement. The tiles fade in and the completed state shows at once.
 */
export function GiftReveal({
  active,
  ready,
  onDone,
  recommendations = [],
  demo = false,
}: {
  active: boolean;
  ready: boolean;
  onDone: () => void;
  recommendations?: Recommendation[];
  /** Visual-testing fixtures only: every tile and the stage are labelled DEMO DATA. Never set by the real app. */
  demo?: boolean;
}) {
  return <AnimatePresence>{active && <RevealStage key="reveal" ready={ready} onDone={onDone} recs={recommendations} demo={demo} />}</AnimatePresence>;
}

function RevealStage({ ready, onDone, recs, demo }: { ready: boolean; onDone: () => void; recs: Recommendation[]; demo: boolean }) {
  const reduce = !!useReducedMotion();
  const [step, setStep] = useState(0);
  const [run, setRun] = useState(0); // bumping this restarts the whole animation (Replay)
  const [snap, setSnap] = useState(false); // true after Skip: render the completed state without playing it
  const [closing, setClosing] = useState(false); // set the moment the dialog is dismissed: stops the timeline
  const closedRef = useRef(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const stageRef = useRef<HTMLDivElement>(null);
  const titleId = useId();
  const hintId = useId();
  const [u, setU] = useState(0); // gift size, from the space the layout leaves for it
  const doneRef = useRef(onDone);
  useEffect(() => {
    doneRef.current = onDone;
  });

  const settled = reduce ? ready : step >= SETTLED;
  const settledRef = useRef(settled);
  useEffect(() => {
    settledRef.current = settled;
  });

  const skip = () => {
    if (settledRef.current) return;
    setSnap(true);
    setRun((n) => n + 1);
    setStep(SETTLED);
  };
  const replay = () => {
    setSnap(false);
    setRun((n) => n + 1);
    setStep(0);
  };
  // One way out, used by EXPLORE MY GIFTS and by Escape: stop the animation, then let the parent dismiss the dialog.
  // It never navigates and never removes a recommendation (they live in the page behind the dialog).
  const close = () => {
    if (closedRef.current) return;
    closedRef.current = true;
    setClosing(true);
    doneRef.current();
  };
  const closeRef = useRef(close);
  useEffect(() => {
    closeRef.current = close;
  });
  const explore = close;

  // size the gift to the room it is given: the stage is ~1.9u wide and ~1.25u tall
  useEffect(() => {
    const el = stageRef.current;
    if (!el) return;
    const measure = () => setU(Math.round(Math.max(140, Math.min(el.clientHeight / 1.27, el.clientWidth / 1.55, 440))));
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  // one scrollbar only: lock the page behind the reveal while it is open
  useEffect(() => {
    const html = document.documentElement;
    const prev = html.style.overflow;
    html.style.overflow = "hidden";
    return () => {
      html.style.overflow = prev;
    };
  }, []);

  // timeline: starts once the data is ready, stops for good at the settled state
  useEffect(() => {
    if (!ready || reduce || snap || closing) return;
    const timers = STEP_AT.map((at, i) => setTimeout(() => setStep(i), at));
    return () => timers.forEach(clearTimeout);
  }, [ready, reduce, snap, run, closing]);

  // Modal behaviour: Escape closes; Tab stays inside; everything behind is inert; focus returns to the opener.
  useEffect(() => {
    const root = rootRef.current;
    const opener = document.activeElement as HTMLElement | null; // the element that opened the dialog
    const restoreBackground = root ? makeBackgroundInert(root) : () => {};
    const firstControl = () => root?.querySelector<HTMLElement>('[data-testid="skip-animation"]:not([disabled])') ?? root?.querySelector<HTMLElement>("button:not([disabled])") ?? null;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !e.isComposing) {
        e.preventDefault();
        e.stopPropagation();
        closeRef.current();
        return;
      }
      if (e.key === "Tab") {
        const f = [...(root?.querySelectorAll<HTMLElement>("button:not([disabled])") ?? [])];
        if (!f.length) return;
        e.preventDefault();
        const i = f.indexOf(document.activeElement as HTMLElement);
        f[(i + (e.shiftKey ? -1 : 1) + f.length) % f.length].focus();
      }
    };
    // Belt and braces: if focus ever lands outside (assistive technology, browser chrome), pull it back in.
    const onFocusIn = (e: FocusEvent) => {
      if (root && e.target instanceof Node && !root.contains(e.target)) firstControl()?.focus({ preventScroll: true });
    };
    firstControl()?.focus({ preventScroll: true });
    document.addEventListener("keydown", onKey);
    document.addEventListener("focusin", onFocusIn);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("focusin", onFocusIn);
      restoreBackground(); // the page must be focusable again BEFORE focus is handed back
      // <body> means nothing was focused when it opened (for example the demo page): there is no opener to return to.
      const usable = opener && opener !== document.body && opener.isConnected && !opener.hasAttribute("disabled");
      const target = usable ? opener : document.querySelector<HTMLElement>("[data-focus-fallback]");
      target?.focus?.({ preventScroll: true });
    };
  }, []);

  // when the reveal completes, move focus to the primary action
  const exploreRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (settled) exploreRef.current?.focus({ preventScroll: true });
  }, [settled]);

  const shown = reduce ? ready : step >= 4;
  const hasCards = recs.length > 0;
  const announcement = settled
    ? hasCards
      ? `Your ${recs.length} gift recommendation${recs.length === 1 ? " is" : "s are"} ready. Press Explore my gifts to continue, or Escape to close.`
      : "Your gifts are ready. Press Escape to close."
    : "Preparing your recommendations.";
  const heading = !ready ? "Wrapping up your shortlist" : reduce ? HEADING[5] : HEADING[Math.min(step, 5)];

  return (
    <motion.div
      ref={rootRef}
      role="dialog"
      aria-modal="true"
      aria-labelledby={titleId}
      aria-describedby={hintId}
      data-testid="gift-reveal"
      data-step={reduce ? "reduced" : step}
      data-settled={settled}
      className="fixed inset-0 z-50 overflow-y-auto overflow-x-hidden overscroll-contain bg-cream"
      initial={{ opacity: 0 }}
      animate={{ opacity: 1, transition: { duration: gb.duration.standard } }}
      exit={{ opacity: 0, transition: { duration: reduce ? gb.duration.micro : 0.5 } }}
    >
      <Environment />
      <div className="relative z-10 mx-auto flex min-h-full w-full max-w-5xl flex-col items-center px-4 pb-4 pt-4 sm:pt-6">
        {/* 1. heading, always above the gift and above everything that moves */}
        <header className="relative z-30 flex flex-col items-center gap-2 text-center">
          {demo && (
            <p className="label-caps max-w-[21rem] rounded-3xl bg-burgundy px-5 py-1.5 text-center text-[0.6875rem] leading-snug text-cream" data-testid="demo-banner">
              DEMO DATA: visual test only, not real products
            </p>
          )}
          {/* Screen readers get a stable dialog name, a hint and ONE polite announcement per milestone (not every stage change). */}
          <h2 id={titleId} className="sr-only">
            Your gift recommendations
          </h2>
          <p id={hintId} className="sr-only">
            Press Escape to close this dialog. Your recommendations stay available on the page.
          </p>
          <p role="status" aria-live="polite" className="sr-only" data-testid="reveal-announcement">
            {announcement}
          </p>
          <p aria-hidden="true" className="min-h-[2.5rem] font-editorial text-3xl font-semibold tracking-[-0.02em] text-burgundy md:min-h-[3rem] md:text-4xl">
            {heading}
          </p>
          {!ready && <p className="meta text-ink">Ranking the catalogue for your profile</p>}
        </header>

        {/* 2. the gift, in its own presentation area */}
        <div ref={stageRef} className="relative z-10 flex min-h-[14rem] w-full flex-1 items-center justify-center">
          {!reduce && u > 0 && <Package key={`pkg-${run}`} u={u} step={step} waiting={!ready} snap={snap} />}
        </div>

        {/* 3. recommendations, below the gift (space is reserved so nothing shifts when they arrive) */}
        {hasCards && (
          <div className="relative z-20 flex w-full justify-center">
            <RevealCards key={`cards-${run}`} recs={recs} show={shown} instant={reduce} snap={snap} demo={demo} />
          </div>
        )}

        {/* 4. controls on their own row; the final call to action has a reserved slot */}
        <div className="relative z-30 mt-4 flex w-full flex-col items-center gap-3" data-testid="reveal-controls">
          <div className="flex h-14 items-center justify-center">
            <AnimatePresence>
              {settled && (
                <motion.div
                  key="explore"
                  initial={reduce ? { opacity: 0 } : { opacity: 0, y: 14 }}
                  animate={{ opacity: 1, y: 0, transition: { duration: reduce ? gb.duration.micro : gb.duration.complex, ease: gb.ease } }}
                >
                  <GbButton ref={exploreRef} variant="primary" size="lg" onClick={explore} data-testid="explore-gifts" className="tracking-[0.12em]">
                    EXPLORE MY GIFTS <ArrowRight size={18} aria-hidden />
                  </GbButton>
                </motion.div>
              )}
            </AnimatePresence>
          </div>
          <div className="flex flex-wrap justify-center gap-2">
            <GbButton variant="secondary" size="sm" onClick={replay}>
              <RotateCcw size={14} aria-hidden /> Replay animation
            </GbButton>
            <GbButton variant="secondary" size="sm" onClick={skip} disabled={settled} data-testid="skip-animation">
              <SkipForward size={14} aria-hidden /> Skip animation
            </GbButton>
          </div>
        </div>
      </div>
    </motion.div>
  );
}

/** Small replay control for the results header. */
export function ReplayRevealButton({ onClick, disabled }: { onClick: () => void; disabled?: boolean }) {
  return (
    <GbButton variant="quiet" size="sm" onClick={onClick} disabled={disabled}>
      <RotateCcw size={14} aria-hidden /> Replay reveal
    </GbButton>
  );
}
