"use client";

import { motion } from "motion/react";
import { useId, type CSSProperties } from "react";
import { gb } from "@/lib/motion-tokens";

/** Geometry for the 3D gift, all in px and all derived from one unit `u` (the stage size). */
export function dims(u: number) {
  const W = u * 0.46; // box width and depth
  const H = u * 0.3; // base height
  const L = u * 0.11; // lid height
  const LW = W + u * 0.03; // lid is slightly wider than the base
  return { u, W, H, L, LW, T: H + L, rw: u * 0.07, P: LW + u * 0.02, e: Math.max(1.2, u * 0.006) };
}
export type Dims = ReturnType<typeof dims>;

export const GRAIN = "url(/reveal/paper-grain.svg)";
const GRAIN_SIZE = "220px 220px";

/** A flat, solid plane placed in 3D. `t` is the full transform; the plane is centred on its parent's origin. */
export type Fill = Pick<CSSProperties, "background" | "backgroundSize">;

/** A paper-like fill: grain texture, any number of lighting gradients, then the solid palette colour. */
export function paper(color: string, ...lights: string[]): Fill {
  return { background: [GRAIN, ...lights, color].join(", "), backgroundSize: [GRAIN_SIZE, ...lights.map(() => "100% 100%"), "auto"].join(", ") };
}

export function Face({ w, h, t, fill, both = false, style }: { w: number; h: number; t: string; fill: Fill; both?: boolean; style?: CSSProperties }) {
  const vis = both ? "visible" : "hidden";
  return <div aria-hidden style={{ position: "absolute", left: -w / 2, top: -h / 2, width: w, height: h, transform: t, backfaceVisibility: vis, WebkitBackfaceVisibility: vis, ...fill, ...style }} />;
}

const SIDE_ROT = ["", "rotateY(90deg)", "rotateY(180deg)", "rotateY(-90deg)"]; // front, right, back, left

/**
 * Four outer walls (paper) plus four inner walls (so the inside is solid when opened).
 * `outer` gives one background per wall in the order front, right, back, left.
 */
export function Walls({ w, h, d, outer, inner }: { w: number; h: number; d: number; outer: [Fill, Fill, Fill, Fill]; inner: Fill }) {
  return (
    <>
      {SIDE_ROT.map((r, i) => (
        <Face key={`o${i}`} w={w} h={h} t={`${r} translateZ(${w / 2}px)`} fill={outer[i]} />
      ))}
      {SIDE_ROT.map((r, i) => (
        <Face key={`i${i}`} w={w} h={h} t={`${r} rotateY(180deg) translateZ(${-(w / 2 - d)}px)`} fill={inner} />
      ))}
    </>
  );
}

type Edge = "top" | "right" | "bottom" | "left";

// Everything that lies in a 3D plane is drawn as SVG polygons and paths, NOT with CSS clip-path:
// clip-path on a face inside a CSS 3D context is mis-clipped by Chromium (half of every panel vanished).
// Each wrapping panel is a trapezoid hinged on a lid edge, plus a small LIP at its free end that is folded
// back over the panel when wrapped (a visible folded edge) and unfolds as the paper opens.
const GEOM: Record<Edge, { panel: string; lip: string; origin: string; lipOrigin: string; axis: "rotateX" | "rotateY"; sign: 1 | -1; grad: [number, number, number, number] }> = {
  top: { panel: "0,0 100,0 62,40 38,40", lip: "38,40 62,40 50,54", origin: "50% 0%", lipOrigin: "50% 40%", axis: "rotateX", sign: 1, grad: [0, 0, 0, 1] },
  bottom: { panel: "0,100 100,100 62,60 38,60", lip: "38,60 62,60 50,46", origin: "50% 100%", lipOrigin: "50% 60%", axis: "rotateX", sign: -1, grad: [0, 1, 0, 0] },
  left: { panel: "0,0 0,100 40,62 40,38", lip: "40,38 40,62 54,50", origin: "0% 50%", lipOrigin: "40% 50%", axis: "rotateY", sign: -1, grad: [0, 0, 1, 0] },
  right: { panel: "100,0 100,100 60,62 60,38", lip: "60,38 60,62 46,50", origin: "100% 50%", lipOrigin: "60% 50%", axis: "rotateY", sign: 1, grad: [1, 0, 0, 0] },
};
export const EDGES: Edge[] = ["top", "right", "bottom", "left"];

