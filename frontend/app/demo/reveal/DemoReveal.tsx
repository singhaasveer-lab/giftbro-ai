"use client";

import { useEffect, useState } from "react";
import { GiftReveal, ReplayRevealButton } from "@/components/gift/GiftReveal";
import { ProductResultCard } from "@/components/discover/ProductResultCard";
import { GbContainer } from "@/components/gb";
import { DEMO_RECOMMENDATIONS } from "@/lib/demo/revealFixtures";

export function DemoReveal() {
  // Mounted after hydration (like the real flow, where it starts after a fetch) so it cannot cause a server/client mismatch.
  const [reveal, setReveal] = useState(false);
  const [explored, setExplored] = useState(false);
  // eslint-disable-next-line react-hooks/set-state-in-effect -- deliberate: flips after hydration so server and client HTML match
  useEffect(() => setReveal(true), []);
  return (
    <GbContainer className="py-10 md:py-14">
      <GiftReveal
        demo
        active={reveal}
        ready
        recommendations={DEMO_RECOMMENDATIONS}
        onDone={() => {
          setReveal(false);
          setExplored(true);
        }}
      />
      <p className="label-caps inline-block rounded-full bg-burgundy px-4 py-1.5 text-[0.75rem] text-cream" data-testid="demo-page-banner">
        DEMO DATA: visual testing of the gift reveal only
      </p>
      <h1 className="mt-4 font-editorial text-5xl font-semibold tracking-[-0.03em] text-burgundy">Demo results</h1>
      <p className="mt-2 max-w-xl text-base text-ink">These are fixtures. No product, retailer, price or link on this page is real.</p>
      {explored && (
        <div className="mt-8 space-y-6" data-testid="demo-results">
          <div className="flex flex-wrap items-baseline gap-x-4 gap-y-2">
            <h2 tabIndex={-1} data-focus-fallback className="font-editorial text-4xl font-semibold tracking-[-0.03em] text-burgundy outline-none">Recommendations</h2>
            <ReplayRevealButton onClick={() => setReveal(true)} disabled={reveal} />
          </div>
          <div className="grid gap-6 md:grid-cols-2">
            {DEMO_RECOMMENDATIONS.map((r, i) => (
              <div key={r.product.id} className="relative">
                <span className="label-caps absolute left-6 top-0 z-10 -translate-y-1/2 rounded-full bg-burgundy px-3 py-1 text-[0.625rem] text-cream">DEMO DATA</span>
                <ProductResultCard rec={r} index={i} featured={i === 0} onAlternatives={() => {}} compareSelected={false} onToggleCompare={() => {}} />
              </div>
            ))}
          </div>
        </div>
      )}
    </GbContainer>
  );
}
