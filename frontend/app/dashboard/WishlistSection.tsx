"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { GbButton, GbInput, GbModal, GbTag, GbTextarea, Surface } from "@/components/gb";
import { ConfirmButton } from "@/components/gb/Confirm";
import { GIFT_STATUSES, account, type GiftStatus, type Priority, type Recipient, type WishItem, type WishType } from "@/lib/account-client";
import { inr, toMinor } from "@/lib/bundle-math";
import { Field, Notice, Select, errorText } from "./ui";

const TYPES: [WishType, string][] = [["idea", "Gift idea"], ["manual", "Your own entry"], ["concept", "Gift Studio concept"], ["bundle", "Gift bundle"]];
const PRIORITIES: [Priority, string][] = [["high", "High"], ["medium", "Medium"], ["low", "Low"]];
const SORTS = [["newest", "Newest first"], ["oldest", "Oldest first"], ["title", "Title A to Z"], ["priority", "Priority"]] as const;
const GROUPS = [["none", "No grouping"], ["recipient", "Recipient"], ["occasion", "Occasion"], ["category", "Category"], ["priority", "Priority"], ["type", "Type"]] as const;
const PRIORITY_RANK: Record<Priority, number> = { high: 0, medium: 1, low: 2 };

type Form = { title: string; description: string; category: string; occasion: string; priority: Priority; note: string; recipient: string };
const blank: Form = { title: "", description: "", category: "", occasion: "", priority: "medium", note: "", recipient: "" };

function ItemForm({ recipients, initial, editing, onSubmit, onCancel }: { recipients: Recipient[]; initial: Form; editing: boolean; onSubmit: (f: Form) => Promise<string | null>; onCancel: () => void }) {
  const [f, setF] = useState(initial);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!f.title.trim()) return setErr("Give the item a name.");
    setBusy(true);
    const p = await onSubmit(f);
    setBusy(false);
    setErr(p ?? "");
  };
  return (
    <form onSubmit={(e) => void submit(e)} className="grid gap-4 sm:grid-cols-2" aria-label={editing ? "Edit wishlist item" : "Add your own wishlist entry"} noValidate data-testid="wish-form">
      <div className="sm:col-span-2"><Field label="Title">{(id) => <GbInput id={id} value={f.title} maxLength={160} onChange={(e) => setF({ ...f, title: e.target.value })} data-testid="wish-title" />}</Field></div>
      <div className="sm:col-span-2"><Field label="Description">{(id) => <GbTextarea id={id} rows={2} maxLength={1000} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} />}</Field></div>
      <Field label="For">{(id) => <Select id={id} value={f.recipient} onChange={(e) => setF({ ...f, recipient: e.target.value })} data-testid="wish-recipient"><option value="">Nobody in particular</option>{recipients.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}</Select>}</Field>
      <Field label="Priority">{(id) => <Select id={id} value={f.priority} onChange={(e) => setF({ ...f, priority: e.target.value as Priority })} data-testid="wish-priority">{PRIORITIES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select>}</Field>
      <Field label="Occasion">{(id) => <GbInput id={id} value={f.occasion} maxLength={60} onChange={(e) => setF({ ...f, occasion: e.target.value })} />}</Field>
      <Field label="Category">{(id) => <GbInput id={id} value={f.category} maxLength={60} onChange={(e) => setF({ ...f, category: e.target.value })} />}</Field>
      <div className="sm:col-span-2"><Field label="Notes">{(id) => <GbTextarea id={id} rows={2} maxLength={500} value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} />}</Field></div>
      <div className="flex flex-wrap gap-3 sm:col-span-2">
        <GbButton type="submit" disabled={busy} data-testid="wish-save">{busy ? "Saving…" : editing ? "Save changes" : "Add to wishlist"}</GbButton>
        <GbButton variant="quiet" onClick={onCancel}>Cancel</GbButton>
      </div>
      <div className="sm:col-span-2"><Notice kind="error">{err}</Notice></div>
    </form>
  );
}

