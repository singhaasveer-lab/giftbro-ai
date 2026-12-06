"use client";

import { ArrowRight } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState, useSyncExternalStore, useTransition, type FormEvent } from "react";
import { Magnetic } from "@/components/motion-primitives/magnetic";
import { GbButton, GbChip, KineticHeading, RevealWords, type SculptureState } from "@/components/gb";
import { useReducedMotion } from "motion/react";
import { HomeGift } from "./HomeGift";
import { watermarkFont } from "./watermarkFont";

// Conversation starters are prompts the user can send, not products or claims.
const STARTERS = ["A birthday gift for my girlfriend", "Something for my dad who has everything", "A thank-you for a colleague", "An anniversary gift for my wife"];

// The placeholder is shortened as the search surface narrows so it is never clipped. The accessible name stays the full question.
// Desktop (1200px and up) full question; 768 to 1199px "Who are we shopping for?"; below 768px "Who is the gift for?".
const PLACEHOLDERS = ["Who is the gift for?", "Who are we shopping for?", "Who are we finding something special for?"] as const;
function subscribeWidth(cb: () => void) {
  const qs = [window.matchMedia("(min-width: 768px)"), window.matchMedia("(min-width: 1200px)")];
  qs.forEach((q) => q.addEventListener("change", cb));
  return () => qs.forEach((q) => q.removeEventListener("change", cb));
}
const widthTier = () => (window.matchMedia("(min-width: 1200px)").matches ? 2 : window.matchMedia("(min-width: 768px)").matches ? 1 : 0);

/**
 * Homepage hero. Left: headline, description and the ONE conversation starter on the whole page
 * (id `start-conversation`; every other call to action scrolls to it instead of rendering another).
 * Right: the artistic Gift Reveal preview. The sculpture inside it reflects REAL state:
 *  error      GET /api/discover reports the backend as unreachable
 *  listening  the input is focused or has text
 *  thinking   the user submitted and the route to /discover is loading
 *  idle       otherwise
 */
