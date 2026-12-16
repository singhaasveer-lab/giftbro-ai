"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Eyebrow, GbButton, GbContainer, GbInput, Surface } from "@/components/gb";
import { ArrowSelect, ChoiceField, OCCASIONS, RELATIONSHIPS, STYLES, BUDGETS } from "./ChoiceField";
import { BundleEditor } from "@/components/gifting/BundleEditor";
import { Field, Notice, errorText } from "@/app/dashboard/ui";
import { account, type BundleItem, type Recipient } from "@/lib/account-client";
import { cleanItems, inr } from "@/lib/bundle-math";
import { readConversationId } from "@/lib/conversation-id";
import { toolCall } from "@/lib/discover-tools";
import { usePlannedOccasion } from "@/lib/planned-occasion";

type Spec = { budget: number; size: number; occasion: string | null; relationship: string | null; interests: string[]; styles: string[]; exclusions: string[]; recipient_id: string | null };
type Built = { name: string; occasion: string | null; budget_minor: number; size: number; items: BundleItem[]; warnings: string[]; note: string; recipient_label: string | null; spec?: Spec; budget_defaulted?: boolean };

const list = (t: string) => t.split(/[,;\n]/).map((x) => x.trim()).filter(Boolean).slice(0, 12);

/**
 * Gift Bundler. Builds a few complementary gift IDEAS for one budget. Works without an account (you describe the person); with an account you can
 * pick a saved recipient, which brings in their approved profile, saved exclusions, gift history and wishlist. Amounts are suggested shares of the
 * budget, never prices.
 */
