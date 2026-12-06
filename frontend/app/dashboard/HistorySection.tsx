"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { GbButton, GbInput, GbModal, GbTag, GbTextarea, Surface } from "@/components/gb";
import { ConfirmButton } from "@/components/gb/Confirm";
import { GIFT_STATUSES, account, type Gift, type GiftStatus, type Recipient } from "@/lib/account-client";
import { inr, toMinor } from "@/lib/bundle-math";
import { Field, Notice, Select, errorText } from "./ui";

const STATUS_LABEL = Object.fromEntries(GIFT_STATUSES) as Record<GiftStatus, string>;
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

function groupLabel(d: string | null) {
  if (!d) return "No date";
  const [y, m] = d.split("-");
  return `${MONTHS[Number(m) - 1] ?? ""} ${y}`.trim();
}
const dayLabel = (d: string | null) => (d ? new Date(`${d}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : "");

type Draft = { recipient: string; title: string; status: GiftStatus; occasion: string; event_date: string; category: string; note: string; amount: string; image_url: string };
const blank = (recipient = ""): Draft => ({ recipient, title: "", status: "considering", occasion: "", event_date: "", category: "", note: "", amount: "", image_url: "" });

/** Add or edit one history entry. A gift is only "purchased" or "given" because the person chose that here. */
function GiftForm({ recipients, draft, editing, onSubmit, onCancel }: { recipients: Recipient[]; draft: Draft; editing: boolean; onSubmit: (d: Draft) => Promise<string | null>; onCancel: () => void }) {
  const [d, setD] = useState(draft);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setErr("");
    if (!d.recipient) return setErr("Choose who the gift is for.");
    if (!d.title.trim()) return setErr("Give the gift a name.");
    if (toMinor(d.amount) === undefined) return setErr("Use a number such as 450 or 450.50 for the amount.");
    setBusy(true);
    const problem = await onSubmit(d);
    setBusy(false);
    if (problem) setErr(problem);
  };
  return (
    <form onSubmit={(e) => void submit(e)} className="grid gap-4 sm:grid-cols-2" aria-label={editing ? "Edit gift" : "Record a gift"} noValidate data-testid="gift-form">
      <Field label="For">{(id) => (
        <Select id={id} value={d.recipient} disabled={editing} onChange={(e) => setD({ ...d, recipient: e.target.value })} data-testid="gift-recipient">
          <option value="">Choose a recipient</option>
          {recipients.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
        </Select>
      )}</Field>
      <Field label="Gift">{(id) => <GbInput id={id} value={d.title} maxLength={120} onChange={(e) => setD({ ...d, title: e.target.value })} data-testid="gift-title" />}</Field>
      <Field label="Status" hint="Only mark purchased or given when it is true.">
        {(id, h) => <Select id={id} aria-describedby={h} value={d.status} onChange={(e) => setD({ ...d, status: e.target.value as GiftStatus })} data-testid="gift-status">{GIFT_STATUSES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select>}
      </Field>
      <Field label="Date">{(id) => <GbInput id={id} type="date" value={d.event_date} onChange={(e) => setD({ ...d, event_date: e.target.value })} data-testid="gift-date" />}</Field>
      <Field label="Occasion">{(id) => <GbInput id={id} value={d.occasion} maxLength={60} onChange={(e) => setD({ ...d, occasion: e.target.value })} data-testid="gift-occasion" />}</Field>
      <Field label="Category">{(id) => <GbInput id={id} value={d.category} maxLength={60} onChange={(e) => setD({ ...d, category: e.target.value })} />}</Field>
      <Field label="Amount you spent (₹)" hint="Optional. Only what you type.">{(id, h) => <GbInput id={id} aria-describedby={h} inputMode="decimal" value={d.amount} onChange={(e) => setD({ ...d, amount: e.target.value })} data-testid="gift-amount" />}</Field>
      <Field label="Picture link" hint="Optional. An https link to an image you chose.">{(id, h) => <GbInput id={id} aria-describedby={h} type="url" value={d.image_url} onChange={(e) => setD({ ...d, image_url: e.target.value })} />}</Field>
      <div className="sm:col-span-2"><Field label="Notes">{(id) => <GbTextarea id={id} rows={2} maxLength={500} value={d.note} onChange={(e) => setD({ ...d, note: e.target.value })} data-testid="gift-note" />}</Field></div>
      <div className="flex flex-wrap gap-3 sm:col-span-2">
        <GbButton type="submit" disabled={busy} data-testid="gift-save">{busy ? "Saving…" : editing ? "Save changes" : "Record gift"}</GbButton>
        <GbButton variant="quiet" onClick={onCancel}>Cancel</GbButton>
      </div>
      <div className="sm:col-span-2"><Notice kind="error">{err}</Notice></div>
    </form>
  );
}

/** Gift history: what you planned, bought and gave, per recipient. It is YOUR record. Nothing here is a preference, and nothing is ever marked purchased for you. */
export function HistorySection({ initialRecipient = "", record = null }: { initialRecipient?: string; /** Open the "record a gift" form for this occasion (arriving from the calendar). */ record?: { occasion: string } | null }) {
  const [gifts, setGifts] = useState<Gift[] | null>(null);
  const [recipients, setRecipients] = useState<Recipient[]>([]);
  const [fRec, setFRec] = useState(initialRecipient);
  const [fOcc, setFOcc] = useState("");
  const [fStatus, setFStatus] = useState("");
  const [q, setQ] = useState("");
  const [modal, setModal] = useState<{ gift: Gift | null; occasion?: string } | null>(record ? { gift: null, occasion: record.occasion } : null);
  const heading = useRef<HTMLHeadingElement>(null);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const closeModal = useCallback(() => setModal(null), []); // stable: the dialog re-focuses its first field whenever this changes

  const load = useCallback(async () => {
    try {
      const [g, r] = await Promise.all([account.gifts(), account.recipients()]);
      setGifts(g.gifts);
      setRecipients(r.recipients);
      setError("");
    } catch (e) {
      setError(errorText(e));
      setGifts((cur) => cur ?? []);
    }
  }, []);
  useEffect(() => {
    queueMicrotask(() => void load());
  }, [load]);

  const nameOf = (id: string) => recipients.find((r) => r.id === id)?.name ?? "Someone";
  const occasions = useMemo(() => [...new Set((gifts ?? []).map((g) => g.occasion).filter((x): x is string => !!x))].sort(), [gifts]);
  const shown = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return (gifts ?? []).filter((g) =>
      (!fRec || g.recipient_id === fRec) && (!fOcc || g.occasion === fOcc) && (!fStatus || g.status === fStatus) &&
      (!needle || [g.title, g.note, g.category, g.occasion, nameOf(g.recipient_id)].some((x) => x?.toLowerCase().includes(needle))));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [gifts, fRec, fOcc, fStatus, q, recipients]);
  const groups = useMemo(() => {
    const m = new Map<string, Gift[]>();
    for (const g of shown) m.set(groupLabel(g.event_date), [...(m.get(groupLabel(g.event_date)) ?? []), g]);
    return [...m.entries()];
  }, [shown]);
  const recent = (gifts ?? []).filter((g) => g.status === "given").slice(0, 3);

  const toBody = (d: Draft) => ({
    title: d.title.trim(), status: d.status, occasion: d.occasion.trim() || null, event_date: d.event_date || null, category: d.category.trim() || null,
    note: d.note.trim() || null, amount_minor: toMinor(d.amount) ?? null, image_url: d.image_url.trim() || null,
  });
  async function submit(d: Draft, editing: Gift | null): Promise<string | null> {
    try {
      if (editing) await account.updateGift(editing.id, toBody(d));
      else await account.addGift(d.recipient, toBody(d));
      closeModal();
      setStatus(editing ? "Changes saved." : "Gift recorded.");
      await load();
      return null;
    } catch (e) {
      return errorText(e);
    }
  }
  async function setGiftStatus(g: Gift, s: GiftStatus) {
    try {
      await account.updateGift(g.id, { status: s });
      heading.current?.focus(); // the button that was pressed disappears with the new status
      setStatus(`Marked “${g.title}” as ${STATUS_LABEL[s].toLowerCase()}.`);
      await load();
    } catch (e) {
      setError(errorText(e));
    }
  }
  async function remove(g: Gift) {
    try {
      await account.deleteGift(g.id);
      heading.current?.focus(); // the entry is gone: keep the keyboard on this section
      setStatus(`Removed “${g.title}”.`);
      await load();
    } catch (e) {
      setError(errorText(e));
    }
  }

  const draftFor = (g: Gift | null): Draft =>
    g ? { recipient: g.recipient_id, title: g.title, status: g.status, occasion: g.occasion ?? "", event_date: g.event_date ?? "", category: g.category ?? "", note: g.note ?? "", amount: g.amount_minor == null ? "" : String(g.amount_minor / 100), image_url: g.image_url ?? "" }
      : { ...blank(fRec || (recipients.length === 1 ? recipients[0].id : "")), occasion: modal?.occasion ?? "" };

  return (
    <section aria-labelledby="history-h" className="space-y-6" data-testid="history-section">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2 id="history-h" ref={heading} tabIndex={-1} className="font-editorial text-3xl font-semibold text-burgundy">Gift history</h2>
          <p className="mt-1 max-w-[40rem] text-[0.9375rem] text-ink">What you planned, bought and gave. GiftBro uses it only to warn you about a possible repeat. It is not a preference, and it is never sent to an AI model.</p>
        </div>
        <GbButton onClick={() => setModal({ gift: null })} disabled={recipients.length === 0} data-testid="gift-add">Record a gift</GbButton>
      </div>
      <Notice kind="error">{error}</Notice>
      <Notice kind="ok" testId="history-status">{status}</Notice>

      {gifts === null ? <p role="status" className="text-ink">Loading your gift history…</p> : recipients.length === 0 ? (
        <Surface tone="powder-wash" radius="slab" className="p-6 text-ink" data-testid="history-no-recipients">Add a recipient first (Dashboard, Recipients), then record the gifts you give them here.</Surface>
      ) : gifts.length === 0 ? (
        <Surface tone="powder-wash" radius="slab" className="p-6 text-ink" data-testid="history-empty">Nothing recorded yet. Record a gift you are considering, planning, bought or gave, and GiftBro will warn you if a new idea looks like a repeat.</Surface>
      ) : (
        <>
          {recent.length > 0 && (
            <div data-testid="recently-given">
              <h3 className="font-bold text-ink">Recently given</h3>
              <ul className="mt-2 flex flex-wrap gap-2">{recent.map((g) => <li key={g.id}><GbTag tone="powder">{g.title} → {nameOf(g.recipient_id)}{g.event_date ? `, ${dayLabel(g.event_date)}` : ""}</GbTag></li>)}</ul>
            </div>
          )}
          <Surface tone="cream" radius="slab" className="grid gap-3 p-4 shadow-soft sm:grid-cols-2 lg:grid-cols-4" role="search" aria-label="Filter gift history">
            <Field label="Search">{(id) => <GbInput id={id} type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="gift, note…" data-testid="history-search" />}</Field>
            <Field label="Recipient">{(id) => <Select id={id} value={fRec} onChange={(e) => setFRec(e.target.value)} data-testid="history-filter-recipient"><option value="">Everyone</option>{recipients.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}</Select>}</Field>
            <Field label="Occasion">{(id) => <Select id={id} value={fOcc} onChange={(e) => setFOcc(e.target.value)} data-testid="history-filter-occasion"><option value="">Any</option>{occasions.map((o) => <option key={o} value={o}>{o}</option>)}</Select>}</Field>
            <Field label="Status">{(id) => <Select id={id} value={fStatus} onChange={(e) => setFStatus(e.target.value)} data-testid="history-filter-status"><option value="">Any</option>{GIFT_STATUSES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select>}</Field>
          </Surface>
          <p role="status" className="text-[0.875rem] text-ink/80" data-testid="history-count">{shown.length} of {gifts.length} shown</p>
          {shown.length === 0 && <p className="text-ink" data-testid="history-no-match">No gifts match those filters.</p>}
          <ol className="space-y-8" aria-label="Gift timeline" data-testid="history-timeline">
            {groups.map(([label, items]) => (
              <li key={label}>
                <h3 className="font-editorial text-xl font-semibold text-burgundy">{label}</h3>
                <ul className="mt-3 space-y-3">
                  {items.map((g) => (
                    <li key={g.id}>
                      <Surface tone="sage" radius="slab" className="flex flex-col gap-3 p-5 sm:flex-row sm:items-start" data-testid="gift-entry">
                        {g.image_url && (
                          // eslint-disable-next-line @next/next/no-img-element
                          <img src={g.image_url} alt={`Picture you added for ${g.title}`} loading="lazy" referrerPolicy="no-referrer" className="h-20 w-20 shrink-0 rounded-plane object-cover" />
                        )}
                        <div className="min-w-0 flex-1 space-y-1.5">
                          <div className="flex flex-wrap items-center gap-2">
                            <h4 className="font-bold text-ink" data-testid="gift-entry-title">{g.title}</h4>
                            <GbTag tone={g.status === "given" || g.status === "purchased" ? "burgundy" : "powder"} data-testid="gift-entry-status">{STATUS_LABEL[g.status]}</GbTag>
                          </div>
                          <p className="text-[0.9375rem] text-ink">For {nameOf(g.recipient_id)}{g.occasion ? ` · ${g.occasion}` : ""}{g.event_date ? ` · ${dayLabel(g.event_date)}` : ""}{g.category ? ` · ${g.category}` : ""}</p>
                          {g.amount_minor != null && <p className="text-[0.9375rem] text-ink" data-testid="gift-entry-amount">{inr(g.amount_minor)} <span className="text-ink/75">({g.amount_label})</span></p>}
                          {g.note && <p className="text-[0.9375rem] text-ink/90">{g.note}</p>}
                        </div>
                        <div className="flex flex-wrap gap-2 sm:flex-col sm:items-end">
                          {g.status !== "purchased" && g.status !== "given" && <GbButton size="sm" variant="secondary" className="bg-cream" onClick={() => void setGiftStatus(g, "purchased")} aria-label={`Mark ${g.title} as purchased`}>I bought it</GbButton>}
                          {g.status !== "given" && <GbButton size="sm" variant="secondary" className="bg-cream" onClick={() => void setGiftStatus(g, "given")} aria-label={`Mark ${g.title} as given`}>I gave it</GbButton>}
                          <GbButton size="sm" variant="quiet" onClick={() => setModal({ gift: g })} aria-label={`Edit ${g.title}`}>Edit</GbButton>
                          <ConfirmButton label="Remove" ariaLabel={`Remove ${g.title}`} question="Remove?" yesLabel={`Yes, remove ${g.title}`} onYes={() => void remove(g)} testId="gift-remove" />
                        </div>
                      </Surface>
                    </li>
                  ))}
                </ul>
              </li>
            ))}
          </ol>
        </>
      )}

      <GbModal open={modal !== null && recipients.length > 0} onClose={closeModal} label={modal?.gift ? "Edit gift" : "Record a gift"} className="max-w-2xl p-6 md:p-8">
        {modal && recipients.length > 0 && <GiftForm recipients={recipients} draft={draftFor(modal.gift)} editing={!!modal.gift} onSubmit={(d) => submit(d, modal.gift)} onCancel={closeModal} />}
      </GbModal>
    </section>
  );
}
