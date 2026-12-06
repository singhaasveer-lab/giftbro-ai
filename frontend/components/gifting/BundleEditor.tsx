"use client";

import { useId, useRef, useState } from "react";
import { GbButton, GbInput, GbTag, Surface } from "@/components/gb";
import type { BundleItem } from "@/lib/account-client";
import { bundleTotals, inr, toMinor } from "@/lib/bundle-math";

/** A person's own price / confirmed amount for one gift: whole rupees, committed as they type once it is valid. Blank clears it. */
function MoneyField({ label, gift, value, onCommit, testId }: { label: string; gift: string; value: number | null; onCommit: (v: number | null) => void; testId: string }) {
  const [bad, setBad] = useState(false);
  const problem = useId();
  return (
    <div>
      <label className="block text-[0.8125rem] font-bold text-ink">
        {label}
        <GbInput
          inputMode="decimal"
          defaultValue={value == null ? "" : String(value / 100)}
          placeholder="optional"
          data-testid={testId}
          aria-label={`${label} for ${gift}`}
          aria-invalid={bad}
          aria-describedby={bad ? problem : undefined}
          className="mt-1 bg-cream py-2.5"
          onChange={(e) => {
            const m = toMinor(e.target.value);
            setBad(m === undefined);
            if (m !== undefined) onCommit(m);
          }}
        />
      </label>
      {bad && <p id={problem} role="alert" className="mt-1 px-2 text-[0.8125rem] font-bold text-burgundy">Use a number such as 450 or 450.50. The total still uses the last valid amount.</p>}
    </div>
  );
}

/**
 * The gifts in a bundle, with the arithmetic shown honestly. Three different amounts exist and are never merged:
 *   - SUGGESTED: GiftBro's share of the budget for that gift (an estimate, not a price),
 *   - YOUR PRICE: what the person typed after looking at the real thing,
 *   - CONFIRMED: what they say they actually paid.
 * "Within budget" is shown only when the counted total really is within the budget.
 */
export function BundleEditor({
  items,
  budgetMinor,
  onChange,
  onReplace,
  replacing = null,
  version = 0,
  titleId = "bundle-total",
}: {
  items: BundleItem[];
  budgetMinor: number;
  onChange: (items: BundleItem[]) => void;
  onReplace?: (index: number) => void;
  replacing?: number | null;
  /** Change this when the gifts are replaced wholesale (a rebuild or a swap), so the price fields start fresh. */
  version?: number;
  titleId?: string;
}) {
  const [bump, setBump] = useState(0); // a removal shifts every later gift up one place: restart their price fields
  const listRef = useRef<HTMLUListElement>(null);
  const totals = bundleTotals(items, budgetMinor);
  const set = (i: number, patch: Partial<BundleItem>) => onChange(items.map((it, n) => (n === i ? { ...it, ...patch } : it)));
  return (
    <div className="space-y-5">
      <ul ref={listRef} className="space-y-4" data-testid="bundle-items">
        {items.map((it, i) => (
          <li key={`${version}-${bump}-${i}`}>
            <Surface tone="sage" radius="slab" className="space-y-4 p-5 md:p-6" data-testid="bundle-item">
              <div className="flex flex-wrap items-center gap-2">
                <GbTag tone="sage" className="bg-cream">{it.kind === "wishlist" ? "From your wishlist" : it.kind === "studio" ? "Studio component" : it.kind === "custom" ? "Your own" : "Idea"}</GbTag>
                {it.category && <GbTag tone="wash">{it.category}</GbTag>}
                <span className="ml-auto text-[0.9375rem] font-bold text-burgundy" data-testid="bundle-item-allocation">Suggested: {inr(it.allocation_minor)}</span>
              </div>
              <label className="block text-[0.8125rem] font-bold text-ink">
                Gift
                <GbInput value={it.title} maxLength={120} onChange={(e) => set(i, { title: e.target.value })} aria-label={`Gift ${i + 1} title`} data-testid="bundle-item-title" className="mt-1 bg-cream py-2.5" />
              </label>
              {it.why.length > 0 && (
                <ul className="space-y-1 text-[0.9375rem] text-ink">
                  {it.why.map((w) => (
                    <li key={w} className="flex gap-2.5"><span aria-hidden className="mt-2.5 h-1.5 w-1.5 shrink-0 rounded-full bg-burgundy" />{w}</li>
                  ))}
                </ul>
              )}
              {it.repeat_note && <p role="note" data-testid="bundle-repeat-note" className="rounded-plane bg-cream px-4 py-3 text-[0.9375rem] text-ink"><span className="font-bold text-burgundy">Looks like a repeat. </span>{it.repeat_note}</p>}
              <div className="grid gap-3 sm:grid-cols-2">
                <MoneyField label="Price you found (₹)" gift={it.title} value={it.own_price_minor} onCommit={(v) => set(i, { own_price_minor: v })} testId="bundle-item-price" />
                <MoneyField label="Amount you paid (₹)" gift={it.title} value={it.confirmed_minor} onCommit={(v) => set(i, { confirmed_minor: v })} testId="bundle-item-confirmed" />
              </div>
              <div className="flex flex-wrap gap-2">
                {onReplace && (
                  <GbButton variant="secondary" size="sm" className="bg-cream" disabled={replacing !== null} onClick={() => onReplace(i)} aria-label={`Replace ${it.title} with a different gift`} data-testid="bundle-item-replace">
                    {replacing === i ? "Finding another…" : "Replace this gift"}
                  </GbButton>
                )}
                {items.length > 1 && (
                  <GbButton variant="quiet" size="sm" onClick={() => {
                    setBump((b) => b + 1);
                    onChange(items.filter((_, n) => n !== i));
                    // move to the gift that took this place (or the new last one), once it is on screen
                    requestAnimationFrame(() => requestAnimationFrame(() => listRef.current?.querySelectorAll<HTMLInputElement>('[data-testid="bundle-item-title"]')[Math.min(i, items.length - 2)]?.focus()));
                  }} aria-label={`Remove ${it.title} from the bundle`} data-testid="bundle-item-remove">Remove</GbButton>
                )}
              </div>
            </Surface>
          </li>
        ))}
      </ul>

      <Surface tone={totals.within_budget ? "powder-wash" : "burgundy-wash"} radius="slab" className="space-y-2 p-5 md:p-6" data-testid="bundle-totals" role="status" aria-live="polite" aria-labelledby={titleId}>
        <h3 id={titleId} className="font-bold text-ink">
          Counted total {inr(totals.total_minor)} of {inr(totals.budget_minor)}
        </h3>
        <p className="text-[0.9375rem] font-semibold text-burgundy" data-testid="bundle-budget-status">
          {totals.within_budget ? `Within your budget (${inr(totals.remaining_minor)} left)` : `Over your budget by ${inr(totals.over_by_minor)}`}
        </p>
        <dl className="grid gap-x-6 gap-y-1 text-[0.9375rem] text-ink sm:grid-cols-3">
          <div><dt className="font-bold">Suggested shares</dt><dd data-testid="total-suggested">{inr(totals.suggested_total_minor)}</dd></div>
          <div><dt className="font-bold">Prices you entered</dt><dd data-testid="total-own">{inr(totals.own_prices_total_minor)}</dd></div>
          <div><dt className="font-bold">Amounts you paid</dt><dd data-testid="total-confirmed">{inr(totals.confirmed_total_minor)}</dd></div>
        </dl>
        <p className="text-[0.8125rem] text-ink/80">{totals.note}</p>
      </Surface>
    </div>
  );
}
