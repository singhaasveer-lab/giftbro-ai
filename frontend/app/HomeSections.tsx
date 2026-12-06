import { Artwork, Eyebrow, GbContainer, Rise, Surface } from "@/components/gb";
import { ArtworkTilt } from "./ArtworkTilt";
import { StartAgain } from "./StartAgain";

/**
 * Homepage sections after the hero. Every statement describes something GiftBro really does today
 * (conversation, one live brief, approved memories, organising and creating). No prices,
 * retailers, ratings, testimonials, statistics or product-like cards appear here.
 */
export function HomeSections() {
  return (
    <>
      {/* How it works: three moments of different size, tone and offset (no equal-card grid) */}
      <GbContainer as="section" aria-label="How GiftBro works" className="py-12 md:py-20">
        <Rise>
          <Eyebrow>How it works</Eyebrow>
          <h2 className="mt-3 max-w-[18ch] font-editorial text-[clamp(2.5rem,6.5vw,5.5rem)] font-semibold leading-[1.02] tracking-[-0.03em] text-burgundy">
            A conversation, <em className="font-medium">not a form.</em>
          </h2>
        </Rise>

        <div className="mt-12 grid gap-5 md:grid-cols-12 md:gap-6">
          <Rise className="md:col-span-7" delay={0.05}>
            <Surface tone="sage" className="h-full p-8 md:p-12">
              <p className="font-editorial text-6xl font-extrabold leading-none tracking-[-0.04em] text-burgundy md:text-8xl">01</p>
              <h3 className="mt-6 font-editorial text-3xl font-semibold leading-tight tracking-[-0.02em] text-burgundy md:text-5xl">Ask only what is missing</h3>
              <p className="mt-4 max-w-[34rem] text-lg leading-relaxed">
                GiftBro asks one short question at a time (who, what occasion, what they enjoy, your budget) and you can skip any of them.
              </p>
            </Surface>
          </Rise>
          <Rise className="md:col-span-5 md:mt-16" delay={0.12}>
            <Surface tone="burgundy-wash" className="h-full p-8 md:p-10">
              <p className="font-editorial text-5xl font-extrabold leading-none tracking-[-0.04em] text-burgundy md:text-7xl">02</p>
              <h3 className="mt-5 font-editorial text-3xl font-semibold leading-tight tracking-[-0.02em] text-burgundy md:text-4xl">Rule things out once</h3>
              <p className="mt-4 text-lg leading-relaxed">
                Say &ldquo;nothing in jewellery&rdquo; and it leaves your brief for good. Change the budget and the ideas follow.
              </p>
            </Surface>
          </Rise>
          <Rise className="md:col-span-8 md:col-start-3 md:-mt-4" delay={0.18}>
            <Surface tone="powder-wash" className="p-8 md:p-12">
              <p className="font-editorial text-5xl font-extrabold leading-none tracking-[-0.04em] text-burgundy md:text-7xl">03</p>
              <h3 className="mt-5 font-editorial text-3xl font-semibold leading-tight tracking-[-0.02em] text-burgundy md:text-5xl">Keep it thoughtful</h3>
              <p className="mt-4 max-w-[38rem] text-lg leading-relaxed">
                With an account, save the preferences you approve and keep gift history, wishlist and occasions together. Turn ideas into a bundle for your budget, or a personal gift concept and message in the Studio.
              </p>
            </Surface>
          </Rise>
        </div>
      </GbContainer>

      {/* Brand artwork, labelled as such */}
      <GbContainer as="section" aria-label="GiftBro artwork" className="py-12 md:py-20">
        <div className="grid items-center gap-10 md:grid-cols-12">
          <Rise className="md:col-span-5">
            <h2 className="font-editorial text-[clamp(2.25rem,5.5vw,4.75rem)] font-semibold leading-[1.04] tracking-[-0.03em] text-burgundy">
              Gifts are <em className="font-medium">about the person.</em>
            </h2>
            <p className="mt-5 max-w-[26rem] text-lg leading-relaxed">
              The brief is built around who they are, what they love and what to avoid, before a single idea is suggested.
            </p>
            <p className="meta mt-6 text-ink">Illustration: GiftBro brand artwork. Not a product.</p>
          </Rise>
          <Rise className="md:col-span-7" delay={0.1}>
            <ArtworkTilt>
              <div className="overflow-hidden rounded-[2.5rem] shadow-monolith">
                <Artwork />
              </div>
            </ArtworkTilt>
          </Rise>
        </div>
      </GbContainer>

      {/* Closing monolith: leads back to the single conversation starter above (it does not render another) */}
      <GbContainer as="section" aria-label="Start" className="py-12 md:py-20">
        <Rise>
          <Surface tone="burgundy" radius="slab" shadow className="relative overflow-hidden px-8 py-14 md:px-16 md:py-24">
            <h2 className="max-w-[14ch] font-editorial text-[clamp(2.75rem,8vw,7rem)] font-semibold leading-[0.98] tracking-[-0.035em]">
              Ready <em className="font-medium">when you are.</em>
            </h2>
            <StartAgain>Back to the conversation starter</StartAgain>
          </Surface>
        </Rise>
      </GbContainer>
    </>
  );
}
