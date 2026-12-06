"use client";

import Link from "next/link";
import { useCallback, useEffect, useId, useMemo, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { GbButton, GbInput, GbModal, GbTag, GbTextarea, Surface } from "@/components/gb";
import { ConfirmButton } from "@/components/gb/Confirm";
import { GbTabs, tabPanelProps } from "@/components/gb/Tabs";
import { MONTHS, OCCASION_KINDS, REMINDER_DAYS, account, type Gift, type Occasion, type OccasionInput, type OccasionKind, type Recipient, type WishItem } from "@/lib/account-client";
import { addDays, daysBetween, formatDate, gridMove, inDays, iso, monthTitle, monthWeeks, occurrences, parts, todayLocal } from "@/lib/calendar";
import { ReminderPanel } from "./ReminderPanel";
import { Field, Notice, Select, errorText } from "./ui";

const KIND = Object.fromEntries(OCCASION_KINDS) as Record<OccasionKind, string>;
type View = "upcoming" | "month" | "timeline" | "past";
const VIEWS = [["upcoming", "Upcoming"], ["month", "Month"], ["timeline", "Timeline"], ["past", "Past"]] as const;
type Event = { date: string; o: Occasion };
export type OpenSection = (section: "history" | "wishlist" | "recipients" | "privacy", recipientId?: string, record?: { occasion: string }) => void;

const reminderText = (o: Occasion) => (o.remind_days.length ? `Reminders: ${o.remind_days.join(", ")} day${o.remind_days.length === 1 && o.remind_days[0] === 1 ? "" : "s"} before` : "No reminders chosen");

/** The words the gifting tools use for this occasion. */
const occasionWord = (o: Occasion) => (o.kind === "birthday" || o.kind === "anniversary" ? o.kind : o.title);

// --------------------------------------------------------------------------------------------------------------- add / edit
function OccasionForm({ initial, recipients, onSubmit, onCancel }: { initial: Occasion | null; recipients: Recipient[]; onSubmit: (b: OccasionInput) => Promise<string | null>; onCancel: () => void }) {
  const linked = initial?.source === "recipient_birthday";
  const startDate = initial && initial.month && initial.day ? iso(initial.year ?? parts(todayLocal()).y, initial.month, initial.day) : "";
  const [f, setF] = useState({ title: initial?.title ?? "", kind: initial?.kind ?? ("custom" as OccasionKind), recipient: initial?.recipient_id ?? "", date: linked ? "" : startDate, recurring: initial?.recurring ?? true, note: initial?.note ?? "", active: initial?.active ?? true });
  const [days, setDays] = useState<number[]>(initial?.remind_days ?? []);
  const [errors, setErrors] = useState<{ title?: string; date?: string }>({});
  const [failure, setFailure] = useState("");
  const [busy, setBusy] = useState(false);
  const titleRef = useRef<HTMLInputElement>(null);
  const dateRef = useRef<HTMLInputElement>(null);
  const errId = useId();
  const leapDay = f.recurring && f.date.slice(5) === "02-29";

  async function submit(e: FormEvent) {
    e.preventDefault();
    const bad: typeof errors = {};
    if (!f.title.trim()) bad.title = "Give the occasion a name.";
    if (!linked && !/^\d{4}-\d{2}-\d{2}$/.test(f.date)) bad.date = "Choose a date.";
    setErrors(bad);
    setFailure("");
    if (bad.title) return titleRef.current?.focus();
    if (bad.date) return dateRef.current?.focus();
    setBusy(true);
    const body: OccasionInput = { title: f.title.trim(), note: f.note.trim() || null, remind_days: days, active: f.active, ...(linked ? {} : { kind: f.kind, recipient_id: f.recipient || null, date: f.date, recurring: f.recurring }) };
    const problem = await onSubmit(body);
    setBusy(false);
    if (problem) setFailure(problem);
  }

  return (
    <form onSubmit={(e) => void submit(e)} className="grid gap-4 sm:grid-cols-2" aria-label={initial ? "Edit occasion" : "Add occasion"} noValidate data-testid="occasion-form">
      <h2 className="font-editorial text-2xl font-semibold text-burgundy sm:col-span-2">{initial ? "Edit occasion" : "Add an occasion"}</h2>
      <div className="sm:col-span-2">
        <Field label="Name">{(id) => <GbInput ref={titleRef} id={id} value={f.title} maxLength={80} required aria-invalid={!!errors.title} aria-describedby={errors.title ? `${errId}-title` : undefined} onChange={(e) => setF({ ...f, title: e.target.value })} data-testid="occasion-title" />}</Field>
        {errors.title && <p id={`${errId}-title`} role="alert" className="mt-1 px-2 text-[0.875rem] font-bold text-burgundy">{errors.title}</p>}
      </div>
      {linked ? (
        <p className="rounded-plane bg-sage-wash px-4 py-3 text-[0.9375rem] text-ink sm:col-span-2" data-testid="occasion-linked">
          The date comes from {initial?.recipient_name}&apos;s saved birthday{initial?.month && initial.day ? ` (${initial.day} ${MONTHS[initial.month - 1]})` : " (no birthday is saved at the moment)"}. Change it on the recipient. Deleting this occasion stops using it here; the saved birthday stays.
        </p>
      ) : (
        <>
          <Field label="Kind">{(id) => <Select id={id} value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value as OccasionKind })} data-testid="occasion-kind">{OCCASION_KINDS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select>}</Field>
          <Field label="Recipient (optional)">{(id) => <Select id={id} value={f.recipient} onChange={(e) => setF({ ...f, recipient: e.target.value })} data-testid="occasion-recipient"><option value="">No one in particular</option>{recipients.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}</Select>}</Field>
          <div>
            <Field label="Date">{(id) => <GbInput ref={dateRef} id={id} type="date" value={f.date} required aria-invalid={!!errors.date} aria-describedby={errors.date ? `${errId}-date` : undefined} onChange={(e) => setF({ ...f, date: e.target.value })} data-testid="occasion-date" />}</Field>
            {errors.date && <p id={`${errId}-date`} role="alert" className="mt-1 px-2 text-[0.875rem] font-bold text-burgundy">{errors.date}</p>}
          </div>
          <fieldset className="space-y-1">
            <legend className="mb-1.5 text-sm font-bold text-ink">Repeats</legend>
            {([[true, "Every year"], [false, "Once only"]] as const).map(([v, l]) => (
              <label key={l} className="flex min-h-9 items-center gap-2 text-ink">
                <input type="radio" name="recurring" checked={f.recurring === v} onChange={() => setF({ ...f, recurring: v })} className="h-5 w-5 accent-burgundy" />
                {l}
              </label>
            ))}
          </fieldset>
          {leapDay && <p role="status" className="rounded-plane bg-powder-wash px-4 py-3 text-[0.9375rem] text-ink sm:col-span-2" data-testid="leap-note">In years without 29 February, this is marked on 28 February.</p>}
        </>
      )}
      <fieldset className="sm:col-span-2" aria-describedby={`${errId}-remind`}>
        <legend className="mb-1.5 text-sm font-bold text-ink">In-app reminders (optional)</legend>
        <div className="flex flex-wrap gap-x-5 gap-y-1">
          {REMINDER_DAYS.map((n) => (
            <label key={n} className="flex min-h-9 items-center gap-2 text-ink">
              <input type="checkbox" checked={days.includes(n)} onChange={(e) => setDays(e.target.checked ? [...days, n] : days.filter((x) => x !== n))} className="h-5 w-5 accent-burgundy" data-testid={`remind-${n}`} />
              {n} day{n === 1 ? "" : "s"} before
            </label>
          ))}
        </div>
        <p id={`${errId}-remind`} className="mt-1 text-[0.8125rem] text-ink/80">None is chosen for you. Reminders appear on this site only, while reminders are on under Privacy. Nothing is e-mailed or pushed.</p>
      </fieldset>
      <label className="flex min-h-9 items-center gap-2 text-ink sm:col-span-2">
        <input type="checkbox" checked={f.active} onChange={(e) => setF({ ...f, active: e.target.checked })} className="h-5 w-5 accent-burgundy" data-testid="occasion-active" />
        Active (a paused occasion stays in the calendar but sends no reminders)
      </label>
      <div className="sm:col-span-2"><Field label="Notes (optional)">{(id) => <GbTextarea id={id} rows={2} maxLength={500} value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} />}</Field></div>
      <div className="flex flex-wrap gap-3 sm:col-span-2">
        <GbButton type="submit" disabled={busy} data-testid="occasion-save">{busy ? "Saving…" : initial ? "Save changes" : "Add occasion"}</GbButton>
        <GbButton variant="quiet" onClick={onCancel}>Cancel</GbButton>
      </div>
      <div className="sm:col-span-2"><Notice kind="error">{failure}</Notice></div>
    </form>
  );
}

