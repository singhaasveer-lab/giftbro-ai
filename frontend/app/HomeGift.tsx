"use client";

import { motion, useReducedMotion } from "motion/react";
import { useCallback, useEffect, useRef, useState } from "react";
import { RotateCcw } from "lucide-react";
import { GbButton, type SculptureState } from "@/components/gb";
import { Package } from "@/components/gift/reveal/Package";

/** Stage timeline (ms), the same five stages as the full Gift Reveal. */
const STEP_AT = [0, 2300, 5000, 7200, 9500];
const HOLD_UNTIL = 14000; // the opened gift rests here, then the scene fades out and starts again
const FADE_MS = 700;

/**
 * The homepage's artistic preview of GiftBro's signature Gift Reveal.
 *
 * It REUSES the full reveal's 3D gift (`components/gift/reveal/Package`: wrapped box, satin ribbon and bow,
 * unfolding paper, lid, rising sculpture, petals) and drives it with a looping timeline. It shows no
 * recommendation, retailer, logo or price: it is artwork. The complete Gift Reveal still plays on /discover
 * once real recommendations exist.
 *
 * Loop: wrapped, ribbon, paper, lid and sculpture, rest, soft fade, repeat. It pauses while off screen or
 * in a hidden tab, restarts cleanly when it comes back, and has a Replay button. Reduced motion: no movement,
 * a still of the opened gift with the sculpture.
 * The sculpture inside reflects the page's real state (idle, listening, thinking, error).
 */
export function HomeGift({ state }: { state: SculptureState }) {
  // The reduced-motion preference is only known on the client; apply it after mount so the server HTML always matches the first client render.
  const prefersReduced = !!useReducedMotion();
  const [mounted, setMounted] = useState(false);
  // eslint-disable-next-line react-hooks/set-state-in-effect -- deliberate: flips after mount so server and client HTML match
  useEffect(() => setMounted(true), []);
  const reduce = mounted && prefersReduced;
  const stageRef = useRef<HTMLDivElement>(null);
  const [u, setU] = useState(0);
  const [step, setStep] = useState(0);
  const [run, setRun] = useState(0);
  const [fading, setFading] = useState(false);
  const [onScreen, setOnScreen] = useState(true);
  const [tabVisible, setTabVisible] = useState(true);
  const active = onScreen && tabVisible;

  // size the gift to its column
  useEffect(() => {
    const el = stageRef.current;
    if (!el) return;
    const measure = () => setU(Math.round(Math.max(120, Math.min(el.clientHeight / 1.36, el.clientWidth / 1.55, 420))));
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  // pause while off screen or in a background tab
  useEffect(() => {
    const el = stageRef.current;
    if (!el) return;
    const io = new IntersectionObserver(([e]) => setOnScreen(e.isIntersecting), { threshold: 0.15 });
    io.observe(el);
    const vis = () => setTabVisible(document.visibilityState === "visible");
    document.addEventListener("visibilitychange", vis);
    return () => {
      io.disconnect();
      document.removeEventListener("visibilitychange", vis);
    };
  }, []);

  const restart = useCallback(() => {
    setFading(false);
    setStep(0);
    setRun((r) => r + 1);
  }, []);

  // restart from the wrapped gift whenever the preview becomes active again
  const wasActive = useRef(active);
  useEffect(() => {
    if (active && !wasActive.current) restart();
    wasActive.current = active;
  }, [active, restart]);

  // the looping timeline
  useEffect(() => {
    if (reduce || !active) return;
    const timers = STEP_AT.map((at, i) => setTimeout(() => setStep(i), at));
    timers.push(setTimeout(() => setFading(true), HOLD_UNTIL));
    timers.push(setTimeout(restart, HOLD_UNTIL + FADE_MS));
    return () => timers.forEach(clearTimeout);
  }, [reduce, active, run, restart]);

  return (
    <div className="relative flex h-full w-full flex-col items-center" data-testid="home-gift" data-step={reduce ? "still" : step} data-state={state}>
      {/* soft powder-blue and sage accents behind the gift (gradients only) */}
      <div aria-hidden className="pointer-events-none absolute inset-0 -z-10">
        <div className="absolute -right-10 top-4 h-[70%] w-[75%] rounded-full" style={{ background: "radial-gradient(closest-side, rgba(198,217,232,0.55), rgba(198,217,232,0))" }} />
        <div className="absolute left-0 bottom-0 h-[55%] w-[60%] rounded-full" style={{ background: "radial-gradient(closest-side, rgba(163,173,163,0.38), rgba(163,173,163,0))" }} />
      </div>
      <div
        ref={stageRef}
        role="img"
        aria-label="Animated preview of a gift being unwrapped. Decorative artwork, not a product."
        className="relative flex min-h-0 w-full flex-1 items-center justify-center"
      >
        {u > 0 && (
          <motion.div
            className="flex w-full items-center justify-center"
            initial={false}
            animate={{ opacity: fading ? 0 : 1 }}
            transition={{ duration: reduce ? 0 : FADE_MS / 1000, ease: "easeInOut" }}
          >
            <Package key={`${run}-${reduce}`} u={u} step={reduce ? 4 : step} snap={reduce} sculptureState={state} />
          </motion.div>
        )}
      </div>
      {!reduce && (
        <GbButton variant="quiet" size="sm" onClick={restart} aria-label="Replay the gift animation" data-testid="home-gift-replay" className="absolute bottom-0 right-1 z-10">
          <RotateCcw size={14} aria-hidden /> Replay
        </GbButton>
      )}
    </div>
  );
}