export function BundlerApp() {
  const [recipients, setRecipients] = useState<Recipient[]>([]);
  const [signedIn, setSignedIn] = useState(false);
  const [f, setF] = useState({ recipient: "", budget: "3000", size: "3", occasion: "", relationship: "", interests: "", styles: "", exclusions: "", wishlist: true });
  const [built, setBuilt] = useState<Built | null>(null);
  const [items, setItems] = useState<BundleItem[]>([]);
  const [name, setName] = useState("");
  const [variant, setVariant] = useState(0);
  const [version, setVersion] = useState(0);
  const [busy, setBusy] = useState(false);
  const [replacing, setReplacing] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const steps = useRef(0);
  const budgetRef = useRef<HTMLInputElement>(null);
  const planned = usePlannedOccasion();
  const [applied, setApplied] = useState("");
  if (planned && applied !== planned.id) {
    // Arriving from the calendar: fill in who and what. Nothing is built until the person presses the button.
    setApplied(planned.id);
    setF((p) => ({ ...p, recipient: planned.recipientId, occasion: planned.word }));
  }
  const heading = useRef<HTMLHeadingElement>(null);

  const show = (b: Built, v = 0) => {
    setBuilt(b);
    setItems(b.items);
    setName(b.name);
    setVariant(v);
    setVersion((n) => n + 1);
    requestAnimationFrame(() => heading.current?.focus());
  };

  useEffect(() => {
    let alive = true;
    void (async () => {
      try {
        await account.me();
        if (alive) setSignedIn(true);
        const { recipients: r } = await account.recipients();
        if (alive) setRecipients(r);
      } catch {
        /* signed out: the bundler works from what you type */
      }
    })();
    // Arriving from a chat: build from that conversation's brief. Only the opaque conversation id is read from the browser.
    if (new URLSearchParams(window.location.search).get("from") === "chat") {
      const id = readConversationId();
      if (!id) queueMicrotask(() => setError("There is no conversation to build from. Describe the gift below, or start in Discover."));
      else {
        queueMicrotask(() => alive && setBusy(true));
        toolCall<Built>({ op: "bundle_from_chat", conversation_id: id })
          .then((b) => {
            if (!alive) return;
            show(b);
            if (b.spec) setF((p) => ({ ...p, budget: String(b.spec!.budget), size: String(b.spec!.size || 3), occasion: b.spec!.occasion ?? "", relationship: b.spec!.relationship ?? "", interests: b.spec!.interests.join(", "), exclusions: b.spec!.exclusions.join(", "), recipient: b.spec!.recipient_id ?? "" }));
            setStatus(b.budget_defaulted ? "Your conversation did not set a budget, so this uses ₹2,000. Change it below if you like." : "Built from your conversation.");
          })
          .catch((e) => alive && setError(e instanceof Error ? e.message : "Could not build from that conversation."))
          .finally(() => alive && setBusy(false));
      }
    }
    return () => {
      alive = false;
    };
  }, []);

  const params = () => ({
    budget: Math.round(Number(f.budget.replace(/[₹,\s]/g, ""))),
    size: Number(f.size),
    ...(f.occasion.trim() ? { occasion: f.occasion.trim() } : {}),
    ...(f.relationship.trim() ? { relationship: f.relationship.trim() } : {}),
    interests: list(f.interests),
    styles: list(f.styles),
    exclusions: list(f.exclusions),
    ...(f.recipient ? { recipient_id: f.recipient, use_wishlist: f.wishlist } : {}),
  });
  const budgetOk = Number.isFinite(Number(f.budget.replace(/[₹,\s]/g, ""))) && Number(f.budget.replace(/[₹,\s]/g, "")) >= 50;

  async function build(next = 0, e?: FormEvent) {
    e?.preventDefault();
    setError("");
    setStatus("");
    if (!budgetOk) {
      setError("Enter a budget of at least ₹50 for the whole bundle.");
      budgetRef.current?.focus();
      return;
    }
    setBusy(true);
    try {
      const b = await toolCall<Built>({ op: "bundler_build", ...params(), variant: next });
      show(b, next);
      setStatus(b.items.length ? `Built a bundle of ${b.items.length} gift ideas.` : "No suitable ideas were found. Try fewer exclusions or add an interest.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  async function replace(i: number) {
    if (!built) return;
    setReplacing(i);
    setError("");
    steps.current += 1;
    try {
      const base = built.spec ?? { ...params(), occasion: f.occasion || null };
      const out = await toolCall<{ item: BundleItem }>({
        op: "bundler_replace", ...base, ...(base.recipient_id ? { recipient_id: base.recipient_id } : {}), budget: Math.round(built.budget_minor / 100), size: items.length,
        current: items.map((x) => ({ title: x.title, category: x.category, allocation_minor: x.allocation_minor })), index: i, step: steps.current,
      });
      setItems((cur) => cur.map((x, n) => (n === i ? { ...out.item } : x)));
      setVersion((n) => n + 1);
      setStatus(`Replaced gift ${i + 1}. It keeps the same suggested amount.`);
      requestAnimationFrame(() => requestAnimationFrame(() => document.querySelectorAll<HTMLInputElement>('[data-testid="bundle-item-title"]')[i]?.focus()));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not find another gift.");
    } finally {
      setReplacing(null);
    }
  }

  async function save() {
    if (!built) return;
    setError("");
    try {
      const saved = await account.addBundle({ name: name.trim() || "My bundle", budget_minor: built.budget_minor, occasion: built.occasion, recipient_id: built.spec?.recipient_id ?? (f.recipient || null), items: cleanItems(items) });
      setStatus(`Saved “${saved.name}”. Find it under Dashboard, Bundles.`);
    } catch (err) {
      setError(errorText(err));
    }
  }

  async function toWishlist() {
    if (!built) return;
    setError("");
    try {
      await account.addWish({
        item_type: "bundle", title: name.trim() || "My bundle", occasion: built.occasion ?? undefined, recipient_id: built.spec?.recipient_id ?? (f.recipient || null),
        source_label: "Built in the Gift Bundler", payload: { budget_minor: built.budget_minor, items: cleanItems(items).map((x) => ({ title: x.title, category: x.category, allocation_minor: x.allocation_minor })) },
      });
      setStatus("Added to your wishlist as a bundle idea.");
    } catch (err) {
      setError(errorText(err));
    }
  }

  return (
    <GbContainer className="py-10 md:py-14">
      <Eyebrow>Gift Bundler</Eyebrow>
      <h1 className="mt-2 font-editorial text-[clamp(2rem,5vw,3.5rem)] font-semibold leading-[1.05] tracking-[-0.03em] text-burgundy">A few gifts that go together</h1>
      <p className="mt-3 max-w-[44rem] text-ink">
        Tell us the budget and who it is for. GiftBro suggests complementary gift <em>ideas</em> and a suggested share of the budget for each. Those shares are estimates, not prices: look up real prices wherever you shop and enter them to see the true total.
      </p>

      <Surface tone="cream" radius="slab" className="mt-8 p-5 shadow-soft md:p-7">
        <form onSubmit={(e) => void build(0, e)} className="grid gap-4 md:grid-cols-2" aria-label="Bundle details" noValidate>
          {signedIn && recipients.length > 0 && (
            <div className="md:col-span-2">
              <Field label="For one of your saved recipients" hint="Brings in their approved profile, saved exclusions, gift history and wishlist ideas.">
                {(id, d) => (
                  <ArrowSelect id={id} aria-describedby={d} value={f.recipient} onChange={(e) => setF({ ...f, recipient: e.target.value })} data-testid="bundler-recipient">
                    <option value="">Nobody saved (I will describe them)</option>
                    {recipients.map((r) => <option key={r.id} value={r.id}>{r.name}{r.relationship ? ` (${r.relationship})` : ""}</option>)}
                  </ArrowSelect>
                )}
              </Field>
            </div>
          )}
          <div>
            <Field label="Quick budget" hint="Pick one, or type an exact amount below.">
              {(id, d) => (
                <ArrowSelect id={id} aria-describedby={d} value={(BUDGETS as readonly string[]).includes(f.budget.replace(/[₹,\s]/g, "")) ? f.budget.replace(/[₹,\s]/g, "") : ""} onChange={(e) => e.target.value && setF({ ...f, budget: e.target.value })} data-testid="bundler-budget-preset">
                  <option value=""></option>
                  {BUDGETS.map((b) => <option key={b} value={b}>{inr(Number(b) * 100)}</option>)}
                </ArrowSelect>
              )}
            </Field>
            <div className="mt-4" />
            <Field label="Total budget (₹)" hint="For the whole bundle, at least ₹50.">{(id, d) => <GbInput ref={budgetRef} id={id} aria-describedby={budgetOk ? d : `${d} budget-problem`} inputMode="numeric" value={f.budget} onChange={(e) => setF({ ...f, budget: e.target.value })} data-testid="bundler-budget" aria-invalid={!budgetOk} />}</Field>
            {!budgetOk && <p id="budget-problem" className="mt-1 px-2 text-[0.875rem] font-bold text-burgundy" data-testid="budget-problem">Enter a number of at least 50.</p>}
          </div>
          <Field label="Number of gifts">
            {(id) => <ArrowSelect id={id} value={f.size} onChange={(e) => setF({ ...f, size: e.target.value })} data-testid="bundler-size">{[1, 2, 3, 4, 5, 6].map((n) => <option key={n} value={n}>{n}</option>)}</ArrowSelect>}
          </Field>
          <ChoiceField label="Occasion" options={OCCASIONS} value={f.occasion} onChange={(v) => setF({ ...f, occasion: v })} placeholder="birthday, Diwali, anniversary…" testId="bundler-occasion" />
          {!f.recipient && <ChoiceField label="Their relationship to you" options={RELATIONSHIPS} value={f.relationship} onChange={(v) => setF({ ...f, relationship: v })} placeholder="mother, friend, colleague…" testId="bundler-relationship" />}
          <Field label="Interests" hint="Separate with commas.">{(id, d) => <GbInput id={id} aria-describedby={d} value={f.interests} placeholder="gardening, reading, tea" onChange={(e) => setF({ ...f, interests: e.target.value })} data-testid="bundler-interests" />}</Field>
          <ChoiceField label="Style" hint="The feel of the gifts." options={STYLES} value={f.styles} onChange={(v) => setF({ ...f, styles: v })} placeholder="practical, sentimental, unusual" testId="bundler-style" />
          <div className="md:col-span-2">
            <Field label="Leave out" hint="Anything to avoid. Saved exclusions for a chosen recipient are applied as well.">{(id, d) => <GbInput id={id} aria-describedby={d} value={f.exclusions} placeholder="scents, chocolate" onChange={(e) => setF({ ...f, exclusions: e.target.value })} data-testid="bundler-exclusions" />}</Field>
          </div>
          {f.recipient && (
            <label className="flex min-h-9 items-center gap-3 text-[0.9375rem] text-ink md:col-span-2">
              <input type="checkbox" checked={f.wishlist} onChange={(e) => setF({ ...f, wishlist: e.target.checked })} className="h-5 w-5 accent-burgundy" data-testid="bundler-use-wishlist" />
              Include suitable ideas from their wishlist
            </label>
          )}
          <div className="md:col-span-2">
            <GbButton type="submit" variant="primary" disabled={busy} data-testid="bundler-build">{busy ? "Building…" : built ? "Build again" : "Build my bundle"}</GbButton>
          </div>
        </form>
      </Surface>

      {planned && <p role="status" className="mt-4 rounded-plane bg-powder-wash px-4 py-3 text-ink" data-testid="bundler-planned">Filled in from your calendar: {planned.title}. Set the budget, then choose “Build my bundle”.</p>}

      <div className="mt-6 space-y-3">
        <Notice kind="error">{error}</Notice>
        <Notice kind="ok" testId="bundler-status">{status}</Notice>
      </div>

      {built && (
        <section aria-labelledby="bundle-h" className="mt-8 space-y-6" data-testid="bundle-result">
          <h2 id="bundle-h" ref={heading} tabIndex={-1} className="font-editorial text-3xl font-semibold tracking-[-0.03em] text-burgundy outline-none md:text-4xl">
            {built.recipient_label ? `A bundle for ${built.recipient_label}` : "Your bundle"}
          </h2>
          {built.warnings.map((w) => <p key={w} role="note" className="rounded-plane bg-powder-wash px-4 py-3 text-[0.9375rem] text-ink">{w}</p>)}
          {items.length > 0 ? (
            <>
              <Field label="Bundle name">{(id) => <GbInput id={id} value={name} maxLength={80} onChange={(e) => setName(e.target.value)} data-testid="bundle-name" />}</Field>
              <BundleEditor items={items} budgetMinor={built.budget_minor} onChange={setItems} onReplace={(i) => void replace(i)} replacing={replacing} version={version} />
              <p className="text-[0.875rem] text-ink/80">These are gift ideas to look for, not products: GiftBro does not hold prices, links or stock for them. Budget: {inr(built.budget_minor)}.</p>
              <div className="flex flex-wrap gap-3">
                <GbButton variant="secondary" disabled={busy} onClick={() => void build(variant + 1)} data-testid="bundle-another">Try a different bundle</GbButton>
                {signedIn ? (
                  <>
                    <GbButton variant="primary" onClick={() => void save()} data-testid="bundle-save">Save bundle</GbButton>
                    <GbButton variant="secondary" onClick={() => void toWishlist()} data-testid="bundle-to-wishlist">Add to wishlist</GbButton>
                  </>
                ) : (
                  <p className="self-center text-[0.9375rem] text-ink" data-testid="bundle-signin-hint">
                    <Link href="/dashboard" className="font-bold text-burgundy underline underline-offset-4">Sign in</Link> to save this bundle or keep it on a wishlist. Building one needs no account.
                  </p>
                )}
              </div>
            </>
          ) : (
            <p className="text-ink">Nothing suitable came up. Loosen the exclusions or add an interest, then build again.</p>
          )}
        </section>
      )}
    </GbContainer>
  );
}