// --------------------------------------------------------------------------------------------------------------- one occasion, ready to plan
function OccasionDetail({ occasion, memoryConsent, onOpen }: { occasion: Occasion; memoryConsent: boolean; onOpen: OpenSection }) {
  const [data, setData] = useState<{ recipient: Recipient | null; gifts: Gift[]; wishes: WishItem[] } | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let live = true;
    void (async () => {
      try {
        const rid = occasion.recipient_id;
        const [recipient, g, w] = await Promise.all([rid ? account.recipient(rid) : Promise.resolve(null), account.gifts(), account.wishlist()]);
        if (live) setData({ recipient, gifts: rid ? g.gifts.filter((x) => x.recipient_id === rid) : [], wishes: rid ? w.items.filter((x) => x.recipient_id === rid && x.status === "saved") : [] });
      } catch (e) {
        if (live) setError(errorText(e));
      }
    })();
    return () => {
      live = false;
    };
  }, [occasion.recipient_id]);
  const r = data?.recipient;
  const memoryOn = memoryConsent && !!r?.memory_enabled;
  const link = "inline-flex min-h-11 items-center rounded-full px-5 text-[0.9375rem] font-bold";
  return (
    <div className="space-y-5" data-testid="occasion-detail">
      <div>
        <h2 className="pr-12 font-editorial text-3xl font-semibold text-burgundy">{occasion.title}</h2>
        <p className="mt-1 text-ink">
          {occasion.next_date ? `${formatDate(occasion.next_date)} (${inDays(occasion.days_left!)})` : occasion.needs_date ? "No date: the saved birthday was removed" : "This date has passed"}
          {occasion.recipient_name ? ` · for ${occasion.recipient_name}` : ""} · {KIND[occasion.kind]}
        </p>
        {occasion.note && <p className="mt-1 text-ink/90">{occasion.note}</p>}
      </div>
      <Notice kind="error">{error}</Notice>
      {!data && !error ? <p role="status" className="text-ink">Gathering what you have saved…</p> : null}
      {data && occasion.recipient_id && (
        <div className="grid gap-4 md:grid-cols-3">
          <section aria-label="Previous gifts" data-testid="detail-history">
            <h3 className="font-bold text-burgundy">Previous gifts</h3>
            {data.gifts.length ? <ul className="mt-1 space-y-1 text-[0.9375rem] text-ink">{data.gifts.slice(0, 5).map((g) => <li key={g.id}>{g.title} ({g.status}{g.event_date ? `, ${formatDate(g.event_date, { month: "short", year: "numeric" })}` : ""})</li>)}</ul> : <p className="mt-1 text-[0.9375rem] text-ink">None recorded.</p>}
          </section>
          <section aria-label="Saved preferences" data-testid="detail-preferences">
            <h3 className="font-bold text-burgundy">Saved preferences</h3>
            {memoryOn && r?.memories?.length ? <ul className="mt-1 space-y-1 text-[0.9375rem] text-ink">{r.memories.map((m) => <li key={m.id}><strong>{m.kind}:</strong> {m.text}</li>)}</ul>
              : <p className="mt-1 text-[0.9375rem] text-ink">{memoryOn ? "Nothing remembered yet." : "Memory is off, so none are shown or used."}</p>}
            {r && Object.keys(r.traits ?? {}).length > 0 && <p className="mt-1 text-[0.875rem] text-ink/85">From their profile: {Object.keys(r.traits).join(", ")}.</p>}
          </section>
          <section aria-label="Wishlist ideas" data-testid="detail-wishlist">
            <h3 className="font-bold text-burgundy">Wishlist ideas</h3>
            {data.wishes.length ? <ul className="mt-1 space-y-1 text-[0.9375rem] text-ink">{data.wishes.slice(0, 5).map((w) => <li key={w.id}>{w.title} ({w.type_label})</li>)}</ul> : <p className="mt-1 text-[0.9375rem] text-ink">Nothing saved yet.</p>}
          </section>
        </div>
      )}
      <nav aria-label={`Plan ${occasion.title}`} className="flex flex-wrap gap-2">
        <Link href={`/discover?plan=${occasion.id}`} className={`${link} bg-burgundy text-cream`} data-testid="detail-plan">Explore gift ideas</Link>
        <Link href={`/bundler?plan=${occasion.id}`} className={`${link} bg-powder text-ink`} data-testid="detail-bundle">Build a bundle</Link>
        <Link href={`/studio?plan=${occasion.id}`} className={`${link} bg-powder text-ink`} data-testid="detail-studio">Design a concept</Link>
        {occasion.recipient_id && (
          <>
            <GbButton variant="secondary" onClick={() => onOpen("history", occasion.recipient_id!)} data-testid="detail-open-history">All past gifts</GbButton>
            <GbButton variant="secondary" onClick={() => onOpen("wishlist", occasion.recipient_id!)} data-testid="detail-open-wishlist">Their wishlist</GbButton>
            <GbButton variant="secondary" onClick={() => onOpen("history", occasion.recipient_id!, { occasion: occasionWord(occasion) })} data-testid="detail-record">Record a gift</GbButton>
          </>
        )}
      </nav>
    </div>
  );
}

