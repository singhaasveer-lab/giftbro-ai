"use client";

import { Trash2 } from "lucide-react";
import { Surface } from "@/components/gb";
import { formatINR } from "@/lib/utils";
import { toggleWish, useWishlist } from "@/lib/wishlist";

/** Gifts hearted while browsing. They live in THIS browser only (no account needed); shared, account-backed wishlists come later. */
export function SavedGifts() {
  const items = useWishlist();
  return (
    <section aria-labelledby="saved-h" data-testid="saved-gifts">
      <h2 id="saved-h" className="font-editorial text-2xl font-semibold text-burgundy">Saved gifts</h2>
      <p className="mt-2 text-[0.9375rem] text-ink/80">Kept in this browser only, and removed when you sign out.</p>
      {items.length === 0 ? (
        <p className="mt-4 rounded-plane bg-sage-wash p-5 text-ink">Nothing saved yet. Tap the heart on any gift idea to keep it here.</p>
      ) : (
        <ul className="mt-4 grid gap-3 sm:grid-cols-2">
          {items.map((w) => (
            <li key={w.name}>
              <Surface tone="sage" radius="plane" className="flex items-center justify-between gap-3 p-4">
                <div className="min-w-0">
                  <p className="truncate font-bold text-ink">{w.name}</p>
                  <p className="text-[0.9375rem] text-ink/80">{w.category} · {formatINR(w.price)}</p>
                </div>
                <button type="button" aria-label={`Remove ${w.name}`} onClick={() => toggleWish(w)} className="rounded-full p-2.5 text-burgundy hover:bg-sage/35"><Trash2 size={18} aria-hidden /></button>
              </Surface>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
