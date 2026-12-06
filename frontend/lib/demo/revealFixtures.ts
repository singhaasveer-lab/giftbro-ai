import type { Recommendation } from "@/lib/discovery-types";

/**
 * DEMO DATA: visual-testing fixtures for the Gift Reveal. Kept out of every production path.
 *
 * - Nothing here is a real product, retailer, price or link. There are deliberately NO offers, NO prices,
 *   NO URLs and NO images, so nothing can be mistaken for a purchasable listing.
 * - Only imported by `app/demo/reveal`, which returns 404 unless the server is started with
 *   GIFTBRO_DEMO_FIXTURES=1.
 */
const comparison = { comparable_offers: 0, lowest: null, highest: null, spread: null, potential_savings: null, best_value: null, note: "DEMO DATA: no retailer offers exist for this fixture." };

export const DEMO_RECOMMENDATIONS: Recommendation[] = ["A", "B", "C"].map((k, i) => ({
  rank: i + 1,
  score: 0,
  reasons: ["DEMO DATA: this line only shows where a real recommendation reason would appear."],
  within_budget: null,
  price_range: null,
  best_price_label: null,
  product: {
    id: `demo-${k.toLowerCase()}`,
    title: `DEMO gift idea ${k}`,
    brand: null,
    description: null,
    image_url: null,
    category: "Demo category",
    offers: [],
    similar: [],
    comparison,
    queries: [],
    is_mock: true,
  },
}));
