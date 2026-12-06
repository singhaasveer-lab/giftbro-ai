"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { GbButton, GbInput, Surface } from "@/components/gb";
import { ConfirmButton } from "@/components/gb/Confirm";
import { BundleEditor } from "@/components/gifting/BundleEditor";
import { account, type Recipient, type SavedBundle } from "@/lib/account-client";
import { cleanItems, inr, toMinor } from "@/lib/bundle-math";
import { Field, Notice, errorText } from "./ui";

const focusOnMount = (el: HTMLElement | null) => el?.focus(); // stable, so it runs only when the editor opens

/** Saved bundles: open one to edit its gifts, set the real prices you find, rename it, copy it, or delete it. Totals are recomputed on the server. */
export function BundlesSection() {
  const [list, setList] = useState<SavedBundle[] | null>(null);
  const [recipients, setRecipients] = useState<Recipient[]>([]);
  const [open, setOpen] = useState<SavedBundle | null>(null);
  const [items, setItems] = useState<NonNullable<SavedBundle["items"]>>([]);
  const [name, setName] = useState("");
  const [budget, setBudget] = useState("");
  const [version, setVersion] = useState(0);
  const heading = useRef<HTMLHeadingElement>(null);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");

  const load = useCallback(async () => {
    try {
      const [b, r] = await Promise.all([account.bundles(), account.recipients()]);
      setList(b.bundles);
      setRecipients(r.recipients);
    } catch (e) {
      setError(errorText(e));
      setList((c) => c ?? []);
    }
  }, []);
  useEffect(() => {
    queueMicrotask(() => void load());
  }, [load]);

  const nameOf = (id: string | null) => (id ? recipients.find((r) => r.id === id)?.name ?? "Someone" : null);
  const show = (b: SavedBundle) => {
    setOpen(b);
    setItems(b.items ?? []);
    setName(b.name);
    setBudget(String(b.budget_minor / 100));
    setVersion((n) => n + 1);
  };
  async function openBundle(id: string) {
    setError("");
    try {
      show(await account.bundle(id));
    } catch (e) {
      setError(errorText(e));
    }
  }
  async function save() {
    if (!open) return;
    const m = toMinor(budget);
    if (m === undefined || m === null) return setError("Enter the budget as a number, such as 3000.");
    setError("");
    try {
      const b = await account.updateBundle(open.id, { name: name.trim() || open.name, budget_minor: m, items: cleanItems(items) });
      show(b);
      setStatus("Bundle saved. The totals above were recalculated from what is stored.");
      await load();
    } catch (e) {
      setError(errorText(e));
    }
  }
  async function duplicate(id: string) {
    setError("");
    try {
      const copy = await account.duplicateBundle(id);
      await load();
      show(await account.bundle(copy.id));
      setStatus(`Made a copy: “${copy.name}”. Change it as you like; the original is untouched.`); // after the copy is open, so the message means it is ready
    } catch (e) {
      setError(errorText(e));
    }
  }
  async function remove(b: SavedBundle) {
    try {
      await account.deleteBundle(b.id);
      heading.current?.focus();
      if (open?.id === b.id) setOpen(null);
      setStatus(`Deleted “${b.name}”.`);
      await load();
    } catch (e) {
      setError(errorText(e));
    }
  }

  return (
    <section aria-labelledby="bundles-h" className="space-y-6" data-testid="bundles-section">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2 id="bundles-h" ref={heading} tabIndex={-1} className="font-editorial text-3xl font-semibold text-burgundy">Gift bundles</h2>
          <p className="mt-1 max-w-[42rem] text-[0.9375rem] text-ink">Sets of gift ideas planned for one budget. The amounts are suggested shares of the budget, not prices, until you enter real ones.</p>
        </div>
        <Link href="/bundler" className="inline-flex min-h-11 items-center rounded-full bg-burgundy px-6 text-[0.9375rem] font-bold text-cream shadow-soft" data-testid="bundles-new">Build a new bundle</Link>
      </div>
      <Notice kind="error">{error}</Notice>
      <Notice kind="ok" testId="bundles-status">{status}</Notice>

      {open ? (
        <Surface tone="cream" radius="slab" className="space-y-5 p-5 shadow-soft md:p-7" data-testid="bundle-open">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h3 ref={focusOnMount} tabIndex={-1} className="font-editorial text-2xl font-semibold text-burgundy">{open.name}</h3>
            <GbButton variant="quiet" size="sm" onClick={() => { setOpen(null); heading.current?.focus(); }}>Back to all bundles</GbButton>
          </div>
          <p className="text-[0.9375rem] text-ink">{[nameOf(open.recipient_id) && `For ${nameOf(open.recipient_id)}`, open.occasion].filter(Boolean).join(" · ") || "Not tied to a recipient"}</p>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Name">{(id) => <GbInput id={id} value={name} maxLength={80} onChange={(e) => setName(e.target.value)} data-testid="saved-bundle-name" />}</Field>
            <Field label="Budget (₹)">{(id) => <GbInput id={id} inputMode="decimal" value={budget} onChange={(e) => setBudget(e.target.value)} data-testid="saved-bundle-budget" />}</Field>
          </div>
          <BundleEditor items={items} budgetMinor={toMinor(budget) ?? open.budget_minor} onChange={setItems} version={version} titleId="saved-bundle-total" />
          <div className="flex flex-wrap gap-3">
            <GbButton onClick={() => void save()} data-testid="saved-bundle-save">Save changes</GbButton>
            <GbButton variant="secondary" onClick={() => void duplicate(open.id)} data-testid="saved-bundle-duplicate">Duplicate and modify</GbButton>
          </div>
        </Surface>
      ) : list === null ? <p role="status" className="text-ink">Loading your bundles…</p> : list.length === 0 ? (
        <Surface tone="powder-wash" radius="slab" className="p-6 text-ink" data-testid="bundles-empty">
          No saved bundles yet. <Link href="/bundler" className="font-bold text-burgundy underline underline-offset-4">Build one</Link> in the Gift Bundler, or turn a Studio concept into a bundle.
        </Surface>
      ) : (
        <ul className="grid gap-4 md:grid-cols-2" data-testid="bundle-list">
          {list.map((b) => (
            <li key={b.id}>
              <Surface tone="sage" radius="slab" className="flex h-full flex-col gap-3 p-5" data-testid="bundle-card">
                <h3 className="font-display text-xl font-semibold text-burgundy">{b.name}</h3>
                <p className="text-[0.9375rem] text-ink">{b.item_count} gift{b.item_count === 1 ? "" : "s"} · budget {inr(b.budget_minor)}{nameOf(b.recipient_id) ? ` · for ${nameOf(b.recipient_id)}` : ""}{b.occasion ? ` · ${b.occasion}` : ""}</p>
                <div className="mt-auto flex flex-wrap gap-2">
                  <GbButton size="sm" variant="secondary" className="bg-cream" onClick={() => void openBundle(b.id)} aria-label={`Open ${b.name}`} data-testid="bundle-open-btn">Open</GbButton>
                  <GbButton size="sm" variant="quiet" onClick={() => void duplicate(b.id)} aria-label={`Duplicate ${b.name}`}>Duplicate</GbButton>
                  <ConfirmButton label="Delete" ariaLabel={`Delete ${b.name}`} question="Delete?" yesLabel={`Yes, delete ${b.name}`} onYes={() => void remove(b)} testId="bundle-delete" />
                </div>
              </Surface>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