function MoveForm({ item, recipients, onSubmit, onCancel }: { item: WishItem; recipients: Recipient[]; onSubmit: (b: { status: GiftStatus; recipient_id: string; event_date?: string; amount_minor: number | null; occasion?: string; note?: string }) => Promise<string | null>; onCancel: () => void }) {
  const [d, setD] = useState({ status: "purchased" as GiftStatus, recipient: item.recipient_id ?? "", date: "", amount: "", occasion: item.occasion ?? "", note: "" });
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!d.recipient) return setErr("Choose who the gift is for.");
    const m = toMinor(d.amount);
    if (m === undefined) return setErr("Use a number such as 450 or 450.50 for the amount.");
    setBusy(true);
    const p = await onSubmit({ status: d.status, recipient_id: d.recipient, amount_minor: m, ...(d.date ? { event_date: d.date } : {}), ...(d.occasion.trim() ? { occasion: d.occasion.trim() } : {}), ...(d.note.trim() ? { note: d.note.trim() } : {}) });
    setBusy(false);
    setErr(p ?? "");
  };
  return (
    <form onSubmit={(e) => void submit(e)} className="grid gap-4 sm:grid-cols-2" aria-label={`Move ${item.title} to your gift history`} noValidate data-testid="move-form">
      <p className="text-ink sm:col-span-2">This records “{item.title}” in your gift history. Nothing is marked bought or given unless you say so here.</p>
      <Field label="Status">{(id) => <Select id={id} value={d.status} onChange={(e) => setD({ ...d, status: e.target.value as GiftStatus })} data-testid="move-status">{GIFT_STATUSES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select>}</Field>
      <Field label="For">{(id) => <Select id={id} value={d.recipient} onChange={(e) => setD({ ...d, recipient: e.target.value })} data-testid="move-recipient"><option value="">Choose a recipient</option>{recipients.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}</Select>}</Field>
      <Field label="Date">{(id) => <GbInput id={id} type="date" value={d.date} onChange={(e) => setD({ ...d, date: e.target.value })} data-testid="move-date" />}</Field>
      <Field label="Amount you spent (₹)" hint="Optional. Only what you type.">{(id, h) => <GbInput id={id} aria-describedby={h} inputMode="decimal" value={d.amount} onChange={(e) => setD({ ...d, amount: e.target.value })} data-testid="move-amount" />}</Field>
      <div className="sm:col-span-2"><Field label="Notes">{(id) => <GbInput id={id} maxLength={500} value={d.note} onChange={(e) => setD({ ...d, note: e.target.value })} />}</Field></div>
      <div className="flex flex-wrap gap-3 sm:col-span-2">
        <GbButton type="submit" disabled={busy} data-testid="move-save">{busy ? "Saving…" : "Move to gift history"}</GbButton>
        <GbButton variant="quiet" onClick={onCancel}>Cancel</GbButton>
      </div>
      <div className="sm:col-span-2"><Notice kind="error">{err}</Notice></div>
    </form>
  );
}

/** A card's heading sits one level under its group heading when the list is grouped, otherwise directly under the section. */
function CardHeading({ level, children }: { level: 3 | 4; children: string }) {
  const Tag = level === 3 ? "h3" : "h4";
  return <Tag className="font-display text-xl font-semibold leading-tight text-burgundy" data-testid="wish-card-title">{children}</Tag>;
}

function Details({ item }: { item: WishItem }) {
  const p = item.payload ?? {};
  const list = (k: string) => (Array.isArray(p[k]) ? (p[k] as unknown[]).filter((x): x is string => typeof x === "string") : []);
  if (item.item_type === "idea" && list("reasons").length) return <ul className="space-y-1 text-[0.9375rem] text-ink">{list("reasons").map((r) => <li key={r} className="flex gap-2.5"><span aria-hidden className="mt-2.5 h-1.5 w-1.5 shrink-0 rounded-full bg-burgundy" />{r}</li>)}</ul>;
  if (item.item_type === "concept") return <p className="text-[0.9375rem] text-ink/90">{list("steps").length} steps · {String(p.difficulty ?? "")} · about {String(p.minutes ?? "?")} minutes</p>;
  if (item.item_type === "bundle" && Array.isArray(p.items)) {
    return <ul className="list-disc space-y-0.5 pl-5 text-[0.9375rem] text-ink">{(p.items as { title?: string; allocation_minor?: number }[]).map((i, n) => <li key={n}>{i.title} <span className="text-ink/75">(suggested {inr(i.allocation_minor ?? 0)})</span></li>)}</ul>;
  }
  return null;
}

