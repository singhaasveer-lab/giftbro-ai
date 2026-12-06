"use client";

import { useEffect, useId, useRef } from "react";
import { useReducedMotion } from "motion/react";
import { cn } from "@/lib/utils";

/**
 * Signature animation 1: the Generative AI Sculpture (DESIGN.md section 7).
 *
 * Three layered organic forms are re-generated every frame from a small harmonic model, so the shape is
 * truly morphing (not a scale/opacity toggle). Its parameters ease toward the target of the CURRENT
 * application state; the parent supplies that state from real events:
 *   idle        nothing happening: slow breathing
 *   listening   the user is typing / focused in a composer: forms lean toward it, motion calms
 *   thinking    a request is in flight and waiting for the backend reply: faster, larger morph
 *   searching   retailers are being queried: orbit dots circulate, a powder halo pulses
 *   responding  a reply has just arrived: forms settle, the burgundy core brightens
 *   error       a request failed: desaturated, nearly still
 * Reduced motion: no animation loop; a static frame for the state is drawn (state still shown in the label).
 * The orbit is a ring of dots, not a drawn line.
 */
export type SculptureState = "idle" | "listening" | "thinking" | "searching" | "responding" | "error";

type P = { amp: number; speed: number; orbit: number; lean: number; halo: number; sat: number; core: number; scale: number };

const PARAMS: Record<SculptureState, P> = {
  idle: { amp: 0.055, speed: 0.32, orbit: 0.1, lean: 0, halo: 0.0, sat: 1, core: 0.92, scale: 1 },
  listening: { amp: 0.085, speed: 0.55, orbit: 0.05, lean: 1, halo: 0.25, sat: 1, core: 0.95, scale: 1.02 },
  thinking: { amp: 0.15, speed: 1.5, orbit: 0.55, lean: 0, halo: 0.35, sat: 1, core: 1, scale: 1 },
  searching: { amp: 0.115, speed: 1.05, orbit: 1.5, lean: 0, halo: 1, sat: 1, core: 1, scale: 1.03 },
  responding: { amp: 0.045, speed: 0.55, orbit: 0.22, lean: 0, halo: 0.5, sat: 1, core: 1.14, scale: 1.04 },
  error: { amp: 0.012, speed: 0, orbit: 0, lean: 0, halo: 0, sat: 0.12, core: 0.8, scale: 0.97 },
};

export const SCULPTURE_LABEL: Record<SculptureState, string> = {
  idle: "GiftBro is ready",
  listening: "GiftBro is listening",
  thinking: "GiftBro is thinking",
  searching: "GiftBro is searching",
  responding: "GiftBro is responding",
  error: "GiftBro hit a problem",
};

// Each form: base radius (viewBox units), harmonics [k, amplitude weight, phase, angular speed multiplier]
const FORMS = [
  { r: 292, h: [[2, 1, 0.3, 0.7], [3, 0.7, 1.9, -0.5], [5, 0.35, 4.1, 0.9]] },
  { r: 236, h: [[2, 1, 2.2, -0.6], [3, 0.8, 0.4, 0.8], [4, 0.45, 3.3, -0.4]] },
  { r: 176, h: [[1, 0.8, 1.1, 0.5], [2, 1, 5.0, -0.9], [3, 0.6, 2.6, 0.6]] },
] as const;
const N = 64;
const C = 350;
const DOTS = 9;

function blob(f: (typeof FORMS)[number], amp: number, t: number, speed: number, scale: number): string {
  const pts: [number, number][] = [];
  for (let i = 0; i < N; i++) {
    const a = (i / N) * Math.PI * 2;
    let k = 0;
    for (const [n, w, ph, sp] of f.h) k += w * Math.sin(n * a + ph + t * speed * sp);
    const r = f.r * scale * (1 + (amp * k) / 2);
    pts.push([C + Math.cos(a) * r, C + Math.sin(a) * r]);
  }
  // Closed quadratic smoothing through segment midpoints
  const mid = (a: [number, number], b: [number, number]) => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
  const m0 = mid(pts[N - 1], pts[0]);
  let d = `M${m0[0].toFixed(1)},${m0[1].toFixed(1)}`;
  for (let i = 0; i < N; i++) {
    const p = pts[i];
    const m = mid(p, pts[(i + 1) % N]);
    d += `Q${p[0].toFixed(1)},${p[1].toFixed(1)} ${m[0].toFixed(1)},${m[1].toFixed(1)}`;
  }
  return d + "Z";
}