function Poly({ edge, points, color }: { edge: Edge; points: string; color: string }) {
  const g = GEOM[edge];
  const id = useId();
  return (
    <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden style={{ position: "absolute", inset: 0, width: "100%", height: "100%", overflow: "visible" }}>
      <defs>
        <linearGradient id={id} x1={g.grad[0]} y1={g.grad[1]} x2={g.grad[2]} y2={g.grad[3]}>
          <stop offset="0" stopColor="#292729" stopOpacity="0.26" />
          <stop offset="0.18" stopColor="#292729" stopOpacity="0.06" />
          <stop offset="0.7" stopColor="#fffaf0" stopOpacity="0.08" />
        </linearGradient>
      </defs>
      <polygon points={points} fill={color} />
      <polygon points={points} fill={`url(#${id})`} />
    </svg>
  );
}

const faceStyle = (hidden: boolean, snap: boolean): CSSProperties => ({ position: "absolute", inset: 0, backfaceVisibility: "hidden", WebkitBackfaceVisibility: "hidden", opacity: hidden ? 0 : 1, transition: snap ? "none" : "opacity 0.9s ease-out" });

/**
 * One wrapping-paper panel: hinged on a lid edge, it folds open on its own (own angle, own delay).
 * Faces: the paper (front) and its lining (back). `lip` adds the folded-over tip that unfolds shortly after.
 * Fades happen on the faces, never on the 3D parent.
 */
export function Flap({ edge, open, delay, angle, size, front, back, hidden, snap, lip = false }: { edge: Edge; open: boolean; delay: number; angle: number; size: number; front: string; back: string; hidden: boolean; snap: boolean; lip?: boolean }) {
  const g = GEOM[edge];
  const face = faceStyle(hidden, snap);
  const flip = { ...face, transform: `${g.axis}(180deg)` };
  return (
    <motion.div
      aria-hidden
      style={{ position: "absolute", left: -size / 2, top: -size / 2, width: size, height: size, transformOrigin: g.origin, transformStyle: "preserve-3d" }}
      initial={false}
      animate={{ [g.axis]: open ? g.sign * angle : 0 }}
      transition={snap ? { duration: 0 } : { duration: 1.5, ease: gb.ease, delay }}
    >
      <div style={face}>
        <Poly edge={edge} points={g.panel} color={front} />
      </div>
      <div style={flip}>
        <Poly edge={edge} points={g.panel} color={back} />
      </div>
      {lip && (
        <motion.div
          style={{ position: "absolute", inset: 0, transformOrigin: g.lipOrigin, transformStyle: "preserve-3d" }}
          initial={false}
          animate={{ [g.axis]: open ? 0 : g.sign * 178 }}
          transition={snap ? { duration: 0 } : { duration: 1.15, ease: gb.ease, delay: delay + 0.55 }}
        >
          <div style={face}>
            <Poly edge={edge} points={g.lip} color={front} />
          </div>
          <div style={flip}>
            <Poly edge={edge} points={g.lip} color="#f2ebdd" />
          </div>
        </motion.div>
      )}
    </motion.div>
  );
}

/**
 * Satin ribbon surface (SVG): bowed edges, an optional swallow-tail end, a satin sheen across the width and
 * soft folds along the length. Fades on this leaf (never on a 3D parent).
 */
export function Satin({ across = "x", notch = false, faded = false, fadeDelay = 0, snap = false, tone = "a" }: { across?: "x" | "y"; notch?: boolean; faded?: boolean; fadeDelay?: number; snap?: boolean; tone?: "a" | "b" }) {
  const id = useId();
  const x = across === "x";
  const dark = tone === "b";
  const path = x
    ? notch
      ? "M2,0 Q0,50 2,100 L50,92 L98,100 Q100,50 98,0 Z"
      : "M2,0 Q0,50 2,100 L98,100 Q100,50 98,0 Z"
    : "M0,3 Q50,0 100,3 L100,97 Q50,100 0,97 Z";
  return (
    <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden style={{ position: "absolute", inset: 0, width: "100%", height: "100%", overflow: "visible", opacity: faded ? 0 : 1, transition: snap ? "none" : `opacity 0.6s ease-out ${faded ? fadeDelay : 0}s`, filter: "drop-shadow(0 1.5px 2px rgba(41,39,43,0.28))" }}>
      <defs>
        <linearGradient id={`${id}s`} x1="0" y1="0" x2={x ? 1 : 0} y2={x ? 0 : 1}>
          <stop offset="0" stopColor={dark ? "#3a1927" : "#43202e"} />
          <stop offset="0.26" stopColor={dark ? "#592638" : "#6b2f43"} />
          <stop offset="0.5" stopColor={dark ? "#7a3a50" : "#93495f"} />
          <stop offset="0.74" stopColor={dark ? "#592638" : "#6b2f43"} />
          <stop offset="1" stopColor={dark ? "#3a1927" : "#43202e"} />
        </linearGradient>
        <linearGradient id={`${id}f`} x1="0" y1="0" x2={x ? 0 : 1} y2={x ? 1 : 0}>
          <stop offset="0" stopColor="#fffaf0" stopOpacity="0.1" />
          <stop offset="0.22" stopColor="#29272b" stopOpacity="0.16" />
          <stop offset="0.45" stopColor="#fffaf0" stopOpacity="0.12" />
          <stop offset="0.7" stopColor="#29272b" stopOpacity="0.2" />
          <stop offset="1" stopColor="#fffaf0" stopOpacity="0.08" />
        </linearGradient>
      </defs>
      <path d={path} fill={`url(#${id}s)`} />
      <path d={path} fill={`url(#${id}f)`} />
    </svg>
  );
}

