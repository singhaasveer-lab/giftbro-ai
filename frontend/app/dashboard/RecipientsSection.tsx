"use client";

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { GbButton, GbInput, Surface } from "@/components/gb";
import { AGE_BANDS, MEMORY_KINDS, MONTHS, TRAITS, account, type Recipient } from "@/lib/account-client";
import { DeleteRecipientDialog } from "./DeleteRecipientDialog";
import { Field, Notice, Select, errorText } from "./ui";

const LEVELS: [string, string][] = [["", "Not set"], ["0.2", "A little"], ["0.5", "Somewhat"], ["0.8", "Quite"], ["1", "Very"]];
const levelOf = (v: number | undefined) => (v === undefined ? "" : String(LEVELS.slice(1).reduce((best, [k]) => (Math.abs(Number(k) - v) < Math.abs(Number(best) - v) ? k : best), "0.2")));
const DAYS = Array.from({ length: 31 }, (_, i) => i + 1);

function RecipientForm({ initial, memoryConsent, onSaved, onCancel }: { initial?: Recipient; memoryConsent: boolean; onSaved: () => void; onCancel: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [m0, d0] = (initial?.birthday_month_day ?? "").split("-");

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    const f = new FormData(e.currentTarget);
    const month = String(f.get("month") ?? ""), day = String(f.get("day") ?? "");
    if (!!month !== !!day) return setError("Choose both a month and a day for the birthday, or leave both empty.");
    const traits: Record<string, number> = {};
    for (const t of TRAITS) {
      const v = String(f.get(`trait-${t}`) ?? "");
      if (v) traits[t] = Number(v);
    }
    const body: Partial<Recipient> & { name: string } = {
      name: String(f.get("name") ?? "").trim(),
      relationship: String(f.get("relationship") ?? "").trim() || null,
      birthday_month_day: month ? `${month.padStart(2, "0")}-${day.padStart(2, "0")}` : null,
      age_band: String(f.get("age_band") ?? "") || null,
      traits,
    };
    if (memoryConsent) {
      const want = f.has("memory_enabled");
      if (initial ? want !== initial.memory_enabled : want) body.memory_enabled = want; // only send a change; never turn memory on implicitly
    }
    setBusy(true);
    setError("");
    try {
      if (initial) await account.updateRecipient(initial.id, body);
      else await account.createRecipient(body);
      onSaved();
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="space-y-5" noValidate data-testid="recipient-form">
      <Field label="Name">{(id) => <GbInput id={id} name="name" required maxLength={80} defaultValue={initial?.name} />}</Field>
      <Field label="Relationship (optional)">{(id) => <GbInput id={id} name="relationship" maxLength={60} defaultValue={initial?.relationship ?? ""} placeholder="e.g. Partner, Parent, Friend" />}</Field>
      <fieldset className="grid grid-cols-2 gap-3">
        <legend className="mb-1.5 text-sm font-bold text-ink">Birthday (optional, no year)</legend>
        <p className="col-span-2 text-[0.8125rem] leading-snug text-ink/85" data-testid="birthday-note">Saved with this recipient. It is not used for suggestions, and no reminder is set up unless you add it to your Gift calendar.</p>
        <Select name="month" aria-label="Birthday month" defaultValue={m0 ? String(Number(m0)) : ""}>
          <option value="">Month</option>
          {MONTHS.map((m, i) => <option key={m} value={i + 1}>{m}</option>)}
        </Select>
        <Select name="day" aria-label="Birthday day" defaultValue={d0 ? String(Number(d0)) : ""}>
          <option value="">Day</option>
          {DAYS.map((d) => <option key={d} value={d}>{d}</option>)}
        </Select>
      </fieldset>
      <Field label="Age group (optional)">
        {(id) => (
          <Select id={id} name="age_band" defaultValue={initial?.age_band ?? ""}>
            <option value="">Not set</option>
            {AGE_BANDS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </Select>
        )}
      </Field>
      <fieldset>
        <legend className="mb-1.5 text-sm font-bold text-ink">What are they like? (optional)</legend>
        <div className="grid gap-3 sm:grid-cols-2">
          {TRAITS.map((t) => (
            <Field key={t} label={t[0].toUpperCase() + t.slice(1)}>
              {(id) => (
                <Select id={id} name={`trait-${t}`} defaultValue={levelOf(initial?.traits[t])}>
                  {LEVELS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                </Select>
              )}
            </Field>
          ))}
        </div>
      </fieldset>
      <label className={`flex items-start gap-3 text-[0.9375rem] ${memoryConsent ? "" : "opacity-70"}`}>
        <input type="checkbox" name="memory_enabled" className="mt-1 h-5 w-5 accent-burgundy" defaultChecked={initial?.memory_enabled} disabled={!memoryConsent} />
        <span>
          Remember details about this person (likes, dislikes and so on) that you type or approve, and use them for suggestions when you choose this person. Turning it off deletes them and the copies of them in saved items.
          {!memoryConsent && <span className="block text-ink/75"> Turn on the memory option under Privacy first. It is off by default.</span>}
        </span>
      </label>
      <Notice kind="error" testId="recipient-error">{error}</Notice>
      <div className="flex gap-3">
        <GbButton type="submit" disabled={busy} data-testid="recipient-save">{busy ? "Saving…" : initial ? "Save changes" : "Add recipient"}</GbButton>
        <GbButton variant="quiet" onClick={onCancel}>Cancel</GbButton>
      </div>
    </form>
  );
}

const focusOnMount = (el: HTMLElement | null) => el?.focus();

function Memories({ recipient, onChanged }: { recipient: Recipient; onChanged: () => void }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  // Editing a saved detail in place (what GiftBro has learned, or what was typed here, can be corrected at any time).
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  async function add(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    const form = e.currentTarget;
    const f = new FormData(form);
    setBusy(true);
    setError("");
    try {
      await account.addMemory(recipient.id, String(f.get("kind")), String(f.get("text") ?? "").trim());
      form.reset();
      onChanged();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }
  const title = useRef<HTMLHeadingElement>(null);
  const run = async (fn: () => Promise<unknown>) => {
    setError("");
    try {
      await fn();
      title.current?.focus(); // the row or field that had focus may be about to go
      onChanged();
    } catch (err) {
      setError(errorText(err));
    }
  };
  return (
    <div className="mt-6" data-testid="memories">
      <h3 ref={title} tabIndex={-1} className="font-bold text-ink">What GiftBro remembers about {recipient.name}</h3>
      {recipient.memories?.length ? (
        <ul className="mt-3 space-y-2">
          {recipient.memories.map((m) => (
            <li key={m.id} className="flex items-center justify-between gap-3 rounded-plane bg-sage-wash px-4 py-2.5 text-[0.9375rem]">
              {editing === m.id ? (
                <form
                  className="flex flex-1 flex-wrap items-center gap-2"
                  onSubmit={(e) => {
                    e.preventDefault();
                    const text = draft.trim();
                    if (!text) return;
                    void run(async () => {
                      await account.updateMemory(recipient.id, m.id, { text });
                      setEditing(null);
                    });
                  }}
                >
                  <GbInput ref={focusOnMount} aria-label={`Edit: ${m.text}`} value={draft} onChange={(e) => setDraft(e.target.value)} maxLength={500} required className="min-w-0 flex-1" data-testid="memory-dashboard-edit-input" />
                  <GbButton type="submit" size="sm" variant="secondary" data-testid="memory-dashboard-save">Save</GbButton>
                  <GbButton size="sm" variant="quiet" onClick={() => { setEditing(null); title.current?.focus(); }}>Cancel</GbButton>
                </form>
              ) : (
                <>
                  <span><strong>{MEMORY_KINDS.find(([k]) => k === m.kind)?.[1] ?? m.kind}:</strong> {m.text}</span>
                  <span className="flex shrink-0 gap-1">
                    <GbButton size="sm" variant="quiet" onClick={() => { setDraft(m.text); setEditing(m.id); }} aria-label={`Edit: ${m.text}`} data-testid="memory-dashboard-edit">Edit</GbButton>
                    <GbButton size="sm" variant="quiet" onClick={() => run(() => account.deleteMemory(recipient.id, m.id))} aria-label={`Forget: ${m.text}`}>Forget</GbButton>
                  </span>
                </>
              )}
            </li>
          ))}
        </ul>
      ) : <p className="mt-2 text-[0.9375rem] text-ink/80">Nothing yet.</p>}
      <form onSubmit={add} className="mt-4 grid gap-3 sm:grid-cols-[10rem_1fr_auto]">
        <Select name="kind" aria-label="Kind of detail">{MEMORY_KINDS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select>
        <GbInput name="text" aria-label="Detail to remember" required maxLength={500} placeholder="e.g. loves green tea" />
        <GbButton type="submit" variant="secondary" disabled={busy}>Remember</GbButton>
      </form>
      {recipient.memories?.length ? <GbButton size="sm" variant="quiet" className="mt-3" onClick={() => run(() => account.clearMemories(recipient.id))}>Forget everything about {recipient.name}</GbButton> : null}
      <div className="mt-3"><Notice kind="error">{error}</Notice></div>
    </div>
  );
}

export function RecipientsSection({ memoryConsent, onChanged, onOpen, focusRecipient = "" }: { memoryConsent: boolean; onChanged: () => void; onOpen?: (section: "history" | "wishlist", recipientId?: string) => void; focusRecipient?: string }) {
  const [list, setList] = useState<Recipient[] | null>(null);
  const [editing, setEditing] = useState<string | "new" | null>(null);
  const [detail, setDetail] = useState<Recipient | null>(null);
  const [error, setError] = useState("");

  // Focus follows the view: opening a form moves to its heading, and coming back moves to the list's heading.
  const returning = useRef(false);
  const heading = useRef<HTMLHeadingElement | null>(null);
  const formHeading = useCallback((el: HTMLHeadingElement | null) => {
    if (el) {
      returning.current = true;
      el.focus();
    }
  }, []);
  const listHeading = useCallback((el: HTMLHeadingElement | null) => {
    heading.current = el;
    if (el && returning.current) {
      returning.current = false;
      el.focus();
    }
  }, []);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let live = true;
    account.recipients().then(
      (r) => { if (live) setList(r.recipients); },
      (e) => { if (live) setError(errorText(e)); },
    );
    return () => { live = false; };
  }, [tick]);

  // Arriving from "Manage" on the Gift memory page: open that recipient straight away.
  useEffect(() => {
    if (!focusRecipient) return;
    let live = true;
    account.recipient(focusRecipient).then(
      (r) => { if (live) { setDetail(r); setEditing(r.id); } },
      () => {},
    );
    return () => { live = false; };
  }, [focusRecipient]);

  async function open(id: string) {
    try {
      setDetail(await account.recipient(id));
      setEditing(id);
    } catch (e) {
      setError(errorText(e));
    }
  }
  const refresh = () => {
    setEditing(null);
    setDetail(null);
    setTick((n) => n + 1);
    onChanged();
  };
  const [deleting, setDeleting] = useState<Recipient | null>(null);
  const [status, setStatus] = useState("");
  const closeDelete = useCallback(() => setDeleting(null), []); // stable: the dialog re-focuses its first control whenever this changes
  function deleted(total: number) {
    const name = deleting?.name;
    setDeleting(null);
    refresh();
    setStatus(`Deleted ${name} and ${total} linked record${total === 1 ? "" : "s"}.`);
    requestAnimationFrame(() => heading.current?.focus()); // the card is gone
  }

  if (editing === "new") return <Surface tone="cream" radius="slab" className="p-6 md:p-8"><h2 ref={formHeading} tabIndex={-1} className="mb-4 font-editorial text-2xl font-semibold text-burgundy">New recipient</h2><RecipientForm memoryConsent={memoryConsent} onSaved={refresh} onCancel={() => setEditing(null)} /></Surface>;
  if (editing && detail)
    return (
      <Surface tone="cream" radius="slab" className="p-6 md:p-8">
        <h2 ref={formHeading} tabIndex={-1} className="mb-4 font-editorial text-2xl font-semibold text-burgundy">Edit {detail.name}</h2>
        <RecipientForm initial={detail} memoryConsent={memoryConsent} onSaved={refresh} onCancel={() => { setEditing(null); setDetail(null); }} />
        {detail.memory_enabled && memoryConsent && <Memories recipient={detail} onChanged={async () => setDetail(await account.recipient(detail.id))} />}
      </Surface>
    );

  return (
    <div>
      <div className="flex items-center justify-between gap-3">
        <h2 ref={listHeading} tabIndex={-1} className="font-editorial text-2xl font-semibold text-burgundy">Recipients</h2>
        <GbButton onClick={() => setEditing("new")} data-testid="add-recipient">Add a recipient</GbButton>
      </div>
      <div className="mt-4 space-y-3"><Notice kind="error">{error}</Notice><Notice kind="ok" testId="recipients-status">{status}</Notice></div>
      <DeleteRecipientDialog recipient={deleting} onClose={closeDelete} onDeleted={deleted} />
      {list === null ? <p role="status" className="mt-4 text-ink">Loading…</p> : list.length === 0 ? (
        <p className="mt-4 rounded-plane bg-sage-wash p-5 text-ink" data-testid="no-recipients">No recipients yet. Add someone you buy gifts for and GiftBro can keep their details together.</p>
      ) : (
        <ul className="mt-4 grid gap-4 sm:grid-cols-2" data-testid="recipient-list">
          {list.map((r) => (
            <li key={r.id}>
              <Surface tone="sage" radius="slab" className="p-5">
                <p className="text-lg font-bold text-ink">{r.name}</p>
                <p className="text-[0.9375rem] text-ink/80">
                  {[r.relationship, r.birthday_month_day && `Birthday ${MONTHS[Number(r.birthday_month_day.slice(0, 2)) - 1]} ${Number(r.birthday_month_day.slice(3))}`, Object.keys(r.traits).length ? `${Object.keys(r.traits).length} traits` : null].filter(Boolean).join(" · ") || "No details yet"}
                </p>
                <div className="mt-4 flex flex-wrap gap-2">
                  <GbButton size="sm" variant="secondary" onClick={() => open(r.id)} aria-label={`Edit ${r.name}`}>Edit</GbButton>
                  {onOpen && <GbButton size="sm" variant="quiet" onClick={() => onOpen("history", r.id)} aria-label={`Gift history for ${r.name}`} data-testid="recipient-history">Gift history</GbButton>}
                  <GbButton size="sm" variant="quiet" onClick={() => { setStatus(""); setDeleting(r); }} aria-label={`Delete ${r.name}`} data-testid="recipient-delete">Delete</GbButton>
                </div>
              </Surface>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
