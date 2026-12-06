"use client";

import Link from "next/link";
import { useCallback, useId, useRef, useState } from "react";
import { GbButton, GbInput, Surface } from "@/components/gb";
import type { PlanSummary } from "@/lib/discovery-types";
import { formatDate } from "@/lib/calendar";
import type { PlannedOccasion } from "@/lib/planned-occasion";

/**
 * Planning a calendar occasion in the chat. Two states: an offer (arriving from the calendar), which says exactly what would be used and starts
 * nothing until the person chooses; and the active plan, with the other gifting tools one step away. Neither ever searches by itself.
 */
export function PlanPanel({ offer, active, busy, canSearch, onStart, onSearch }: {
  offer: PlannedOccasion | null;
  active: PlanSummary | null;
  busy: boolean;
  canSearch: boolean;
  onStart: (useProfile: boolean, budget?: number) => void;
  onSearch: () => void;
}) {
  const [budget, setBudget] = useState("");
  const [problem, setProblem] = useState("");
  const help = useId();
  // After the person starts (or searches), the button they pressed disappears: focus moves to the active plan when it is shown.
  const moveFocus = useRef(false);
  const plan = useCallback((el: HTMLElement | null) => {
    if (el && moveFocus.current) {
      moveFocus.current = false;
      el.focus();
    }
  }, []);
  const start = (useProfile: boolean) => {
    const t = budget.replace(/[₹,\s]/g, "");
    if (t && (!/^\d+$/.test(t) || Number(t) < 100)) return setProblem("Enter a budget of at least ₹100, or leave it empty.");
    setProblem("");
    moveFocus.current = true;
    onStart(useProfile, t ? Number(t) : undefined);
  };
  if (offer && active?.occasion_id !== offer.id) {
    const who = offer.recipientName;
    return (
      <section aria-labelledby="plan-offer-h" data-testid="plan-offer">
        <Surface tone="powder-wash" radius="slab" className="space-y-3 p-5 md:p-6">
          <h2 id="plan-offer-h" className="font-editorial text-2xl font-semibold text-burgundy">Plan a gift: {offer.title}</h2>
          <p className="text-[0.9375rem] text-ink">
            {offer.date ? `${formatDate(offer.date)}. ` : ""}Starting opens a new conversation with the occasion filled in. Nothing is searched until you ask.
          </p>
          {who && (
            <p className="text-[0.9375rem] text-ink" data-testid="plan-explains">
              With {who}&apos;s saved profile, GiftBro uses their relationship and traits, any notes you approved while memory is on, and their gift history (to point out repeats) for this conversation only. Without it, nothing saved about {who} is used. Saved details are never sent to an AI model.
            </p>
          )}
          <label className="block text-sm font-bold text-ink">
            Budget in ₹ (optional)
            <GbInput inputMode="numeric" value={budget} onChange={(e) => setBudget(e.target.value)} aria-invalid={!!problem} aria-describedby={problem ? help : undefined} className="mt-1 bg-cream" data-testid="plan-budget" />
          </label>
          {problem && <p id={help} role="alert" className="text-[0.875rem] font-bold text-burgundy">{problem}</p>}
          <div className="flex flex-wrap gap-2">
            {who && <GbButton variant="primary" disabled={busy} onClick={() => start(true)} data-testid="plan-with-profile">Start with {who}&apos;s saved profile</GbButton>}
            <GbButton variant={who ? "secondary" : "primary"} disabled={busy} onClick={() => start(false)} data-testid="plan-without-profile">{who ? "Start without it" : "Start planning"}</GbButton>
          </div>
        </Surface>
      </section>
    );
  }
  if (!active) return null;
  const link = "font-bold text-burgundy underline underline-offset-4";
  return (
    <section ref={plan} tabIndex={-1} aria-label="Occasion being planned" data-testid="plan-active">
      <Surface tone="powder-wash" radius="slab" className="space-y-2 p-4 md:p-5">
        <p className="text-ink"><strong>Planning:</strong> {active.title}{active.date ? ` · ${formatDate(active.date)}` : ""}{active.recipient_name ? ` · for ${active.recipient_name}` : ""}</p>
        <p className="text-[0.9375rem] text-ink">
          <Link href={`/bundler?plan=${active.occasion_id}`} className={link}>Build a bundle</Link>{" · "}
          <Link href={`/studio?plan=${active.occasion_id}`} className={link}>Design a concept</Link>{" · "}
          <Link href={`/dashboard?tab=calendar&occasion=${active.occasion_id}`} className={link}>Past gifts, wishlist and record a gift</Link>
        </p>
        {canSearch && <GbButton size="sm" variant="primary" disabled={busy} onClick={(e) => { e.currentTarget.closest("section")?.focus(); onSearch(); }} data-testid="plan-search">Search for ideas now</GbButton>}
      </Surface>
    </section>
  );
}