/**
 * An articulated ribbon drop: `n` linked satin segments, each hinged at the bottom of the one above it.
 * When it falls the segments swing out one after another, so the ribbon curls away like fabric.
 */
export function SatinChain({ i = 0, n, w, segH, open, snap, delay, rel, tone }: { i?: number; n: number; w: number; segH: number; open: boolean; snap: boolean; delay: number; rel: number[]; tone?: "a" | "b" }) {
  return (
    <motion.div
      aria-hidden
      style={{ position: "absolute", left: 0, top: i === 0 ? 0 : segH, width: w, height: segH + 0.8, transformOrigin: "50% 0%", transformStyle: "preserve-3d" }}
      initial={false}
      animate={{ rotateX: open ? rel[i] : 0 }}
      transition={snap ? { duration: 0 } : { duration: 1.25, ease: gb.ease, delay: delay + i * 0.15 }}
    >
      <Satin across="x" notch={i === n - 1} faded={open} fadeDelay={delay + 0.9 + i * 0.12} snap={snap} tone={tone} />
      {i < n - 1 && <SatinChain i={i + 1} n={n} w={w} segH={segH} open={open} snap={snap} delay={delay} rel={rel} tone={tone} />}
    </motion.div>
  );
}

/**
 * The bow, as separate fabric parts: two outer loops, two inner loops, a knot and two notched tails.
 * Untying order: the loops loosen and droop, the knot releases, the tails slide away, the loops drop.
 */
