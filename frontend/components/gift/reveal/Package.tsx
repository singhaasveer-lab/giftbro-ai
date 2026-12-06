"use client";

/* eslint-disable @next/next/no-img-element -- local decorative SVG artwork from /public/reveal */
import { motion } from "motion/react";
import { Sculpture, type SculptureState } from "@/components/gb";
import { gb } from "@/lib/motion-tokens";
import { Bow, EDGES, Face, Flap, Satin, SatinChain, Walls, dims, paper } from "./parts";

/**
 * The Unfolding Gift Reveal's gift: a real 3D box (CSS 3D transforms, no images of products).
 * A sage-wrapped base, a separate cream lid, four paper panels folded over the lid (with a powder
 * tissue layer under them), a satin burgundy ribbon built from separate pieces, and a bow made of
 * separate loops, knot and tails. Soft light comes from the upper left; each face is shaded for it.
 *
 * step: 0 wrapped gift appears · 1 bow loosens, knot releases, tails slide, ribbon falls ·
 *       2 wrapping panels unfold · 3 lid lifts and swings open, sculpture rises ·
 *       4 recommendations emerge (paper fades) · 5 completed
 *
 * Rules kept: no opacity or filter on any element that has `preserve-3d`, so the 3D never flattens.
 */

const PETALS = [
  { src: "sage", x: -0.64, y: -0.2, r: -35, s: 0.12 },
  { src: "powder", x: 0.8, y: -0.28, r: 30, s: 0.1 },
  { src: "cream", x: -0.68, y: 0.22, r: -72, s: 0.1 },
  { src: "sage", x: 0.88, y: 0.18, r: 62, s: 0.11 },
  { src: "powder", x: -0.42, y: -0.5, r: -12, s: 0.09 },
  { src: "cream", x: 0.5, y: -0.46, r: 22, s: 0.1 },
] as const;