export function HomeHero() {
  const router = useRouter();
  const reduce = useReducedMotion();
  const [text, setText] = useState("");
  const [focused, setFocused] = useState(false);
  const [available, setAvailable] = useState<boolean | null>(null);
  const [pending, startTransition] = useTransition();
  const placeholder = PLACEHOLDERS[useSyncExternalStore(subscribeWidth, widthTier, () => 0)];

  useEffect(() => {
    let live = true;
    fetch("/api/discover", { cache: "no-store" })
      .then((r) => r.json())
      .then((j: { available?: boolean }) => live && setAvailable(!!j.available))
      .catch(() => live && setAvailable(false));
    return () => {
      live = false;
    };
  }, []);

  const state: SculptureState = available === false ? "error" : pending ? "thinking" : focused || text.trim() ? "listening" : "idle";

  function go(e?: FormEvent, value = text) {
    e?.preventDefault();
    const q = value.trim().slice(0, 500);
    startTransition(() => router.push(q ? `/discover?q=${encodeURIComponent(q)}` : "/discover"));
  }

  return (
    <section aria-label="Introduction" className={`relative isolate overflow-hidden ${watermarkFont.variable}`}>
      {/* Typographic watermark: the whole word GIFTBRO as one oversized, translucent serif line (live text). Decorative only.
          Below 1024px: Noto Serif Display 700 at its real width-axis setting 62.5%, 25.4vw (the whole word spans ~97% of the
          viewport width at every size), no letter spacing, no scaleX. From 1024px: the original Bodoni Moda 700 at 24vw,
          -0.04em, 5.5% opacity with the slight edge crop, unchanged. */}
      <span
        aria-hidden="true"
        data-testid="hero-watermark"
        data-watermark=""
        className="pointer-events-none absolute left-1/2 top-[25%] -z-10 -translate-x-1/2 -translate-y-1/2 select-none whitespace-nowrap font-[family-name:var(--font-noto-display),serif] text-[25.4vw] font-bold leading-none tracking-normal text-burgundy/[0.085] [font-stretch:62.5%] sm:top-[46%] sm:text-burgundy/[0.055] lg:top-1/2 lg:font-editorial lg:text-[24vw] lg:tracking-[-0.04em] lg:[font-stretch:100%]"
      >
        GIFTBRO
      </span>

      {/* Mobile order: headline, compact gift, description, ONE starter. From lg: headline, description and starter stack on the left (centred between two spacer rows) and the gift fills the right column. */}
      <div className="mx-auto grid w-full max-w-[1440px] gap-x-4 px-4 pb-10 pt-8 md:px-8 md:pb-16 md:pt-12 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)] lg:grid-rows-[1fr_auto_auto_auto_1fr] xl:px-[72px]">
        <div className="min-w-0 lg:col-start-1 lg:row-start-2">
          <KineticHeading
            as="h1"
            lines={[
              { text: "The art of", className: "font-editorial text-[clamp(2.25rem,7vw,5.75rem)] font-normal italic leading-[1] tracking-[-0.02em] text-burgundy lg:text-[clamp(2.25rem,4.4vw,4.5rem)]" },
              { text: "Giving", className: "-ml-1 font-editorial text-[clamp(5rem,18vw,9rem)] font-extrabold leading-[0.88] tracking-[-0.045em] text-ink md:-ml-2 lg:text-[clamp(5rem,11.5vw,11rem)]" },
              { text: "well.", className: "ml-[22%] mt-3 font-editorial text-[clamp(3rem,8.5vw,6.5rem)] font-medium italic leading-[1] tracking-[-0.03em] text-burgundy md:ml-[28%] md:mt-5 lg:text-[clamp(2.75rem,6vw,5.75rem)]" },
            ]}
            delay={0.1}
          />
        </div>

        {/* The Gift Reveal preview: artwork only (no products, prices or retailers). On phones it is a compact 15.5rem band between headline and description. */}
        <div className="relative mx-auto mb-1 mt-7 h-[15.5rem] w-full max-w-[26rem] min-w-0 sm:mb-2 sm:mt-8 sm:h-[22rem] sm:max-w-[36rem] lg:col-start-2 lg:row-span-5 lg:row-start-1 lg:my-0 lg:h-[38rem] lg:max-w-none lg:self-center">
          <HomeGift state={state} />
        </div>

        <div className="mt-3 max-w-[30rem] md:mt-5 lg:col-start-1 lg:row-start-3 lg:mt-7">
            <RevealWords
              text="Tell GiftBro who the gift is for. It suggests personalised gift ideas, remembers the preferences you approve, and helps you organise and create something thoughtful."
              delay={0.9}
              step={0.023}
              duration={0.3}
              className="text-[1.0625rem] leading-relaxed text-ink md:text-lg"
            />
        </div>

        <div className="min-w-0 lg:col-start-1 lg:row-start-4">
          <form
            id="start-conversation"
            onSubmit={go}
            aria-label="Start a conversation"
            className="mt-5 w-full max-w-[40rem] scroll-mt-28 rounded-[2.125rem] bg-burgundy p-5 text-cream shadow-monolith md:mt-6 md:p-6"
          >
            <div className="flex flex-wrap items-center gap-3 sm:flex-nowrap">
              <input
                id="home-prompt"
                aria-label="Who are we finding something special for?"
                value={text}
                onChange={(e) => setText(e.target.value)}
                onFocus={() => setFocused(true)}
                onBlur={() => setFocused(false)}
                maxLength={500}
                autoComplete="off"
                placeholder={placeholder}
                className="min-h-6 w-full min-w-0 flex-1 basis-full truncate bg-transparent font-editorial text-[1.0625rem] italic leading-snug text-cream placeholder:text-cream/75 focus-visible:outline-offset-8 focus-visible:outline-powder sm:basis-0 sm:text-[1.25rem]"
              />
              <div className="w-full sm:w-auto">
                <Magnetic intensity={reduce ? 0 : 0.35} range={90}>
                  <GbButton type="submit" variant="ai" size="md" disabled={pending} className="w-full sm:w-auto">
                    Start <ArrowRight size={18} aria-hidden />
                  </GbButton>
                </Magnetic>
              </div>
            </div>
            <div className="mt-4 flex flex-wrap gap-2" role="group" aria-label="Conversation starters">
              {STARTERS.map((s) => (
                <GbChip key={s} className="bg-cream/15 text-cream hover:bg-cream/25" onClick={() => go(undefined, s)}>
                  {s}
                </GbChip>
              ))}
            </div>
            <p role="status" aria-live="polite" className="meta mt-3 min-h-4 text-cream/85">
              {available === false
                ? "GiftBro can't reach its search service right now. You can still open the conversation."
                : pending
                  ? "Opening your conversation…"
                  : ""}
            </p>
          </form>
        </div>
      </div>
    </section>
  );
}
