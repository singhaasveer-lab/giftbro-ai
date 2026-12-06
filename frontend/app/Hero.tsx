"use client";

import { motion, useReducedMotion, useScroll, useTransform } from "motion/react";
import { useRouter } from "next/navigation";
import { useRef, useState, type FormEvent } from "react";
import { ArrowRight, Sparkles } from "lucide-react";
import { MagneticButton } from "@/components/motion/interactive";
import { Tilt } from "@/components/motion-primitives/tilt";
import { TextEffect } from "@/components/motion-primitives/text-effect";
import { FadeIn } from "@/components/motion/primitives";
import { Badge, Button, Chip, fieldStyles } from "@/components/ui";
import { useFinePointer } from "@/lib/use-fine-pointer";
import { cn } from "@/lib/utils";
import { spring } from "@/lib/motion-tokens";

// Decorative cards only: illustrative, not real products.
const SAMPLES = [
  { cat: "Art", name: "Watercolor set", cls: "left-0 top-0 rotate-[-3deg]" },
  { cat: "Books", name: "Illustrated novel", cls: "right-0 top-16 rotate-[3deg] [animation-delay:-2s]" },
  { cat: "Travel", name: "Passport cover", cls: "left-6 bottom-0 rotate-[2deg] [animation-delay:-4s]" },
];

const STARTERS = [
  "A birthday gift for my girlfriend",
  "Something for my dad under ₹2,000",
  "A thank-you gift for a colleague",
];

export function Hero() {
  const router = useRouter();
  const ref = useRef<HTMLElement>(null);
  const reduce = useReducedMotion();
  const fine = useFinePointer();
  const [q, setQ] = useState("");

  // Very small parallax on the ambient glows only; disabled for reduced motion.
  const { scrollYProgress } = useScroll({ target: ref, offset: ["start start", "end start"] });
  const y = useTransform(scrollYProgress, [0, 1], [0, reduce ? 0 : 40]);

  function go(text: string) {
    const t = text.trim().slice(0, 500);
    router.push(t ? `/discover?q=${encodeURIComponent(t)}` : "/discover");
  }
  function onSubmit(e: FormEvent) {
    e.preventDefault();
    go(q);
  }

  return (
    <section ref={ref} className="relative overflow-hidden">
      <motion.div aria-hidden style={{ y }} className="pointer-events-none absolute inset-0">
        <div className="absolute -top-32 left-1/4 h-[420px] w-[620px] rounded-full bg-rose/25 blur-[110px]" />
        <div className="absolute -right-20 top-10 h-[340px] w-[480px] rounded-full bg-champagne/20 blur-[100px]" />
      </motion.div>

      <div className="relative mx-auto grid w-full max-w-[1440px] items-center gap-12 px-margin-mobile py-16 md:px-gutter lg:grid-cols-[1.1fr_0.9fr] lg:py-24">
        <div>
          <FadeIn>
            <Badge tone="soft" className="champagne-edge gap-1.5 bg-surface-container-lowest px-3 py-1 text-secondary">
              <Sparkles size={12} aria-hidden /> Conversational gift discovery
            </Badge>
          </FadeIn>

          <h1 className="mt-6 text-display-mobile text-primary-container sm:text-display">
            <TextEffect as="span" per="word" preset="fade-in-blur" speedReveal={1.1} className="block">
              Tell us who it&apos;s for.
            </TextEffect>
            <TextEffect
              as="span"
              per="word"
              preset="fade-in-blur"
              speedReveal={1.1}
              delay={0.35}
              className="block italic text-secondary"
            >
              We&apos;ll do the searching.
            </TextEffect>
          </h1>

          <FadeIn delay={0.5}>
            <p className="mt-6 max-w-xl text-body-lg text-on-surface-variant">
              GiftBro asks only what it still needs to know, builds a search brief, and looks for real products
              at the retailers that are connected, with prices, sources and check times shown.
            </p>
          </FadeIn>

          <FadeIn delay={0.65}>
            <form role="search" onSubmit={onSubmit} className="mt-8 max-w-xl">
              <div className={cn(fieldStyles, "flex items-center gap-2 p-2 pl-5 focus-within:border-champagne focus-within:shadow-[0_0_0_4px_rgb(216_164_127/0.3)]")}>
                <input
                  value={q}
                  onChange={(e) => setQ(e.target.value)}
                  maxLength={500}
                  aria-label="Describe the gift you need"
                  placeholder="e.g. a birthday gift for my girlfriend, around ₹3,000"
                  className="min-w-0 flex-1 bg-transparent py-1.5 text-body-lg italic text-on-surface placeholder:text-muted-gray focus:outline-none"
                />
                <MagneticButton>
                  <Button type="submit" size="md">
                    Start <ArrowRight size={16} aria-hidden />
                  </Button>
                </MagneticButton>
              </div>
            </form>
            <div className="mt-4 flex flex-wrap items-center gap-2" role="group" aria-label="Conversation starters">
              {STARTERS.map((s) => (
                <Chip key={s} onClick={() => go(s)}>
                  {s}
                </Chip>
              ))}
            </div>
          </FadeIn>
        </div>

        <div className="relative hidden h-[26rem] lg:block" aria-hidden>
          {SAMPLES.map((s, i) => (
            <motion.div
              key={s.name}
              initial={{ opacity: 0, y: 30 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ ...spring.stitch, delay: 0.5 + i * 0.15 }}
              className={`absolute w-56 ${s.cls}`}
            >
              <div className="gb-float">
                {fine && !reduce ? (
                  <Tilt rotationFactor={8}>
                    <SampleCard cat={s.cat} name={s.name} />
                  </Tilt>
                ) : (
                  <SampleCard cat={s.cat} name={s.name} />
                )}
              </div>
            </motion.div>
          ))}
          <p className="absolute -bottom-6 right-0 text-body-sm text-on-surface-variant">
            Illustration only. Not real products or prices.
          </p>
        </div>
      </div>
    </section>
  );
}

function SampleCard({ cat, name }: { cat: string; name: string }) {
  return (
    <div className="champagne-edge rounded-card bg-surface-container-lowest p-4 shadow-lift">
      <div className="h-24 rounded-panel bg-gradient-to-br from-lavender to-surface-container-high" />
      <p className="mt-3 text-label-sm uppercase tracking-wider text-on-surface-variant">{cat}</p>
      <p className="font-display text-title-lg text-primary-container">{name}</p>
    </div>
  );
}
