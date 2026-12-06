"use client";

import { motion } from "motion/react";
import { rupees, type Recommendation } from "@/lib/discovery-types";
import { cn } from "@/lib/utils";
import { gb } from "@/lib/motion-tokens";

const TONES = ["bg-powder-wash", "bg-sage-wash", "bg-burgundy-wash"] as const;

/**
 * The first recommendations, appearing one after another. Everything shown (title, price, retailer or
 * "Sample data" label) is read from the backend recommendation; nothing is invented. A missing price
 * says so instead of showing a number. Compact on phones (title and source left, price right) so the
 * whole reveal fits on one screen.
 */
export function RevealCards({ recs, show, instant, snap = false, demo = false }: { recs: Recommendation[]; show: boolean; instant: boolean; snap?: boolean; demo?: boolean }) {
  const items = recs.slice(0, 3);
  return (
    <ol className="grid w-full max-w-4xl gap-2 sm:grid-cols-3 sm:gap-3" aria-label="Top recommendations" data-testid="reveal-cards">
      {items.map((r, i) => {
        const p = r.product;
        const best = p.comparison.lowest ?? p.offers.find((o) => o.selling_price) ?? null;
        const price = rupees(best?.selling_price);
        const source = demo ? "Demo data" : p.is_mock ? "Sample data" : (best?.retailer ?? "Retailer");
        return (
          <motion.li
            key={p.id}
            className={cn("grid grid-cols-[1fr_auto] items-center gap-x-3 rounded-plane p-3.5 text-left shadow-soft sm:block sm:p-5", TONES[i % 3])}
            initial={snap ? false : instant ? { opacity: 0 } : { opacity: 0, y: 34, rotateX: -18, scale: 0.97 }}
            animate={show ? { opacity: 1, y: 0, rotateX: 0, scale: 1 } : undefined}
            transition={snap ? { duration: 0 } : instant ? { duration: gb.duration.micro } : { duration: gb.duration.complex, ease: gb.ease, delay: i * 0.32 }}
            style={{ transformPerspective: 900 }}
          >
            <div className="min-w-0">
              <p className="meta flex items-center gap-2 text-ink sm:justify-between">
                <span>#{r.rank}</span>
                {demo && <span className="label-caps rounded-full bg-burgundy px-2.5 py-0.5 text-[0.625rem] text-cream">DEMO DATA</span>}
              </p>
              <p className="mt-0.5 line-clamp-1 font-display text-lg font-semibold leading-snug tracking-[-0.01em] text-burgundy sm:mt-1 sm:line-clamp-2 sm:text-xl">{p.title}</p>
              <p className="meta mt-0.5 text-ink sm:hidden">{source}</p>
            </div>
            <p className="font-editorial text-xl font-semibold text-burgundy tnum sm:mt-2 sm:text-2xl">{price ?? <span className="font-ui text-sm font-normal text-ink">{demo ? "No price (demo)" : "Price not provided"}</span>}</p>
            <p className="meta mt-1 hidden text-ink sm:block">{source}</p>
          </motion.li>
        );
      })}
    </ol>
  );
}
