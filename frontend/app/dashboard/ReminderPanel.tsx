"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { GbButton, GbTag, Surface } from "@/components/gb";
import { account, type Reminder, type ReminderAction } from "@/lib/account-client";
import { formatDate, inDays, todayLocal } from "@/lib/calendar";
import { Notice, Select, errorText } from "./ui";

/**
 * In-app reminders: shown here (and in the calendar) while you use GiftBro, only while you have turned reminders on. Nothing is e-mailed or
 * pushed, and GiftBro cannot remind you while you are away. One reminder per occasion and date.
 */
export function ReminderPanel({ onOpen, onRecipient, onChanged, version = 0 }: {
  onOpen: (occasionId: string) => void;
  onRecipient: (recipientId: string) => void;
  onChanged?: () => void;
  /** Change it to reload after occasions were edited elsewhere on the page. */
  version?: number;
}) {
  const [data, setData] = useState<{ enabled: boolean; reminders: Reminder[] } | null>(null);
  const [snooze, setSnooze] = useState<Record<string, string>>({});
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const heading = useRef<HTMLHeadingElement>(null);

  const load = useCallback(async () => {
    try {
      setData(await account.reminders(todayLocal()));
      setError("");
    } catch (e) {
      setError(errorText(e));
      setData((d) => d ?? { enabled: false, reminders: [] });
    }
  }, []);
  useEffect(() => {
    queueMicrotask(() => void load());
  }, [load, version]);

  async function act(r: Reminder, a: Omit<ReminderAction, "occurrence_date">, done: (until?: string) => string) {
    setError("");
    try {
      const out = await account.reminderAction(r.occasion_id, { ...a, occurrence_date: r.occurrence_date }, todayLocal());
      heading.current?.focus(); // the card is about to disappear: keep the keyboard in this section
      await load();
      setStatus(done(out.snoozed_until));
      onChanged?.();
    } catch (e) {
      setError(errorText(e));
    }
  }
  async function enable() {
    setError("");
    try {
      await account.setConsent("reminders", true);
      setStatus("Reminders are on. They appear here while you use GiftBro.");
      heading.current?.focus();
      await load();
      onChanged?.();
    } catch (e) {
      setError(errorText(e));
    }
  }

  return (
    <section aria-labelledby="reminders-h" className="space-y-3" data-testid="reminder-panel">
      <h2 id="reminders-h" ref={heading} tabIndex={-1} className="font-editorial text-2xl font-semibold text-burgundy">Reminders</h2>
      <Notice kind="ok" testId="reminder-status">{status}</Notice>
      <Notice kind="error">{error}</Notice>
      {data === null ? <p role="status" className="text-ink">Loading reminders…</p> : !data.enabled ? (
        <Surface tone="powder-wash" radius="slab" className="space-y-3 p-5 text-ink" data-testid="reminders-off">
          <p>
            Reminders are off. If you turn them on, GiftBro uses the dates in your gift calendar and the reminder days you choose to show reminders on this site. Nothing is e-mailed or pushed, and you can turn them off at any time under Privacy.
          </p>
          <GbButton size="sm" variant="primary" onClick={() => void enable()} data-testid="reminders-enable">Turn on in-app reminders</GbButton>
        </Surface>
      ) : data.reminders.length === 0 ? (
        <p className="rounded-plane bg-sage-wash px-4 py-3 text-ink" data-testid="reminders-none">Nothing is due. A reminder appears when an occasion reaches one of the reminder days you chose.</p>
      ) : (
        <ul className="space-y-3">
          {data.reminders.map((r) => {
            const key = `${r.occasion_id}-${r.occurrence_date}`;
            return (
              <li key={key}>
                <Surface tone="powder-wash" radius="slab" className="space-y-3 p-5" data-testid="reminder">
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="font-bold text-ink">{r.title}</h3>
                    <GbTag tone="burgundy" data-testid="reminder-when">{inDays(r.days_left)}</GbTag>
                  </div>
                  <p className="text-[0.9375rem] text-ink">
                    {formatDate(r.occurrence_date)}{r.recipient_name ? ` · for ${r.recipient_name}` : ""} · your {r.stage}-day reminder{r.from_saved_birthday ? " · from their saved birthday" : ""}
                  </p>
                  <div className="flex flex-wrap items-center gap-2">
                    <GbButton size="sm" variant="primary" onClick={() => onOpen(r.occasion_id)} aria-label={`Open ${r.title}`} data-testid="reminder-open">Open</GbButton>
                    <Link href={`/discover?plan=${r.occasion_id}`} className="inline-flex min-h-9 items-center rounded-full bg-cream px-4 text-[0.8125rem] font-bold text-burgundy" aria-label={`Plan a gift for ${r.title}`} data-testid="reminder-plan">Plan a gift</Link>
                    {r.recipient_id && <GbButton size="sm" variant="quiet" onClick={() => onRecipient(r.recipient_id!)} aria-label={`Open recipient ${r.recipient_name}`}>Open {r.recipient_name}</GbButton>}
                    {r.days_left > 0 && (
                      <span className="flex items-center gap-1">
                        <Select aria-label={`Snooze ${r.title} for`} value={snooze[key] ?? "1"} onChange={(e) => setSnooze((s) => ({ ...s, [key]: e.target.value }))} className="min-h-9 w-auto bg-cream py-1.5 text-[0.8125rem]" data-testid="reminder-snooze-days">
                          <option value="1">1 day</option>
                          <option value="3">3 days</option>
                          <option value="7">7 days</option>
                        </Select>
                        <GbButton size="sm" variant="quiet" aria-label={`Snooze ${r.title}`} onClick={() => void act(r, { action: "snooze", days: Number(snooze[key] ?? "1") }, (until) => `Snoozed ${r.title} until ${until ? formatDate(until) : "later"}.`)} data-testid="reminder-snooze">Snooze</GbButton>
                      </span>
                    )}
                    <GbButton size="sm" variant="quiet" aria-label={`Dismiss the reminder for ${r.title}`} onClick={() => void act(r, { action: "dismiss" }, () => `Dismissed this reminder for ${r.title}. A closer reminder you chose will still appear.`)} data-testid="reminder-dismiss">Dismiss</GbButton>
                    <GbButton size="sm" variant="quiet" aria-label={`Mark ${r.title} as handled`} onClick={() => void act(r, { action: "handled" }, () => `Marked ${r.title} as handled for ${formatDate(r.occurrence_date)}.`)} data-testid="reminder-handled">Mark handled</GbButton>
                  </div>
                </Surface>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