export function Sculpture({
  state = "idle",
  className,
  label,
  decorative = false,
}: {
  state?: SculptureState;
  className?: string;
  /** Override the accessible label. */
  label?: string;
  /** Set when a visible text label already states the state. */
  decorative?: boolean;
}) {
  const reduce = useReducedMotion();
  const uid = useId().replace(/:/g, "");
  const target = useRef<P>(PARAMS[state]);
  const cur = useRef<P>({ ...PARAMS[state] });
  const root = useRef<SVGSVGElement>(null);
  const paths = useRef<(SVGPathElement | null)[]>([]);
  const group = useRef<SVGGElement>(null);
  const halo = useRef<SVGCircleElement>(null);
  const core = useRef<SVGPathElement>(null);
  const dots = useRef<(SVGCircleElement | null)[]>([]);
  const orbitAngle = useRef(0);
  const clock = useRef(0);

  useEffect(() => {
    target.current = PARAMS[state];
  }, [state]);

  useEffect(() => {
    const draw = (time: number, snap: boolean) => {
      const c = cur.current;
      const g = target.current;
      const k = snap ? 1 : 0.06; // easing toward the state's parameters
      (Object.keys(g) as (keyof P)[]).forEach((key) => (c[key] += (g[key] - c[key]) * k));
      FORMS.forEach((f, i) => paths.current[i]?.setAttribute("d", blob(f, c.amp, time, c.speed, c.scale * (i === 2 ? c.core : 1))));
      group.current?.setAttribute("transform", `translate(${(-26 * c.lean).toFixed(1)} ${(30 * c.lean).toFixed(1)})`);
      if (root.current) root.current.style.filter = `saturate(${c.sat.toFixed(2)})`;
      if (halo.current) {
        const pulse = 0.55 + 0.45 * Math.sin(time * 5.2);
        halo.current.setAttribute("opacity", (c.halo * (g.halo > 0.9 ? pulse : 1) * 0.7).toFixed(3));
        halo.current.setAttribute("r", (300 + 40 * c.halo * (g.halo > 0.9 ? pulse : 0.5)).toFixed(1));
      }
      for (let i = 0; i < DOTS; i++) {
        const el = dots.current[i];
        if (!el) continue;
        const a = orbitAngle.current + (i / DOTS) * Math.PI * 2;
        const x = C + Math.cos(a) * 330;
        const y = C + Math.sin(a) * 132;
        // ellipse tilted -22deg
        const t = (-22 * Math.PI) / 180;
        const rx = C + (x - C) * Math.cos(t) - (y - C) * Math.sin(t);
        const ry = C + (x - C) * Math.sin(t) + (y - C) * Math.cos(t);
        el.setAttribute("cx", rx.toFixed(1));
        el.setAttribute("cy", ry.toFixed(1));
        el.setAttribute("opacity", (c.orbit < 0.02 ? 0.0 : 0.25 + 0.65 * ((Math.sin(a * 1 + time) + 1) / 2)).toFixed(2));
      }
    };

    if (reduce) {
      draw(0, true);
      return;
    }
    let raf = 0;
    let last = performance.now();
    let visible = true;
    const io = new IntersectionObserver(([e]) => (visible = e.isIntersecting), { threshold: 0 });
    if (root.current) io.observe(root.current);
    const loop = (now: number) => {
      raf = requestAnimationFrame(loop);
      if (!visible || document.hidden) {
        last = now;
        return;
      }
      const dt = Math.min(0.05, (now - last) / 1000);
      last = now;
      clock.current += dt;
      orbitAngle.current += dt * cur.current.orbit * 1.6;
      draw(clock.current, false);
    };
    raf = requestAnimationFrame(loop);
    return () => {
      cancelAnimationFrame(raf);
      io.disconnect();
    };
  }, [reduce]);

  // Reduced motion: when the state changes, snap to its frame once.
  useEffect(() => {
    if (!reduce) return;
    cur.current = { ...PARAMS[state] };
    FORMS.forEach((f, i) => paths.current[i]?.setAttribute("d", blob(f, cur.current.amp, 0, 0, cur.current.scale * (i === 2 ? cur.current.core : 1))));
    if (root.current) root.current.style.filter = `saturate(${cur.current.sat})`;
  }, [state, reduce]);

  return (
    <svg
      ref={root}
      viewBox="0 0 700 700"
      xmlns="http://www.w3.org/2000/svg"
      data-sculpture-state={state}
      role={decorative ? undefined : "img"}
      aria-label={decorative ? undefined : (label ?? SCULPTURE_LABEL[state])}
      aria-hidden={decorative ? true : undefined}
      className={cn("block h-auto w-full overflow-visible", className)}
    >
      <defs>
        <radialGradient id={`${uid}h`} cx="50%" cy="50%" r="50%">
          <stop offset="0" stopColor="#c6d9e8" stopOpacity="0.95" />
          <stop offset="1" stopColor="#c6d9e8" stopOpacity="0" />
        </radialGradient>
        <linearGradient id={`${uid}a`} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#ebdde1" />
          <stop offset="1" stopColor="#e3e8e0" />
        </linearGradient>
        <linearGradient id={`${uid}b`} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#c6d9e8" />
          <stop offset="1" stopColor="#e7eff5" />
        </linearGradient>
        <linearGradient id={`${uid}c`} x1="1" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#592638" />
          <stop offset="1" stopColor="#29272b" />
        </linearGradient>
      </defs>
      <circle ref={halo} cx={C} cy={C} r="300" fill={`url(#${uid}h)`} opacity="0" />
      <g ref={group}>
        <path ref={(el) => void (paths.current[0] = el)} fill={`url(#${uid}a)`} opacity="0.95" />
        <path ref={(el) => void (paths.current[1] = el)} fill={`url(#${uid}b)`} opacity="0.9" />
        <path ref={(el) => { paths.current[2] = el; core.current = el; }} fill={`url(#${uid}c)`} opacity="0.95" />
      </g>
      {Array.from({ length: DOTS }, (_, i) => (
        <circle key={i} ref={(el) => void (dots.current[i] = el)} r={i % 3 === 0 ? 8 : 5} fill={i % 2 ? "#c6d9e8" : "#592638"} opacity="0" />
      ))}
    </svg>
  );
}
