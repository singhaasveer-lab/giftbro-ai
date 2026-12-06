import type { BundleItem, BundleTotals } from "./account-client";

/** Money in these screens is whole rupees typed or shown by people; it is stored as paise. Allocations are SUGGESTED shares of a budget, never prices. */
export const inr = (minor: number) => new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: minor % 100 === 0 ? 0 : 2 }).format(minor / 100);

/** "1,250" or "₹1250" to paise; null for blank; undefined when it is not a valid non-negative amount. */
export function toMinor(text: string): number | null | undefined {
  const t = text.replace(/[₹,\s]/g, "");
  if (!t) return null;
  if (!/^\d{1,8}(\.\d{1,2})?$/.test(t)) return undefined;
  return Math.round(parseFloat(t) * 100);
}

/** The same arithmetic the server applies on every save: each gift counts at the confirmed amount, else the price the person entered, else the suggested share. */
export function bundleTotals(items: BundleItem[], budget_minor: number): BundleTotals {
  let total = 0;
  const basis: string[] = [];
  for (const i of items) {
    if (i.confirmed_minor != null) {
      total += i.confirmed_minor;
      basis.push("confirmed");
    } else if (i.own_price_minor != null) {
      total += i.own_price_minor;
      basis.push("your price");
    } else {
      total += i.allocation_minor;
      basis.push("suggested");
    }
  }
  const sum = (f: (i: BundleItem) => number | null) => items.reduce((a, i) => a + (f(i) ?? 0), 0);
  return {
    budget_minor,
    total_minor: total,
    suggested_total_minor: sum((i) => i.allocation_minor),
    own_prices_total_minor: sum((i) => i.own_price_minor),
    confirmed_total_minor: sum((i) => i.confirmed_minor),
    basis,
    within_budget: total <= budget_minor,
    over_by_minor: Math.max(0, total - budget_minor),
    remaining_minor: Math.max(0, budget_minor - total),
    note: "The total counts each gift at the amount you confirmed, else the price you entered, else GiftBro's suggested share of your budget. Suggested amounts are estimates, not prices.",
  };
}

/** What goes to the server: only the fields a bundle line may carry. */
export const cleanItems = (items: BundleItem[]): BundleItem[] =>
  items.map((i) => ({
    kind: i.kind, title: i.title, category: i.category, why: i.why, allocation_minor: i.allocation_minor,
    own_price_minor: i.own_price_minor, confirmed_minor: i.confirmed_minor, wishlist_item_id: i.wishlist_item_id,
    ...(i.generated_title ? { generated_title: i.generated_title } : {}),
  }));