// --------------------------------------------------------------------------------------------------------------- month grid
function MonthGrid({ events, today }: { events: (from: string, to: string) => Event[]; today: string }) {
  const [focus, setFocus] = useState(today);
  const { y, m } = parts(focus);
  const grid = useRef<HTMLDivElement>(null);
  const move = useRef(false);
  const byDate = useMemo(() => {
    const map = new Map<string, Event[]>();
    for (const e of events(iso(y, m, 1), addDays(iso(y, m, 1), 30))) if (parts(e.date).m === m) map.set(e.date, [...(map.get(e.date) ?? []), e]);
    return map;
  }, [events, y, m]);
  useEffect(() => {
    if (!move.current) return;
    move.current = false;
    grid.current?.querySelector<HTMLButtonElement>(`[data-date="${focus}"]`)?.focus();
  }, [focus]);
  const onKey = (e: KeyboardEvent) => {
    const next = gridMove(focus, e.key);
    if (!next) return;
    e.preventDefault();
    move.current = true;
    setFocus(next);
  };
  const shift = (key: "PageUp" | "PageDown") => setFocus(gridMove(focus, key)!);
  const selected = byDate.get(focus) ?? [];
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 id="month-title" aria-live="polite" className="font-editorial text-2xl font-semibold text-burgundy" data-testid="month-title">{monthTitle(y, m)}</h3>
        <div className="flex flex-wrap gap-2">
          <GbButton size="sm" variant="secondary" onClick={() => shift("PageUp")} data-testid="month-prev">Previous month</GbButton>
          <GbButton size="sm" variant="secondary" onClick={() => setFocus(today)}>Today</GbButton>
          <GbButton size="sm" variant="secondary" onClick={() => shift("PageDown")} data-testid="month-next">Next month</GbButton>
        </div>
      </div>
      <p id="grid-help" className="text-[0.8125rem] text-ink/80">Arrow keys move by day and week, Home and End to the start and end of a week, Page Up and Page Down by month.</p>
      <div ref={grid} role="grid" aria-labelledby="month-title" aria-describedby="grid-help" onKeyDown={onKey} className="space-y-1" data-testid="month-grid">
        <div role="row" className="grid grid-cols-7 gap-1">
          {["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"].map((d) => (
            <span key={d} role="columnheader" aria-label={d} className="text-center text-[0.75rem] font-bold text-ink">{d.slice(0, 2)}</span>
          ))}
        </div>
        {monthWeeks(y, m).map((week, i) => (
          <div key={i} role="row" className="grid grid-cols-7 gap-1">
            {week.map((d, j) => {
              if (!d) return <span key={j} role="gridcell" />;
              const here = byDate.get(d) ?? [];
              const label = `${formatDate(d)}${d === today ? ", today" : ""}${here.length ? `, ${here.length} occasion${here.length === 1 ? "" : "s"}: ${here.map((e) => e.o.title).join(", ")}` : ""}`;
              return (
                <span key={d} role="gridcell" aria-selected={d === focus}>
                  <button type="button" data-date={d} tabIndex={d === focus ? 0 : -1} aria-label={label} aria-current={d === today ? "date" : undefined} onClick={() => setFocus(d)}
                    className={`flex min-h-12 w-full flex-col items-center justify-center rounded-plane text-[0.875rem] sm:min-h-16 ${d === focus ? "bg-burgundy text-cream" : here.length ? "bg-powder text-ink" : "bg-sage-wash text-ink"} ${d === today ? "font-bold underline underline-offset-4" : ""}`}>
                    <span>{parts(d).d}</span>
                    {here.length > 0 && <span aria-hidden className="text-[0.6875rem] font-bold">● {here.length}</span>}
                  </button>
                </span>
              );
            })}
          </div>
        ))}
      </div>
      <div role="status" aria-live="polite" className="rounded-plane bg-sage-wash px-4 py-3 text-ink" data-testid="month-selected">
        <strong>{formatDate(focus)}:</strong> {selected.length ? selected.map((e) => e.o.title).join(", ") : "no occasions"}
      </div>
    </div>
  );
}

