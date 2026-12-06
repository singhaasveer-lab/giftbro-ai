import { useId } from "react";
import { cn } from "@/lib/utils";

/**
 * GiftBro BRAND ARTWORK (original, drawn in code, approved palette only).
 * Sculptural still life: wrapped forms, satin ribbon, a weathered vessel with sprigs.
 * It is decorative: it is not a product, carries no price and must never be placed inside a product card
 * or used to imply availability. Retailer images use <ProductMedia>. Register: docs/GIFTBRO_IMAGE_SOURCING_AND_LICENSES.md.
 */
const C = { cream: "#F2EBDD", sage: "#A3ADA3", steel: "#68747E", powder: "#C6D9E8", burg: "#592638", ink: "#29272B", sw: "#E3E8E0", bw: "#EBDDE1", pw: "#E7EFF5" };

type Pt = [number, number];
const f = (ps: Pt[]) => ps.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" ");

function box(cx: number, cy: number, w: number, d: number, h: number) {
  const dx = w / 2, dy = d / 4;
  const A: Pt = [cx - dx, cy], B: Pt = [cx, cy + dy * 2], Cc: Pt = [cx + dx, cy], D: Pt = [cx, cy - dy * 2];
  const up = (p: Pt): Pt => [p[0], p[1] - h];
  return { left: f([A, B, up(B), up(A)]), right: f([B, Cc, up(Cc), up(B)]), top: f([up(A), up(B), up(Cc), up(D)]), A, B, C: Cc, D, up };
}
function band(cx: number, cy: number, w: number, d: number, h: number) {
  const b = box(cx, cy, w, d, h);
  const lerp = (p: Pt, q: Pt, s: number): Pt => [p[0] + (q[0] - p[0]) * s, p[1] + (q[1] - p[1]) * s];
  const r0 = lerp(b.B, b.C, 0.42), r1 = lerp(b.B, b.C, 0.6);
  const t0 = lerp(b.up(b.B), b.up(b.C), 0.42), t1 = lerp(b.up(b.B), b.up(b.C), 0.6);
  const t0b = lerp(b.up(b.A), b.up(b.D), 0.42), t1b = lerp(b.up(b.A), b.up(b.D), 0.6);
  return { side: f([r0, r1, b.up(r1), b.up(r0)]), top: f([t0, t1, t1b, t0b]) };
}

const BIG = box(430, 470, 330, 200, 150), BIG_B = band(430, 470, 330, 200, 150);
const MID = box(440, 322, 170, 110, 92), MID_B = band(440, 322, 170, 110, 92);
const SMALL = box(205, 552, 150, 96, 80);
const RIBBON = "M520 232 C 610 150 700 215 640 300 C 590 370 470 340 520 420 C 560 482 700 450 760 540 C 790 585 820 610 870 600";

export function Artwork({ className, title = "GiftBro artwork: wrapped boxes, a burgundy ribbon and a stone vase with sprigs. Decorative, not a product." }: { className?: string; title?: string }) {
  const u = useId().replace(/:/g, "");
  return (
    <svg viewBox="0 0 900 680" xmlns="http://www.w3.org/2000/svg" role="img" aria-label={title} data-artwork="brand" className={cn("block h-auto w-full", className)}>
      <defs>
        <linearGradient id={`${u}fl`} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={C.sw} /><stop offset="1" stopColor={C.bw} /></linearGradient>
        <linearGradient id={`${u}wl`} x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor={C.pw} /><stop offset="1" stopColor={C.cream} /></linearGradient>
        <linearGradient id={`${u}rb`} x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor={C.burg} /><stop offset="1" stopColor={C.ink} /></linearGradient>
        <radialGradient id={`${u}gl`} cx="50%" cy="40%" r="60%"><stop offset="0" stopColor={C.powder} stopOpacity=".9" /><stop offset="1" stopColor={C.powder} stopOpacity="0" /></radialGradient>
      </defs>
      <rect width="900" height="680" fill={`url(#${u}wl)`} />
      <ellipse cx="520" cy="250" rx="360" ry="260" fill={`url(#${u}gl)`} />
      <path d="M0 470 C 220 430 560 520 900 450 L900 680 L0 680 Z" fill={`url(#${u}fl)`} />
      {[[430, 560, 250, 34, 0.16], [700, 540, 120, 18, 0.13], [190, 560, 110, 16, 0.12]].map(([x, y, rx, ry, o]) => (
        <ellipse key={`${x}`} cx={x} cy={y} rx={rx} ry={ry} fill={C.ink} opacity={o} />
      ))}
      {/* vessel */}
      <path d="M705 330 C 650 345 640 430 670 478 C 690 505 770 505 790 478 C 820 430 800 345 745 330 Z" fill={C.steel} />
      <path d="M705 330 C 690 372 690 432 700 480 C 668 470 645 392 672 345 Z" fill={C.sage} opacity=".55" />
      <ellipse cx="725" cy="332" rx="22" ry="7" fill={C.ink} opacity=".55" />
      {[[690, 120], [748, 70], [790, 135]].map(([x2, y2]) => (
        <path key={`${x2}`} d={`M725 332 C ${725 + (x2 - 725) * 0.3} 212 ${x2 - 10} ${y2 + 60} ${x2} ${y2}`} stroke={C.steel} strokeWidth="3" fill="none" strokeLinecap="round" />
      ))}
      {[[690, 175, -30], [735, 125, 25], [785, 188, 38], [700, 235, 20], [770, 250, -20]].map(([x, y, r]) => (
        <ellipse key={`${x}${y}`} cx={x} cy={y} rx="22" ry="8" transform={`rotate(${r} ${x} ${y})`} fill={C.sage} />
      ))}
      {/* boxes */}
      <polygon points={BIG.left} fill={C.sage} /><polygon points={BIG.right} fill="#8E998E" /><polygon points={BIG.top} fill="#B9C2B9" />
      <polygon points={BIG_B.side} fill="#3F1A28" /><polygon points={BIG_B.top} fill={C.burg} />
      <polygon points={MID.left} fill={C.powder} /><polygon points={MID.right} fill="#A9C0D2" /><polygon points={MID.top} fill="#D8E6F0" />
      <polygon points={MID_B.side} fill="#3F1A28" /><polygon points={MID_B.top} fill={C.burg} />
      <polygon points={SMALL.left} fill={C.burg} /><polygon points={SMALL.right} fill="#43182A" /><polygon points={SMALL.top} fill="#7A3A50" />
      <path d="M150 478 C 190 458 235 458 262 482" stroke={C.cream} strokeWidth="5" fill="none" opacity=".75" strokeLinecap="round" />
      {/* satin ribbon + bow */}
      <path d={RIBBON} stroke={`url(#${u}rb)`} strokeWidth="34" fill="none" strokeLinecap="round" />
      <path d={RIBBON} stroke={C.cream} strokeWidth="3" fill="none" strokeLinecap="round" opacity=".28" transform="translate(-6 -8)" />
      <path d="M440 232 C 395 175 330 190 350 245 C 365 285 420 270 440 232 Z" fill={C.burg} />
      <path d="M440 232 C 485 175 550 188 530 244 C 515 284 460 270 440 232 Z" fill="#6F2F46" />
      <ellipse cx="440" cy="238" rx="18" ry="14" fill={C.ink} />
    </svg>
  );
}