/** `u` is the stage unit in px, measured from the space the layout gives the gift. */
export function Package({ u, step, waiting = false, snap = false, sculptureState = "responding" }: { u: number; step: number; waiting?: boolean; snap?: boolean; sculptureState?: SculptureState }) {
  const d = dims(u);
  const { W, H, L, LW, T, rw, P, e } = d;
  const untie = step >= 1;
  const unfold = step >= 2;
  const lidUp = step >= 3;
  const cards = step >= 4;
  const tr = (o: object, delay = 0) => (snap ? { duration: 0 } : { ...o, delay });

  // ---- lighting: light from the upper left, so front is mid, right is shaded, top is brightest ----
  const sageFront = paper("#a3ada3", "linear-gradient(165deg, rgba(255,250,240,0.22), rgba(255,250,240,0) 45%, rgba(41,39,43,0.14))", "linear-gradient(to right, rgba(0,0,0,0) 0%, rgba(0,0,0,0) 72%, rgba(255,250,240,0.2) 72%, rgba(255,250,240,0.2) 82%, rgba(41,39,43,0.18) 82%, rgba(41,39,43,0) 83.5%)", "linear-gradient(to bottom, rgba(255,250,240,0.36) 0%, rgba(255,250,240,0.36) 7%, rgba(41,39,43,0.24) 7.5%, rgba(41,39,43,0) 17%)");
  const sageRight = paper("#a3ada3", "linear-gradient(200deg, rgba(41,39,43,0.16), rgba(41,39,43,0.34))", "linear-gradient(to bottom, rgba(255,250,240,0.2) 0%, rgba(255,250,240,0.2) 7%, rgba(41,39,43,0.24) 7.5%, rgba(41,39,43,0) 17%)");
  const sageBack = paper("#a3ada3", "linear-gradient(165deg, rgba(255,250,240,0.1), rgba(41,39,43,0.2))");
  const sageLeft = paper("#a3ada3", "linear-gradient(120deg, rgba(255,250,240,0.26), rgba(41,39,43,0.08))");
  const creamFront = paper("#f2ebdd", "linear-gradient(170deg, rgba(255,255,255,0.4), rgba(41,39,43,0.04) 55%, rgba(41,39,43,0.14))", "linear-gradient(to bottom, rgba(255,255,255,0.45) 0%, rgba(255,255,255,0.45) 12%, rgba(41,39,43,0.12) 12.5%, rgba(41,39,43,0) 26%)", "linear-gradient(to top, rgba(41,39,43,0.2), rgba(41,39,43,0) 22%)");
  const creamRight = paper("#f2ebdd", "linear-gradient(200deg, rgba(41,39,43,0.12), rgba(41,39,43,0.28))");
  const creamBack = paper("#f2ebdd", "linear-gradient(170deg, rgba(41,39,43,0.06), rgba(41,39,43,0.18))");
  const creamLeft = paper("#f2ebdd", "linear-gradient(120deg, rgba(255,255,255,0.45), rgba(41,39,43,0.05))");
  const creamTop = paper("#f2ebdd", "radial-gradient(ellipse at 28% 24%, rgba(255,255,255,0.7), rgba(255,255,255,0) 62%)", "linear-gradient(135deg, rgba(255,255,255,0.18), rgba(41,39,43,0.1))");
  const creamUnder = paper("#e3e8e0", "linear-gradient(to bottom, rgba(41,39,43,0.1), rgba(41,39,43,0.24))");
  const wellWall = paper("#29272b", "linear-gradient(to bottom, rgba(41,39,43,0.7), rgba(89,38,56,0.55))");
  const wellFloor = paper("#29272b", "radial-gradient(circle at 50% 50%, rgba(89,38,56,0.95), rgba(89,38,56,0) 75%)");
  const lidInner = paper("#e3e8e0", "linear-gradient(to bottom, rgba(41,39,43,0.12), rgba(41,39,43,0.3))");


  return (
    <div className="relative" style={{ width: u * 1.9, maxWidth: "100%", height: u * 1.25 }} data-testid="gift-package" data-step={step}>
      {/* focused presentation area: a soft plinth and the gift's shadow (gradients only, no blur filters) */}
      <div aria-hidden className="absolute" style={{ left: "50%", top: "60%", width: u * 1.7, maxWidth: "100%", height: u * 0.46, transform: `translate(-50%, ${u * 0.1}px)`, background: "radial-gradient(ellipse at center, rgba(227,232,224,0.95) 0%, rgba(227,232,224,0.5) 45%, rgba(227,232,224,0) 72%)" }} />
      <motion.div
        aria-hidden
        className="absolute"
        style={{ left: "50%", top: "60%", width: u * 0.92, height: u * 0.26, x: "-50%", background: "radial-gradient(ellipse at center, rgba(41,39,43,0.34) 0%, rgba(41,39,43,0.12) 50%, rgba(41,39,43,0) 72%)" }}
        initial={snap ? false : { opacity: 0, y: u * 0.2 }}
        animate={{ opacity: 1, y: u * 0.2 }}
        transition={tr({ duration: 1.2, ease: gb.ease })}
      />

      {/* warm glow that rises from the opened box */}
      <motion.div
        aria-hidden
        className="absolute"
        style={{ left: "50%", top: "60%", width: u * 1.1, height: u * 1.1, x: "-50%", y: "-60%", background: "radial-gradient(circle at center, rgba(198,217,232,0.75) 0%, rgba(198,217,232,0.28) 40%, rgba(198,217,232,0) 70%)" }}
        initial={false}
        animate={{ opacity: lidUp ? 1 : 0 }}
        transition={tr({ duration: 1.4 }, 0.5)}
      />

      {/* the 3D scene. Opacity here is safe: this element is the root of the 3D context, not a member. */}
      <motion.div className="absolute inset-0" style={{ perspective: u * 3.2, perspectiveOrigin: "50% 32%" }} initial={snap ? false : { opacity: 0 }} animate={{ opacity: 1 }} transition={tr({ duration: 0.9 })}>
        <motion.div
          style={{ position: "absolute", left: "50%", top: "60%", width: 0, height: 0, transformStyle: "preserve-3d", rotateX: -24 }}
          initial={snap ? false : { y: u * 0.1, rotateY: -66 }}
          animate={{ y: 0, rotateY: waiting ? [-34, -38, -34] : -34 }}
          transition={waiting ? { duration: 3.2, repeat: Infinity, ease: "easeInOut" } : tr({ duration: 1.6, ease: gb.ease })}
        >
          {/* base (sage paper), with a solid dark well inside */}
          <div style={{ position: "absolute", left: 0, top: 0, transformStyle: "preserve-3d", transform: `translateY(${L / 2}px)` }}>
            <Walls w={W} h={H} d={e} outer={[sageFront, sageRight, sageBack, sageLeft]} inner={wellWall} />
            <Face w={W} h={W} t={`rotateX(90deg) translateZ(${-(H / 2) + e * 2}px)`} fill={wellFloor} />
            <Face w={W} h={W} t={`rotateX(-90deg) translateZ(${H / 2}px)`} fill={sageBack} />
          </div>

          {/* lid (cream), hinged at its back edge so it lifts and swings open on its own */}
          <div style={{ position: "absolute", left: 0, top: 0, transformStyle: "preserve-3d", transform: `translateY(${-H / 2}px)` }}>
            <motion.div
              style={{ position: "absolute", left: 0, top: 0, transformStyle: "preserve-3d", transformOrigin: `0px ${L / 2}px ${-LW / 2}px` }}
              initial={false}
              animate={lidUp ? { y: [0, -u * 0.1, -u * 0.1], x: [0, 0, u * 0.025], rotateX: [0, 0, 104], rotateZ: [0, -2, -5] } : { y: 0, x: 0, rotateX: 0, rotateZ: 0 }}
              transition={tr({ duration: 2.0, ease: gb.ease, times: [0, 0.3, 1] })}
            >
              <Walls w={LW} h={L} d={e} outer={[creamFront, creamRight, creamBack, creamLeft]} inner={lidInner} />
              <Face w={LW} h={LW} t={`rotateX(90deg) translateZ(${L / 2}px)`} fill={creamTop} />
              <Face w={LW} h={LW} t={`rotateX(-90deg) translateZ(${L / 2}px)`} fill={creamUnder} />
            </motion.div>
          </div>

          {/* wrapping paper: four independent panels hinged on the lid edges, powder tissue underneath */}
          <div style={{ position: "absolute", left: 0, top: 0, transformStyle: "preserve-3d", transform: `translateY(${-T / 2 - e * 2}px) rotateX(90deg)` }}>
            {EDGES.map((ed, i) => (
              <Flap key={`t-${ed}`} edge={ed} open={unfold} delay={0.45 + i * 0.13} angle={[158, 154, 162, 156][i]} size={P - e * 5} front="#e7eff5" back="#c6d9e8" hidden={cards} snap={snap} />
            ))}
            <div style={{ position: "absolute", left: 0, top: 0, transformStyle: "preserve-3d", transform: `translateZ(${e * 4}px)` }}>
              {EDGES.map((ed, i) => (
                <Flap key={`p-${ed}`} edge={ed} open={unfold} delay={[0, 0.14, 0.27, 0.2][i]} angle={[172, 168, 176, 170][i]} size={P} front="#a3ada3" back="#f2ebdd" hidden={cards} snap={snap} lip />
              ))}
            </div>
          </div>

          {/* satin ribbon: curved SVG bands on top, and two articulated drops whose segments curl away one after another */}
          <div style={{ position: "absolute", left: 0, top: 0, transformStyle: "preserve-3d", transform: `translateY(${-T / 2 - e * 10}px) rotateX(90deg)` }}>
            <motion.div
              aria-hidden
              style={{ position: "absolute", left: -(LW / 2 + e * 3), top: -rw * 0.55, width: LW + e * 6, height: rw * 1.1 }}
              initial={false}
              animate={untie ? { x: u * 0.5, z: -u * 0.28, rotate: 16 } : { x: 0, z: 0, rotate: 0 }}
              transition={snap ? { duration: 0 } : { duration: 1.5, ease: gb.ease, delay: 1.25 }}
            >
              <Satin across="y" faded={untie} fadeDelay={2.1} snap={snap} />
            </motion.div>
            <motion.div
              aria-hidden
              style={{ position: "absolute", left: -rw * 0.55, top: -(LW / 2 + e * 3), width: rw * 1.1, height: LW + e * 6 }}
              initial={false}
              animate={untie ? { y: u * 0.5, z: -u * 0.28, rotate: -14 } : { y: 0, z: e * 1.5, rotate: 0 }}
              transition={snap ? { duration: 0 } : { duration: 1.5, ease: gb.ease, delay: 1.1 }}
            >
              <Satin across="x" faded={untie} fadeDelay={1.95} snap={snap} />
            </motion.div>
          </div>
          <div style={{ position: "absolute", left: 0, top: 0, transformStyle: "preserve-3d", transform: `translateZ(${LW / 2 + e * 2}px)` }}>
            <div style={{ position: "absolute", left: -rw * 0.55, top: -T / 2 - e * 2, width: rw * 1.1, height: T + e * 4, transformStyle: "preserve-3d" }}>
              <SatinChain n={3} w={rw * 1.1} segH={(T + e * 4) / 3} open={untie} snap={snap} delay={1.3} rel={[60, 38, 30]} />
            </div>
          </div>
          <div style={{ position: "absolute", left: 0, top: 0, transformStyle: "preserve-3d", transform: `rotateY(90deg) translateZ(${LW / 2 + e * 2}px)` }}>
            <div style={{ position: "absolute", left: -rw * 0.55, top: -T / 2 - e * 2, width: rw * 1.1, height: T + e * 4, transformStyle: "preserve-3d" }}>
              <SatinChain n={3} w={rw * 1.1} segH={(T + e * 4) / 3} open={untie} snap={snap} delay={1.45} rel={[58, 40, 32]} tone="b" />
            </div>
          </div>

          {/* bow, faced to the camera so its loops read clearly; sits on the lid until it is untied */}
          <div style={{ position: "absolute", left: 0, top: 0, transformStyle: "preserve-3d", transform: `translateY(${-T / 2 - e * 11}px) rotateY(34deg) rotateX(24deg)` }}>
            <motion.div style={{ position: "absolute", left: -u * 0.2, top: -u * 0.4 * (190 / 260) + u * 0.05 }} initial={snap ? false : { opacity: 0, scale: 0.5, y: 10 }} animate={{ opacity: 1, scale: 1, y: 0 }} transition={tr({ duration: 0.9, ease: gb.ease }, 0.9)}>
              <Bow untie={untie} width={u * 0.4} snap={snap} />
            </motion.div>
          </div>
        </motion.div>
      </motion.div>

      {/* the sculpture rises out of the opened box (billboard, above the 3D scene) */}
      <motion.div
        className="absolute"
        style={{ left: "50%", top: "60%", width: u * 0.52, height: u * 0.52, x: "-50%", marginTop: -u * 0.26 }}
        initial={snap ? false : { opacity: 0, scale: 0.2, y: u * 0.05 }}
        animate={lidUp ? { opacity: 1, scale: 1, y: -u * 0.3 } : { opacity: 0, scale: 0.2, y: u * 0.05 }}
        transition={tr({ duration: gb.duration.cinematic, ease: gb.ease }, 0.95)}
        data-testid="gift-sculpture"
      >
        <Sculpture state={sculptureState} decorative className="h-full w-full" />
      </motion.div>

      {/* a few restrained paper petals drift around the sculpture once it has emerged */}
      {PETALS.map((p, i) => (
        <motion.img
          key={i}
          src={`/reveal/petal-${p.src}.svg`}
          alt=""
          aria-hidden
          draggable={false}
          className="pointer-events-none absolute"
          style={{ left: "50%", top: "46%", width: u * p.s, marginLeft: -(u * p.s) / 2 }}
          initial={snap ? false : { opacity: 0, x: 0, y: 0, rotate: 0, scale: 0.3 }}
          animate={lidUp ? { opacity: 0.9, x: p.x * u, y: p.y * u, rotate: p.r, scale: 1 } : { opacity: 0, x: 0, y: 0, rotate: 0, scale: 0.3 }}
          transition={tr({ duration: gb.duration.cinematic, ease: gb.ease }, 1.3 + i * 0.12)}
        />
      ))}
    </div>
  );
}