// --------------------------------------------------------------------------------------------------------------- the calendar
export function CalendarSection({ memoryConsent, onOpen, onChanged, focusOccasion = "" }: { memoryConsent: boolean; onOpen: OpenSection; onChanged: () => void; focusOccasion?: string }) {
  const [today] = useState(todayLocal);
  const [list, setList] = useState<Occasion[] | null>(null);
  const [recipients, setRecipients] = useState<Recipient[]>([]);
  const [view, setView] = useState<View>("upcoming");
  const [fRec, setFRec] = useState("");
  const [fKind, setFKind] = useState("");
  const [modal, setModal] = useState<{ kind: "form" | "detail"; id: string | null } | null>(focusOccasion ? { kind: "detail", id: focusOccasion } : null);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [version, setVersion] = useState(0);
  const heading = useRef<HTMLHeadingElement>(null);
  const closeModal = useCallback(() => setModal(null), []);

  const load = useCallback(async () => {
    try {
      const [o, r] = await Promise.all([account.occasions(todayLocal()), account.recipients()]);
      setList(o.occasions);
      setRecipients(r.recipients);
      setError("");
    } catch (e) {
      setError(errorText(e));
      setList((c) => c ?? []);
    }
  }, []);
  useEffect(() => {
    queueMicrotask(() => void load());
  }, [load]);
  const refresh = async () => {
    await load();
    setVersion((v) => v + 1);
    onChanged();
  };

  const shown = useMemo(() => (list ?? []).filter((o) => (!fRec || (fRec === "none" ? !o.recipient_id : o.recipient_id === fRec)) && (!fKind || o.kind === fKind)), [list, fRec, fKind]);
  const events = useCallback((from: string, to: string): Event[] => shown.flatMap((o) => occurrences(o, from, to).map((date) => ({ date, o }))).sort((a, b) => a.date.localeCompare(b.date) || a.o.title.localeCompare(b.o.title)), [shown]);

  async function save(b: OccasionInput, id: string | null): Promise<string | null> {
    try {
      if (id) await account.updateOccasion(id, b, today);
      else await account.addOccasion(b, today);
      closeModal();
      setStatus(id ? "Changes saved." : "Occasion added.");
      await refresh();
      return null;
    } catch (e) {
      return errorText(e);
    }
  }
  async function addBirthday(r: Recipient) {
    setError("");
    try {
      const o = await account.addOccasion({ source: "recipient_birthday", recipient_id: r.id }, today);
      await refresh();
      setStatus(`${r.name}'s saved birthday is now in your calendar. Choose reminder days if you want them.`);
      setModal({ kind: "form", id: o.id }); // offer the reminder choices straight away; none is pre-selected
    } catch (e) {
      setError(errorText(e));
    }
  }
  async function remove(o: Occasion) {
    try {
      await account.deleteOccasion(o.id);
      heading.current?.focus();
      setStatus(`Deleted “${o.title}”.`);
      await refresh();
    } catch (e) {
      setError(errorText(e));
    }
  }
  async function handled(o: Occasion, date: string, done: boolean) {
    try {
      await account.reminderAction(o.id, { action: done ? "handled" : "unhandled", occurrence_date: date }, today);
      setStatus(done ? `Marked “${o.title}” as handled for ${formatDate(date)}.` : `“${o.title}” is no longer marked handled.`);
      await refresh();
    } catch (e) {
      setError(errorText(e));
    }
  }

  const offers = recipients.filter((r) => r.birthday_month_day && !(list ?? []).some((o) => o.source === "recipient_birthday" && o.recipient_id === r.id));
  const modalOccasion = modal?.id ? list?.find((o) => o.id === modal.id) ?? null : null;

  const card = (e: Event, past = false) => {
    const { o, date } = e;
    const done = o.handled_dates.includes(date);
    return (
      <li key={`${o.id}-${date}`}>
        <Surface tone="sage" radius="slab" className="space-y-2 p-5" data-testid="occasion-card">
          <div className="flex flex-wrap items-center gap-2">
            <h4 className="font-bold text-ink" data-testid="occasion-card-title">{o.title}</h4>
            <GbTag tone="powder">{KIND[o.kind]}</GbTag>
            {!o.active && <GbTag tone="wash">Paused</GbTag>}
            {done && <GbTag tone="burgundy">Handled</GbTag>}
          </div>
          <p className="text-[0.9375rem] text-ink" data-testid="occasion-card-when">
            {formatDate(date)} ({inDays(daysBetween(today, date))}){o.recipient_name ? ` · for ${o.recipient_name}` : ""} · {o.recurring ? "every year" : "once"}
          </p>
          <p className="text-[0.875rem] text-ink/85">{reminderText(o)}{o.snoozed_until && o.snoozed_until > today && date === o.next_date ? ` · snoozed until ${formatDate(o.snoozed_until)}` : ""}</p>
          <div className="flex flex-wrap gap-2">
            <GbButton size="sm" variant="primary" onClick={() => setModal({ kind: "detail", id: o.id })} aria-label={`Open ${o.title}`} data-testid="occasion-open">Open</GbButton>
            {!past && <Link href={`/discover?plan=${o.id}`} className="inline-flex min-h-9 items-center rounded-full bg-cream px-4 text-[0.8125rem] font-bold text-burgundy" aria-label={`Plan a gift for ${o.title}`}>Plan a gift</Link>}
            <GbButton size="sm" variant="quiet" onClick={() => void handled(o, date, !done)} aria-label={done ? `Undo handled for ${o.title}, ${formatDate(date)}` : `Mark ${o.title}, ${formatDate(date)}, as handled`} data-testid="occasion-handled">{done ? "Undo handled" : "Mark handled"}</GbButton>
            <GbButton size="sm" variant="quiet" onClick={() => setModal({ kind: "form", id: o.id })} aria-label={`Edit ${o.title}`} data-testid="occasion-edit">Edit</GbButton>
            <ConfirmButton label="Delete" ariaLabel={`Delete ${o.title}`} question="Delete?" yesLabel={`Yes, delete ${o.title}`} onYes={() => void remove(o)} testId="occasion-delete" />
          </div>
        </Surface>
      </li>
    );
  };
  const group = (title: string, items: Event[], empty: string, testId: string, past = false) => (
    <section aria-label={title} className="space-y-3" data-testid={testId}>
      <h3 className="font-editorial text-xl font-semibold text-burgundy">{title}</h3>
      {items.length ? <ul className="grid gap-3 md:grid-cols-2">{items.map((e) => card(e, past))}</ul> : <p className="rounded-plane bg-sage-wash px-4 py-3 text-ink">{empty}</p>}
    </section>
  );
  const byMonth = (items: Event[]) => {
    const m = new Map<string, Event[]>();
    for (const e of items) m.set(monthTitle(parts(e.date).y, parts(e.date).m), [...(m.get(monthTitle(parts(e.date).y, parts(e.date).m)) ?? []), e]);
    return [...m.entries()];
  };
  // Past: every occurrence in the last year, plus older one-time occasions (which would otherwise never be seen again).
  const past = () => {
    const recent = events(addDays(today, -365), addDays(today, -1));
    const older = shown.filter((o) => !o.recurring).flatMap((o) => occurrences(o, "1900-01-01", addDays(today, -366)).map((date) => ({ date, o })));
    return [...recent, ...older].sort((a, b) => b.date.localeCompare(a.date));
  };
  const undated = shown.filter((o) => o.needs_date);

  return (
    <section aria-labelledby="calendar-h" className="space-y-6" data-testid="calendar-section">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2 id="calendar-h" ref={heading} tabIndex={-1} className="font-editorial text-3xl font-semibold text-burgundy">Gift calendar</h2>
          <p className="mt-1 max-w-[42rem] text-[0.9375rem] text-ink">Birthdays, anniversaries and other days you want to plan for. GiftBro stores what you enter here with your account and uses it to show this calendar and your reminders. Edit or delete any occasion at any time.</p>
        </div>
        <GbButton onClick={() => setModal({ kind: "form", id: null })} data-testid="occasion-add">Add occasion</GbButton>
      </div>
      <Notice kind="error">{error}</Notice>
      <Notice kind="ok" testId="calendar-status">{status}</Notice>

      <ReminderPanel version={version} onChanged={() => { void load(); onChanged(); }} onOpen={(id) => setModal({ kind: "detail", id })} onRecipient={(rid) => onOpen("recipients", rid)} />

      {offers.length > 0 && list !== null && (
        <section aria-label="Saved birthdays" className="space-y-2" data-testid="birthday-offers">
          <h3 className="font-bold text-ink">Saved birthdays you are not using here</h3>
          <ul className="space-y-2">
            {offers.map((r) => (
              <li key={r.id} className="flex flex-wrap items-center justify-between gap-3 rounded-plane bg-powder-wash px-4 py-3 text-ink">
                <span>{r.name}: {Number(r.birthday_month_day!.slice(3))} {MONTHS[Number(r.birthday_month_day!.slice(0, 2)) - 1]}. It is not in your calendar unless you add it.</span>
                <GbButton size="sm" variant="secondary" className="bg-cream" onClick={() => void addBirthday(r)} aria-label={`Use ${r.name}'s saved birthday in the calendar`} data-testid="use-birthday">Use this birthday</GbButton>
              </li>
            ))}
          </ul>
        </section>
      )}

      {list === null ? <p role="status" className="text-ink">Loading your calendar…</p> : list.length === 0 ? (
        <Surface tone="powder-wash" radius="slab" className="p-6 text-ink" data-testid="calendar-empty">No occasions yet. Add one, or use a saved birthday. Nothing is added for you.</Surface>
      ) : (
        <>
          <Surface tone="cream" radius="slab" className="grid gap-3 p-4 shadow-soft sm:grid-cols-2" role="search" aria-label="Filter occasions">
            <Field label="Recipient">{(id) => <Select id={id} value={fRec} onChange={(e) => setFRec(e.target.value)} data-testid="calendar-filter-recipient"><option value="">Everyone</option><option value="none">No one in particular</option>{recipients.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}</Select>}</Field>
            <Field label="Category">{(id) => <Select id={id} value={fKind} onChange={(e) => setFKind(e.target.value)} data-testid="calendar-filter-kind"><option value="">All categories</option>{OCCASION_KINDS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select>}</Field>
          </Surface>
          <p role="status" className="text-[0.875rem] text-ink/85" data-testid="calendar-count">{shown.length} of {list.length} occasions shown</p>
          <GbTabs label="Calendar views" idPrefix="cal" tabs={VIEWS} value={view} onChange={setView} />
          <div {...tabPanelProps("cal", view)} className="space-y-6">
            {view === "upcoming" && (
              <>
                {group("Next 7 days", events(today, addDays(today, 7)), "Nothing in the next 7 days.", "next-7")}
                {group("Days 8 to 30", events(addDays(today, 8), addDays(today, 30)), "Nothing else within 30 days.", "next-30")}
                {undated.length > 0 && <p className="rounded-plane bg-burgundy-wash px-4 py-3 text-ink">No date (saved birthday removed): {undated.map((o) => o.title).join(", ")}.</p>}
              </>
            )}
            {view === "month" && <MonthGrid events={events} today={today} />}
            {view === "timeline" && (() => {
              const months = byMonth(events(today, addDays(today, 365)));
              return months.length ? <ol className="space-y-6" aria-label="The next twelve months" data-testid="calendar-timeline">{months.map(([m, items]) => <li key={m}>{group(m, items, "", "timeline-month")}</li>)}</ol> : <p className="rounded-plane bg-sage-wash px-4 py-3 text-ink">Nothing in the next twelve months.</p>;
            })()}
            {view === "past" && group("Past occasions", past().slice(0, 60), "Nothing in the past yet.", "past-list", true)}
          </div>
        </>
      )}

      <GbModal open={modal !== null && (modal.id === null || modalOccasion !== null)} onClose={closeModal} label={modal?.kind === "detail" ? `Plan for ${modalOccasion?.title ?? "occasion"}` : modal?.id ? "Edit occasion" : "Add occasion"} className="max-w-3xl p-6 md:p-8">
        {modal?.kind === "form" && <OccasionForm key={modal.id ?? "new"} initial={modalOccasion} recipients={recipients} onSubmit={(b) => save(b, modal.id)} onCancel={closeModal} />}
        {modal?.kind === "detail" && modalOccasion && <OccasionDetail occasion={modalOccasion} memoryConsent={memoryConsent} onOpen={onOpen} />}
      </GbModal>
    </section>
  );
}
