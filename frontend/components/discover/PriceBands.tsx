"use client";

import { motion, useReducedMotion } from "motion/react";
import { ExternalLink } from "lucide-react";
import { GbExternalLink, GbTag, PriceTicker } from "@/components/gb";
import { rupees, type Offer, type Product } from "@/lib/discovery-types";
import { cn } from "@/lib/utils";
import { gb, gbTransition } from "@/lib/motion-tokens";

export function ago(iso: string): string {
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} d ago`;
}

const AVAIL: Record<string, string> = { in_stock: "In stock", out_of_stock: "Out of stock", unknown: "Not provided" };

/**
 * Signature animation 3: Editorial live price comparison.
 *
 * Banded rows without rules. Every figure comes from the backend's offers for this product:
 * the row for the lowest verified price takes a Powder fill and a "Lowest" badge, rows enter one after
 * another as the retailer results arrive, prices appear through the PriceTicker (no count-up from zero,
 * so no number that is not a real price is ever shown), and each row shows when it was checked.
 * Only EXACT matches are compared; "similar" items are listed separately and labelled.
 * A real <table> is kept for assistive technology; rows are restyled as bands.
 */
export function PriceBands({ product }: { product: Product }) {
  const reduce = useReducedMotion();
  const lowest = product.comparison.lowest;
  const rows = [...product.offers, ...product.similar];
  const savings = product.comparison.potential_savings;

  return (
    <div role="region" aria-label={`Retailer offers for ${product.title}`} className="space-y-3" data-testid="price-bands">
      <table className="w-full border-separate border-spacing-y-2 text-left text-[0.9375rem] max-md:block">
        <caption className="sr-only">Retailer offers. The lowest verified price is highlighted.</caption>
        <thead className="max-md:sr-only">
          <tr>
            {["Retailer", "Listed price", "With offer", "Shipping", "Availability", "Last checked", "Link"].map((h) => (
              <th key={h} scope="col" className="label-caps px-4 pb-1 text-[0.6875rem] text-ink/80">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="max-md:block">
          {rows.map((o: Offer, i) => {
            const isLowest = !!lowest && o.match === "exact" && o.provider === lowest.provider && o.provider_item_id === lowest.provider_item_id;
            const cell = "px-4 py-3.5 first:rounded-l-plane last:rounded-r-plane max-md:flex max-md:items-baseline max-md:justify-between max-md:gap-4 max-md:rounded-none max-md:px-5 max-md:py-1.5 max-md:first:pt-4 max-md:last:pb-4";
            return (
              <motion.tr
                key={`${o.provider}-${o.provider_item_id}-${o.match}`}
                initial={reduce ? { opacity: 0 } : { opacity: 0, y: 14 }}
                animate={{ opacity: 1, y: 0, transition: reduce ? { duration: gb.duration.micro } : { ...gbTransition.complex, delay: i * 0.09 } }}
                data-lowest={isLowest || undefined}
                className={cn(
                  "group max-md:mb-2 max-md:block max-md:rounded-plane",
                  isLowest ? "bg-powder shadow-soft [&>*]:bg-powder" : i % 2 ? "bg-sage-wash/55 [&>*]:bg-sage-wash/55" : "bg-sage-wash [&>*]:bg-sage-wash",
                )}
              >
                <th scope="row" className={cn(cell, "font-semibold text-ink")}>
                  <span className="flex flex-wrap items-center gap-2">
                    {o.is_mock ? (
                      <span className="flex flex-col">
                        <span>Test adapter</span>
                        <span className="meta text-ink/80">{o.retailer}, not a retailer</span>
                      </span>
                    ) : (
                      o.retailer
                    )}
                    {isLowest && <GbTag tone="burgundy">{o.is_mock ? "Lowest (test data)" : "Lowest"}</GbTag>}
                    {o.match === "similar" && <GbTag tone="wash">Similar item</GbTag>}
                    {o.is_mock && <GbTag tone="wash">Mock</GbTag>}
                  </span>
                </th>
                <td className={cell} data-label="Listed price">
                  <span className="md:hidden label-caps text-[0.6875rem] text-ink/80">Price</span>
                  <span>
                    <PriceTicker value={rupees(o.selling_price) ?? "Not provided"} className={cn("font-editorial text-xl font-semibold text-burgundy", !o.selling_price && "!font-ui !text-base !font-normal text-ink")} />
                    {o.listed_price && o.selling_price && o.listed_price.amount_minor > o.selling_price.amount_minor && (
                      <span className="ml-2 text-sm text-ink/75 line-through">{rupees(o.listed_price)}</span>
                    )}
                  </span>
                </td>
                <td className={cell} data-label="With offer">
                  <span className="md:hidden label-caps text-[0.6875rem] text-ink/80">With offer</span>
                  <span className="tnum">
                    {o.offer_price ? <>{rupees(o.offer_price)}<span className="block text-xs text-ink/75">offer conditions apply</span></> : "None provided"}
                  </span>
                </td>
                <td className={cell} data-label="Shipping">
                  <span className="md:hidden label-caps text-[0.6875rem] text-ink/80">Shipping</span>
                  <span className="tnum">{o.shipping ? (o.shipping.amount_minor === 0 ? "Free" : rupees(o.shipping)) : "Not provided"}</span>
                </td>
                <td className={cell} data-label="Availability">
                  <span className="md:hidden label-caps text-[0.6875rem] text-ink/80">Availability</span>
                  <span>{AVAIL[o.availability] ?? "Not provided"}</span>
                </td>
                <td className={cell} data-label="Last checked" title={new Date(o.last_checked).toLocaleString()}>
                  <span className="md:hidden label-caps text-[0.6875rem] text-ink/80">Checked</span>
                  <span className="meta">
                    {ago(o.last_checked)}
                    {o.stale && <span className="block text-burgundy">stale</span>}
                  </span>
                </td>
                <td className={cell}>
                  {o.url && !o.is_mock ? (
                    <GbExternalLink href={o.url} variant={isLowest ? "primary" : "secondary"} size="sm">
                      Visit <ExternalLink size={13} aria-hidden />
                    </GbExternalLink>
                  ) : (
                    <span className="text-ink/75">{o.is_mock ? "Mock listing" : "Unavailable"}</span>
                  )}
                </td>
              </motion.tr>
            );
          })}
        </tbody>
      </table>
      {product.is_mock ? (
        <p className="text-[0.875rem] leading-relaxed text-ink/85" data-testid="test-data-note">
          Sample prices from development test adapters. They are not real retailer prices, and nothing here can be bought.
        </p>
      ) : (
        <p className="text-[0.875rem] leading-relaxed text-ink/85">
          {product.comparison.note}
          {savings && product.comparison.comparable_offers >= 2 && (
            <> Potential saving across identical listings: <strong className="tnum">{rupees(savings)}</strong>.</>
          )}{" "}
          Final price and stock are confirmed on the retailer&apos;s site.
        </p>
      )}
    </div>
  );
}