export function Bow({ untie, width, snap }: { untie: boolean; width: number; snap: boolean }) {
  const T = (o: object, delay: number) => (snap ? { duration: 0 } : { ...o, delay });
  const box = { transformBox: "fill-box" as const };
  const ease = gb.ease;
  const g = (id: string, a: string, b: string, c: string, rev = false) => (
    <linearGradient id={id} x1={rev ? 1 : 0} y1="0" x2={rev ? 0 : 1} y2="1">
      <stop offset="0" stopColor={a} />
      <stop offset="0.5" stopColor={b} />
      <stop offset="1" stopColor={c} />
    </linearGradient>
  );
  return (
    <svg viewBox="0 0 260 190" width={width} height={(width * 190) / 260} aria-hidden style={{ overflow: "visible", display: "block", filter: "drop-shadow(0 6px 6px rgba(41,39,43,0.28))" }}>
      <defs>
        {g("bwA", "#8a465d", "#592638", "#3f1a28")}
        {g("bwB", "#8a465d", "#592638", "#3f1a28", true)}
        {g("bwI", "#a05a71", "#6b2f43", "#4a1f2f")}
        {g("bwJ", "#a05a71", "#6b2f43", "#4a1f2f", true)}
        <radialGradient id="bwK" cx="0.38" cy="0.32" r="0.85">
          <stop offset="0" stopColor="#9a5167" />
          <stop offset="0.55" stopColor="#592638" />
          <stop offset="1" stopColor="#38151f" />
        </radialGradient>
      </defs>
      {/* tails with swallow-tail ends */}
      <motion.g style={{ ...box, transformOrigin: "100% 0%" }} initial={false} animate={untie ? { x: -70, y: 92, rotate: -24, opacity: 0 } : { x: 0, y: 0, rotate: 0, opacity: 1 }} transition={T({ duration: 1.3, ease }, 0.95)}>
        <path d="M118 100 C 104 132 88 158 60 182 L 84 178 L 77 190 C 106 170 124 140 133 108 Z" fill="url(#bwB)" />
        <path d="M121 104 C 110 130 98 150 80 168 C 100 150 116 128 126 108 Z" fill="#f2ebdd" opacity="0.13" />
      </motion.g>
      <motion.g style={{ ...box, transformOrigin: "0% 0%" }} initial={false} animate={untie ? { x: 70, y: 92, rotate: 24, opacity: 0 } : { x: 0, y: 0, rotate: 0, opacity: 1 }} transition={T({ duration: 1.3, ease }, 1.05)}>
        <path d="M142 100 C 156 132 172 158 200 182 L 176 178 L 183 190 C 154 170 136 140 127 108 Z" fill="url(#bwA)" />
        <path d="M139 104 C 150 130 162 150 180 168 C 160 150 144 128 134 108 Z" fill="#f2ebdd" opacity="0.11" />
      </motion.g>
      {/* outer loops */}
      <motion.g style={{ ...box, transformOrigin: "100% 100%" }} initial={false} animate={untie ? { x: [0, -4, -36], y: [0, 7, 100], rotate: [0, -8, -24], scaleX: [1, 0.92, 0.76], opacity: [1, 1, 0] } : { x: 0, y: 0, rotate: 0, scaleX: 1, opacity: 1 }} transition={T({ duration: 1.55, ease, times: [0, 0.3, 1] }, 0.1)}>
        <path d="M128 92 C 100 28 18 16 16 72 C 14 122 86 120 128 98 Z" fill="url(#bwA)" />
        <path d="M118 86 C 94 48 44 44 40 72 C 38 96 90 94 118 90 Z" fill="#f2ebdd" opacity="0.13" />
        <path d="M26 80 C 30 104 70 112 112 98 C 70 104 36 98 26 80 Z" fill="#29272b" opacity="0.2" />
      </motion.g>
      <motion.g style={{ ...box, transformOrigin: "0% 100%" }} initial={false} animate={untie ? { x: [0, 4, 36], y: [0, 7, 100], rotate: [0, 8, 24], scaleX: [1, 0.92, 0.76], opacity: [1, 1, 0] } : { x: 0, y: 0, rotate: 0, scaleX: 1, opacity: 1 }} transition={T({ duration: 1.55, ease, times: [0, 0.3, 1] }, 0.2)}>
        <path d="M132 92 C 160 28 242 16 244 72 C 246 122 174 120 132 98 Z" fill="url(#bwB)" />
        <path d="M142 86 C 166 48 216 44 220 72 C 222 96 170 94 142 90 Z" fill="#f2ebdd" opacity="0.1" />
        <path d="M234 80 C 230 104 190 112 148 98 C 190 104 224 98 234 80 Z" fill="#29272b" opacity="0.2" />
      </motion.g>
      {/* inner loops, layered on top */}
      <motion.g style={{ ...box, transformOrigin: "100% 100%" }} initial={false} animate={untie ? { x: [0, -2, -22], y: [0, 5, 84], rotate: [0, -5, -16], opacity: [1, 1, 0] } : { x: 0, y: 0, rotate: 0, opacity: 1 }} transition={T({ duration: 1.45, ease, times: [0, 0.3, 1] }, 0.3)}>
        <path d="M126 92 C 108 54 62 46 58 76 C 56 98 100 102 126 96 Z" fill="url(#bwI)" />
        <path d="M112 84 C 98 66 78 62 72 74 C 86 70 104 78 112 84 Z" fill="#f2ebdd" opacity="0.16" />
      </motion.g>
      <motion.g style={{ ...box, transformOrigin: "0% 100%" }} initial={false} animate={untie ? { x: [0, 2, 22], y: [0, 5, 84], rotate: [0, 5, 16], opacity: [1, 1, 0] } : { x: 0, y: 0, rotate: 0, opacity: 1 }} transition={T({ duration: 1.45, ease, times: [0, 0.3, 1] }, 0.36)}>
        <path d="M134 92 C 152 54 198 46 202 76 C 204 98 160 102 134 96 Z" fill="url(#bwJ)" />
        <path d="M148 84 C 162 66 182 62 188 74 C 174 70 156 78 148 84 Z" fill="#f2ebdd" opacity="0.14" />
      </motion.g>
      {/* knot */}
      <motion.g style={{ ...box, transformOrigin: "50% 50%" }} initial={false} animate={untie ? { scale: [1, 1.22, 0.2], opacity: [1, 1, 0] } : { scale: 1, opacity: 1 }} transition={T({ duration: 0.95, ease, times: [0, 0.4, 1] }, 0.6)}>
        <ellipse cx="130" cy="94" rx="21" ry="18" fill="url(#bwK)" />
        <path d="M112 90 C 120 82 138 82 148 90 C 140 86 122 86 112 90 Z" fill="#f2ebdd" opacity="0.2" />
        <ellipse cx="123" cy="88" rx="7" ry="5" fill="#f2ebdd" opacity="0.18" />
      </motion.g>
    </svg>
  );
}
