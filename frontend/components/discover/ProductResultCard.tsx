"use client";

import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import { Bookmark, ExternalLink, Scale, Search } from "lucide-react";
import { GbButton, GbExternalLink, GbTag, PriceTicker, ProductMedia, Surface } from "@/components/gb";
import { PriceBands } from "./PriceBands";
import { rupees, type Offer, type Product, type Recommendation } from "@/lib/discovery-types";
import { cn } from "@/lib/utils";
import { gbTransition } from "@/lib/motion-tokens";
import { toggleWish, useWishlist } from "@/lib/wishlist";

/** Kept for existing imports: the price comparison is now the banded editorial layout. */
export { PriceBands as PriceCompareTable };

function visitOffer(p: Product): Offer | null {
  const c = p.comparison;
  const candidates = [c.lowest, c.best_value, ...p.offers].filter((o): o is Offer => !!o);
  return candidates.find((o) => o.url && !o.is_mock) ?? null;
}

/**
 * A recommended product. `featured` renders the large lead result (image beside text on wide screens);
 * the others are compact. All data (price, retailer, reasons, image, links) comes from the backend response.
 * The image is a retailer image and is labelled with its source; mock listings say "Sample data".
 */
export function ProductResultCard({
  rec,
  index,
  featured = false,
  onAlternatives,
  compareSelected,
  onToggleCompare,
}: {
  rec: Recommendation;
  index: number;
  featured?: boolean;
  onAlternatives: () => void;
  compareSelected: boolean;
  onToggleCompare: () => void;
}) {
  const p = rec.product;
  const [open, setOpen] = useState(false);
  const saved = useWishlist().some((w) => w.name === p.title);
  const best = p.comparison.lowest ?? p.offers.find((o) => o.selling_price) ?? null;
  const visit = visitOffer(p);
  const multi = p.comparison.comparable_offers >= 2;
  const source = p.is_mock ? "Sample data" : (best?.retailer ?? "retailer");
  const price = rupees(best?.selling_price);

  return (
    <motion.div
      data-enter=""
      layout
      initial={{ opacity: 0, y: 28 }}
      animate={{ opacity: 1, y: 0, transition: { ...gbTransition.complex, delay: index * 0.08 } }}
      exit={{ opacity: 0, scale: 0.97, transition: gbTransition.micro }}
      className={cn("h-full", featured && "md:col-span-2")}
    >
      <Surface tone={featured ? "powder-wash" : "sage"} radius="slab" lift className="flex h-full flex-col overflow-hidden">
        <div className={cn("flex h-full flex-col", featured && "md:flex-row")}>
          <div className={cn("relative", featured ? "md:w-[44%]" : "")}>
            <ProductMedia src={p.image_url} alt={p.title} source={source} className={cn("aspect-[4/3] w-full", featured && "md:aspect-auto md:h-full md:min-h-[22rem]")} />
            <span className="absolute left-4 top-4 grid h-10 min-w-10 place-items-center rounded-full bg-burgundy px-3 text-sm font-bold text-cream">#{rec.rank}</span>
            {p.is_mock && <GbTag tone="wash" className="absolute right-4 top-4">Mock data</GbTag>}
          </div>

          <div className="flex flex-1 flex-col gap-4 p-6 md:p-8">
            <div>
              {p.brand && <p className="label-caps text-[0.6875rem] text-ink/80">{p.brand}</p>}
              <h3 className={cn("font-display font-semibold leading-tight tracking-[-0.02em] text-burgundy", featured ? "mt-1 text-3xl md:text-[2.5rem]" : "mt-1 line-clamp-2 text-2xl")}>{p.title}</h3>
            </div>

            <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
              {price ? (
                <PriceTicker value={price} className={cn("font-editorial font-semibold text-burgundy", featured ? "text-4xl md:text-5xl" : "text-3xl")} />
              ) : (
                <span className="text-lg">Price not provided</span>
              )}
              {best && <span className="text-[0.9375rem] text-ink/85">{p.is_mock ? "sample price from a test adapter, not a retailer" : `at ${best.retailer}`}</span>}
            </div>

            <div className="flex flex-wrap gap-1.5">
              {rec.price_range && multi && <GbTag>Range {rec.price_range}</GbTag>}
              {rec.best_price_label && <GbTag tone="powder">{p.is_mock ? "Lowest sample price (test adapter)" : rec.best_price_label}</GbTag>}
              {rec.within_budget && <GbTag>Within budget</GbTag>}
              <GbTag>{p.is_mock ? `${p.offers.length} test listing${p.offers.length === 1 ? "" : "s"}` : `${p.offers.length} retailer${p.offers.length === 1 ? "" : "s"}`}</GbTag>
            </div>

            <ul className="space-y-1.5 text-[0.9375rem] leading-relaxed text-ink">
              {rec.reasons.slice(0, featured ? 4 : 3).map((r) => (
                <li key={r} className="flex gap-2.5">
                  <span aria-hidden className="mt-2.5 h-1.5 w-1.5 shrink-0 rounded-full bg-burgundy" />
                  {r}
                </li>
              ))}
            </ul>

            <div className="mt-auto flex flex-wrap gap-2 pt-1">
              <GbButton size="sm" variant="secondary" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
                <Scale size={14} aria-hidden /> {open ? "Hide prices" : "Compare prices"}
              </GbButton>
              {visit ? (
                <GbExternalLink size="sm" href={visit.url!}>
                  Visit {visit.retailer} <ExternalLink size={14} aria-hidden />
                </GbExternalLink>
              ) : (
                <GbButton size="sm" disabled title="No verified retailer link is available for this item">Link unavailable</GbButton>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-1 text-[0.8125rem] font-semibold">
              <button
                aria-pressed={saved}
                onClick={() => toggleWish({ name: p.title, category: p.category ?? "Gift", price: Math.round((best?.selling_price?.amount_minor ?? 0) / 100) })}
                className="inline-flex min-h-10 items-center gap-1.5 rounded-full px-3 py-1.5 text-ink transition-colors duration-[140ms] hover:bg-cream/60"
              >
                <Bookmark size={14} className={saved ? "fill-burgundy text-burgundy" : ""} aria-hidden />
                {saved ? "Saved" : "Save"}
              </button>
              <button onClick={onAlternatives} className="inline-flex min-h-10 items-center gap-1.5 rounded-full px-3 py-1.5 text-ink transition-colors duration-[140ms] hover:bg-cream/60">
                <Search size={14} aria-hidden /> Find alternatives
              </button>
              <label className="ml-auto inline-flex min-h-10 cursor-pointer items-center gap-2 rounded-full px-3 py-1.5 text-ink transition-colors duration-[140ms] hover:bg-cream/60">
                <input type="checkbox" checked={compareSelected} onChange={onToggleCompare} className="h-4 w-4 accent-burgundy" />
                Compare
              </label>
            </div>
          </div>
        </div>

        <AnimatePresence initial={false}>
          {open && (
            <motion.div data-enter="" data-expand=""
              initial={{ height: 0, opacity: 0 }}
              animate={{ height: "auto", opacity: 1, transition: gbTransition.standard }}
              exit={{ height: 0, opacity: 0, transition: gbTransition.micro }}
              className="overflow-hidden"
            >
              <div className="bg-cream/70 p-4 md:p-6">
                <PriceBands product={p} />
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </Surface>
    </motion.div>
  );
}