/** The wishlist: ideas, your own entries, Studio concepts and bundles. None of them is a verified product: there is no price, link or stock for any of them. */
export function WishlistSection({ initialRecipient = "" }: { initialRecipient?: string }) {
  const [items, setItems] = useState<WishItem[] | null>(null);
  const [recipients, setRecipients] = useState<Recipient[]>([]);
  const [q, setQ] = useState("");
  const [fType, setFType] = useState("");
  const [fRec, setFRec] = useState(initialRecipient);
  const heading = useRef<HTMLHeadingElement>(null);
  const [fOcc, setFOcc] = useState("");
  const [fCat, setFCat] = useState("");
  const [fPri, setFPri] = useState("");
  const [fStatus, setFStatus] = useState("saved");
  const [sort, setSort] = useState<(typeof SORTS)[number][0]>("newest");
  const [group, setGroup] = useState<(typeof GROUPS)[number][0]>("none");
  const [modal, setModal] = useState<{ kind: "add" | "edit" | "move"; item?: WishItem } | null>(null);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const closeModal = useCallback(() => setModal(null), []);

  const load = useCallback(async () => {
    try {
      const [w, r] = await Promise.all([account.wishlist(), account.recipients()]);
      setItems(w.items);
      setRecipients(r.recipients);
      setError("");
    } catch (e) {
      setError(errorText(e));
      setItems((c) => c ?? []);
    }
  }, []);
  useEffect(() => {
    queueMicrotask(() => void load());
  }, [load]);

  const nameOf = useCallback((id: string | null) => (id ? recipients.find((r) => r.id === id)?.name ?? "Someone" : "No one in particular"), [recipients]);
  const uniq = (f: (w: WishItem) => string | null) => [...new Set((items ?? []).map(f).filter((x): x is string => !!x))].sort();
  const shown = useMemo(() => {
    const n = q.trim().toLowerCase();
    const out = (items ?? []).filter((w) =>
      (!fType || w.item_type === fType) && (!fRec || (fRec === "none" ? !w.recipient_id : w.recipient_id === fRec)) && (!fOcc || w.occasion === fOcc) && (!fCat || w.category === fCat) &&
      (!fPri || w.priority === fPri) && (!fStatus || w.status === fStatus) && (!n || [w.title, w.note, w.category, w.description, w.occasion].some((x) => x?.toLowerCase().includes(n))));
    const by: Record<string, (a: WishItem, b: WishItem) => number> = {
      newest: (a, b) => b.created_at.localeCompare(a.created_at), oldest: (a, b) => a.created_at.localeCompare(b.created_at),
      title: (a, b) => a.title.localeCompare(b.title, undefined, { sensitivity: "base" }), priority: (a, b) => PRIORITY_RANK[a.priority] - PRIORITY_RANK[b.priority] || b.created_at.localeCompare(a.created_at),
    };
    return out.sort(by[sort]);
  }, [items, q, fType, fRec, fOcc, fCat, fPri, fStatus, sort]);
  const groups = useMemo(() => {
    const key = (w: WishItem) => (group === "recipient" ? nameOf(w.recipient_id) : group === "occasion" ? w.occasion ?? "No occasion" : group === "category" ? w.category ?? "No category"
      : group === "priority" ? `${w.priority[0].toUpperCase()}${w.priority.slice(1)} priority` : group === "type" ? w.type_label : "");
    const m = new Map<string, WishItem[]>();
    for (const w of shown) m.set(key(w), [...(m.get(key(w)) ?? []), w]);
    return [...m.entries()];
  }, [shown, group, nameOf]);

  const body = (f: Form) => ({ title: f.title.trim(), description: f.description.trim() || undefined, category: f.category.trim() || undefined, occasion: f.occasion.trim() || undefined, priority: f.priority, note: f.note.trim() || undefined, recipient_id: f.recipient || null });
  async function save(f: Form, editing?: WishItem): Promise<string | null> {
    try {
      if (editing) {
        const b = body(f);
        await account.updateWish(editing.id, { title: b.title, description: b.description ?? null, category: b.category ?? null, occasion: b.occasion ?? null, priority: b.priority, note: b.note ?? null, recipient_id: b.recipient_id });
      } else await account.addWish({ item_type: "manual", ...body(f), source_label: "Added by you" });
      closeModal();
      setStatus(editing ? "Changes saved." : "Added to your wishlist.");
      await load();
      return null;
    } catch (e) {
      return errorText(e);
    }
  }
  async function move(item: WishItem, b: Parameters<typeof account.wishToHistory>[1]): Promise<string | null> {
    try {
      await account.wishToHistory(item.id, b);
      closeModal();
      setStatus(`Moved “${item.title}” to your gift history.`);
      await load();
      heading.current?.focus(); // the card has left this list
      return null;
    } catch (e) {
      return errorText(e);
    }
  }
  async function setPriority(item: WishItem, p: Priority) {
    try {
      await account.updateWish(item.id, { priority: p });
      setStatus(`Priority set to ${p}.`);
      await load();
    } catch (e) {
      setError(errorText(e));
    }
  }
  async function remove(item: WishItem) {
    try {
      await account.deleteWish(item.id);
      heading.current?.focus();
      setStatus(`Removed “${item.title}”.`);
      await load();
    } catch (e) {
      setError(errorText(e));
    }
  }
  const formFor = (w?: WishItem): Form => (w ? { title: w.title, description: w.description ?? "", category: w.category ?? "", occasion: w.occasion ?? "", priority: w.priority, note: w.note ?? "", recipient: w.recipient_id ?? "" } : blank);

  return (
    <section aria-labelledby="wishlist-h" className="space-y-6" data-testid="wishlist-section">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2 id="wishlist-h" ref={heading} tabIndex={-1} className="font-editorial text-3xl font-semibold text-burgundy">Wishlist</h2>
          <p className="mt-1 max-w-[42rem] text-[0.9375rem] text-ink">Ideas you saved, things you added yourself, Studio concepts and bundles. These are ideas, not verified products: there is no price, link or stock for any of them.</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <GbButton variant="secondary" onClick={() => setModal({ kind: "add" })} data-testid="wish-add">Add your own</GbButton>
          <Link href="/discover" className="inline-flex min-h-11 items-center rounded-full bg-powder px-5 text-[0.9375rem] font-bold text-ink shadow-soft" data-testid="wish-back-to-discovery">Back to discovery</Link>
        </div>
      </div>
      <Notice kind="error">{error}</Notice>
      <Notice kind="ok" testId="wishlist-status">{status}</Notice>

      {items === null ? <p role="status" className="text-ink">Loading your wishlist…</p> : items.length === 0 ? (
        <Surface tone="powder-wash" radius="slab" className="p-6 text-ink" data-testid="wishlist-empty">
          Nothing saved yet. Use “Save to wishlist” on a gift idea in <Link href="/discover" className="font-bold text-burgundy underline underline-offset-4">Discover</Link>, create a concept in the <Link href="/studio" className="font-bold text-burgundy underline underline-offset-4">Studio</Link>, or add your own.
        </Surface>
      ) : (
        <>
          <Surface tone="cream" radius="slab" className="grid gap-3 p-4 shadow-soft sm:grid-cols-2 lg:grid-cols-4" role="search" aria-label="Filter wishlist">
            <Field label="Search">{(id) => <GbInput id={id} type="search" value={q} onChange={(e) => setQ(e.target.value)} data-testid="wish-search" />}</Field>
            <Field label="Type">{(id) => <Select id={id} value={fType} onChange={(e) => setFType(e.target.value)} data-testid="wish-filter-type"><option value="">All types</option>{TYPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select>}</Field>
            <Field label="Recipient">{(id) => <Select id={id} value={fRec} onChange={(e) => setFRec(e.target.value)} data-testid="wish-filter-recipient"><option value="">Everyone</option><option value="none">No one in particular</option>{recipients.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}</Select>}</Field>
            <Field label="Occasion">{(id) => <Select id={id} value={fOcc} onChange={(e) => setFOcc(e.target.value)}><option value="">Any</option>{uniq((w) => w.occasion).map((o) => <option key={o} value={o}>{o}</option>)}</Select>}</Field>
            <Field label="Category">{(id) => <Select id={id} value={fCat} onChange={(e) => setFCat(e.target.value)}><option value="">Any</option>{uniq((w) => w.category).map((o) => <option key={o} value={o}>{o}</option>)}</Select>}</Field>
            <Field label="Priority">{(id) => <Select id={id} value={fPri} onChange={(e) => setFPri(e.target.value)} data-testid="wish-filter-priority"><option value="">Any</option>{PRIORITIES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select>}</Field>
            <Field label="Show">{(id) => <Select id={id} value={fStatus} onChange={(e) => setFStatus(e.target.value)} data-testid="wish-filter-status"><option value="saved">Still to buy</option><option value="purchased">Bought or given</option><option value="">Both</option></Select>}</Field>
            <Field label="Sort">{(id) => <Select id={id} value={sort} onChange={(e) => setSort(e.target.value as typeof sort)} data-testid="wish-sort">{SORTS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select>}</Field>
            <Field label="Group by">{(id) => <Select id={id} value={group} onChange={(e) => setGroup(e.target.value as typeof group)} data-testid="wish-group">{GROUPS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select>}</Field>
          </Surface>
          <p role="status" className="text-[0.875rem] text-ink/80" data-testid="wishlist-count">{shown.length} of {items.length} shown</p>
          {shown.length === 0 && <p className="text-ink" data-testid="wishlist-no-match">Nothing matches those filters.</p>}
          {groups.map(([label, list]) => (
            <div key={label || "all"} className="space-y-3">
              {label && <h3 className="font-editorial text-xl font-semibold text-burgundy" data-testid="wish-group-heading">{label}</h3>}
              <ul className="grid gap-4 md:grid-cols-2" data-testid="wish-cards">
                {list.map((w) => (
                  <li key={w.id}>
                    <Surface tone="sage" radius="slab" className="flex h-full flex-col gap-3 p-5 md:p-6" data-testid="wish-card" data-type={w.item_type}>
                      <div className="flex flex-wrap items-center gap-2">
                        <GbTag tone={w.item_type === "idea" ? "sage" : w.item_type === "manual" ? "powder" : w.item_type === "concept" ? "burgundy" : "wash"} className={w.item_type === "idea" ? "bg-cream" : ""} data-testid="wish-type">{w.type_label}</GbTag>
                        <GbTag tone="wash" data-testid="wish-priority-tag">{w.priority} priority</GbTag>
                        {w.status === "purchased" && <GbTag tone="burgundy">Bought or given</GbTag>}
                      </div>
                      <CardHeading level={label ? 4 : 3}>{w.title}</CardHeading>
                      {w.description && <p className="text-[0.9375rem] text-ink/90">{w.description}</p>}
                      <Details item={w} />
                      <p className="text-[0.875rem] text-ink/85">For {nameOf(w.recipient_id)}{w.occasion ? ` · ${w.occasion}` : ""}{w.category ? ` · ${w.category}` : ""}</p>
                      {w.source_label && <p className="text-[0.8125rem] text-ink/75" data-testid="wish-source">{w.source_label}</p>}
                      {w.note && <p className="text-[0.9375rem] text-ink">{w.note}</p>}
                      <div className="mt-auto flex flex-wrap items-center gap-2 pt-1">
                        <label className="text-[0.8125rem] font-bold text-ink">
                          <span className="sr-only">Priority for {w.title}</span>
                          <select value={w.priority} onChange={(e) => void setPriority(w, e.target.value as Priority)} className="min-h-9 rounded-full bg-cream px-3 text-[0.8125rem]" data-testid="wish-card-priority">
                            {PRIORITIES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                          </select>
                        </label>
                        {w.status === "saved" && <GbButton size="sm" variant="secondary" className="bg-cream" onClick={() => setModal({ kind: "move", item: w })} aria-label={`Mark ${w.title} as purchased or move it to gift history`} data-testid="wish-move">Bought it / move to history</GbButton>}
                        <GbButton size="sm" variant="quiet" onClick={() => setModal({ kind: "edit", item: w })} aria-label={`Edit ${w.title}`} data-testid="wish-edit">Edit</GbButton>
                        <ConfirmButton label="Remove" ariaLabel={`Remove ${w.title}`} question="Remove?" yesLabel={`Yes, remove ${w.title}`} onYes={() => void remove(w)} testId="wish-remove" />
                      </div>
                    </Surface>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </>
      )}

      <GbModal open={modal !== null} onClose={closeModal} label={modal?.kind === "move" ? "Move to gift history" : modal?.kind === "edit" ? "Edit wishlist item" : "Add your own wishlist entry"} className="max-w-2xl p-6 md:p-8">
        {modal?.kind === "move" && modal.item && <MoveForm item={modal.item} recipients={recipients} onSubmit={(b) => move(modal.item!, b)} onCancel={closeModal} />}
        {modal && modal.kind !== "move" && <ItemForm recipients={recipients} initial={formFor(modal.item)} editing={modal.kind === "edit"} onSubmit={(f) => save(f, modal.item)} onCancel={closeModal} />}
      </GbModal>
    </section>
  );
}
