"use client";

import { useEffect, useState, type FormEvent } from "react";
import { GbButton, GbInput, Surface } from "@/components/gb";
import { account, type Consent, type DashboardData, type DataRetention } from "@/lib/account-client";
import { Field, Notice, errorText } from "./ui";

// Wording is a product DRAFT that needs human review (see docs/ACCOUNTS.md section 9e). The version string is stored with each consent record
// by the API: change it there whenever this wording changes materially.
const COPY: Record<Consent["kind"], { title: string; body: string; available: boolean }> = {
  memory: {
    title: "Remember details about recipients",
    body: "What: likes, dislikes, styles, things they own, allergies and notes that you type, or that you approve when GiftBro offers them from a chat. Nothing is saved without your say. Why: to shape suggestions when you choose that person while finding, bundling or designing a gift. Saved notes are not sent to an AI model. Memory must also be on for each person. To withdraw: untick this at any time. Every saved note is deleted straight away, and the explanations in your wishlist items, concepts and bundles that repeat them are removed; the items themselves, your own words and gift names stay.",
    available: true,
  },
  reminders: {
    title: "In-app occasion reminders",
    body: "What: the dates in your gift calendar and the reminder days you choose. Why: to show you a reminder on this site, only while you are using it. Nothing is e-mailed or pushed. A saved birthday is used only if you add it to the calendar. To withdraw: untick this at any time; reminders stop. Your occasions, and what you dismissed or snoozed, stay until you delete the occasion.",
    available: true,
  },
  image_analysis: { title: "Photo ideas", body: "For future image-based gift ideas. Not built yet, so no images are accepted or stored.", available: false },
  analytics: { title: "Usage analytics", body: "No analytics are collected by GiftBro today.", available: false },
};

export function PrivacySection({ data, onChanged, onDeleted }: { data: DashboardData; onChanged: () => void; onDeleted: () => void }) {
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  // The switch responds at once and is rolled back if the server refuses, so it never looks unresponsive.
  const [shown, setShown] = useState<Partial<Record<Consent["kind"], boolean>>>({});

  const [retention, setRetention] = useState<DataRetention | null>(null);
  useEffect(() => {
    let live = true;
    account.dataRetention().then((r) => live && setRetention(r), () => {});
    return () => {
      live = false;
    };
  }, []);
  const days = retention?.retention_days ?? 30;
  // Nothing is called encrypted unless the server checked it just now.
  const checked =
    retention?.encryption === "verified" ? "The backup copies that exist right now were checked and are encrypted."
    : retention?.encryption === "none" ? "No backup copies exist right now. GiftBro writes a backup only if it can encrypt and check it."
    : retention ? "GiftBro could not verify that every backup copy that exists right now is encrypted."
    : "The state of the backup copies could not be checked just now.";
  const backupText = `Deleted information may remain in backup copies of the database until they expire, at most ${days} days after each backup was made; GiftBro then removes them. ${checked} Copies made by other means, such as the hosting provider's own, are not covered.`;

  async function toggle(c: Consent, granted: boolean) {
    setError(""); setMsg("");
    setShown((s) => ({ ...s, [c.kind]: granted }));
    try {
      await account.setConsent(c.kind, granted);
      setMsg(granted ? `${COPY[c.kind].title}: on.` : `${COPY[c.kind].title}: off.${c.kind === "memory" ? " Saved notes were deleted." : ""}`);
      onChanged();
    } catch (e) {
      setShown((s) => { const n = { ...s }; delete n[c.kind]; return n; });
      setError(errorText(e));
    }
  }

  async function download() {
    setError(""); setMsg("");
    try {
      const blob = new Blob([JSON.stringify(await account.exportData(), null, 2)], { type: "application/json" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = "giftbro-my-data.json";
      a.click();
      URL.revokeObjectURL(a.href);
      setMsg("Your data was downloaded.");
    } catch (e) { setError(errorText(e)); }
  }

  async function del(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    setBusy(true); setError("");
    try {
      await account.deleteAccount(String(new FormData(e.currentTarget).get("password") ?? ""));
      onDeleted();
    } catch (err) { setError(errorText(err)); setBusy(false); }
  }

  async function claim(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    setBusy(true); setError(""); setMsg("");
    try {
      const r = await account.claimLegacy(String(new FormData(e.currentTarget).get("password") ?? ""));
      setMsg(`Copied ${r.history_rows} earlier searches and ${r.favorites_rows} saved gifts to your account.`);
      onChanged();
    } catch (err) { setError(errorText(err)); }
    finally { setBusy(false); }
  }

  return (
    <div className="space-y-8">
      <section aria-labelledby="consents-h">
        <h2 id="consents-h" className="font-editorial text-2xl font-semibold text-burgundy">Your choices</h2>
        <p className="mt-2 text-[0.9375rem] text-ink">Everything optional is off until you turn it on, and you can turn it off again here at any time.</p>
        <p className="mt-2 rounded-plane bg-burgundy-wash px-4 py-2.5 text-[0.9375rem] text-ink" data-testid="consent-draft">This wording is a draft that still needs human review. It is not legal advice or a statement of compliance.</p>
        <details className="mt-3 rounded-plane bg-powder-wash px-4 py-3 text-[0.9375rem] text-ink" data-testid="storage-explainer">
          <summary className="min-h-9 cursor-pointer font-bold">What GiftBro stores, why, and how to delete it</summary>
          <dl className="mt-2 space-y-3">
            <div><dt className="font-bold">Your account (e-mail, name, password, preferences, choices)</dt><dd>To sign you in and keep your settings. The password is stored only in a scrambled (hashed) form. Delete it by deleting your account below.</dd></div>
            <div><dt className="font-bold">Recipients (name, relationship, birthday, age group, traits)</dt><dd>To organise gifting. Relationship and traits shape suggestions only when you choose that person. A birthday is not used for suggestions, and appears in the calendar only if you add it. Edit or delete under Recipients.</dd></div>
            <div><dt className="font-bold">Remembered notes</dt><dd>Only with memory on, and only what you type or approve. Used for suggestions when you choose that person. Forget one or all under Recipients, or turn memory off for the person or here.</dd></div>
            <div><dt className="font-bold">Occasions and reminder choices</dt><dd>For the calendar and in-app reminders. They change suggestions only if you choose to plan one, which fills in the occasion. Delete them in the calendar.</dd></div>
            <div><dt className="font-bold">Gift history, wishlist and bundles</dt><dd>Your own records, including any amounts and picture links you enter. History is used to point out possible repeats, and saved wishlist ideas can be included in a bundle. Delete each item where it is listed.</dd></div>
            <div data-testid="storage-copies"><dt className="font-bold">Copies inside saved items</dt><dd>Explanations saved with a wishlist item, concept or bundle can repeat a remembered note (for example “you saved that Mum likes gardening”). Turning memory off, forgetting a note or changing it removes those copies, and the generated title or description of a concept that quoted it. What you wrote yourself stays, and so do gift names such as “Gardening tool set”: delete the item if you want its name gone.</dd></div>
            <div><dt className="font-bold">Deleting one recipient</dt><dd>You are shown what will be deleted and asked to confirm: their details, traits, notes, gift history, occasions, wishlist items and bundles. Records for other people are kept.</dd></div>
            <div data-testid="storage-chats"><dt className="font-bold">Chats in Discover</dt><dd>Held in the server&apos;s memory for two hours and not saved to your account. Your browser keeps only an id for the current tab. If the person running this site has switched on Google&apos;s Gemini, what you type in a chat that uses no saved recipient or occasion may be sent to it to understand your request. Chats that use saved details are never sent.</dd></div>
            <div><dt className="font-bold">In this browser</dt><dd>Products you hearted are kept only in this browser. They are removed when you sign out, when your session ends while a page is open, and when you delete your account. If a session expires while GiftBro is closed they stay until you sign out or clear the site&apos;s data.</dd></div>
            <div><dt className="font-bold">Downloading and deleting everything</dt><dd>Use the buttons below. Deleting your account removes your records; a note that an account was deleted, which does not identify you, is kept.</dd></div>
            <div data-testid="storage-backups"><dt className="font-bold">Backups</dt><dd>{backupText}</dd></div>
          </dl>
        </details>
        <ul className="mt-4 space-y-3">
          {data.consents.map((c) => (
            <li key={c.kind}>
              <Surface tone="sage" radius="plane" className="p-4">
                <label className="flex items-start gap-3">
                  <input type="checkbox" className="mt-1 h-5 w-5 accent-burgundy" checked={shown[c.kind] ?? c.granted} disabled={!COPY[c.kind].available} onChange={(e) => toggle(c, e.target.checked)} data-testid={`consent-${c.kind}`} />
                  <span>
                    <span className="block font-bold text-ink">{COPY[c.kind].title}</span>
                    <span className="block text-[0.9375rem] text-ink/80">{COPY[c.kind].body}</span>
                  </span>
                </label>
              </Surface>
            </li>
          ))}
        </ul>
      </section>

      {data.legacy.claim_available && (
        <section aria-labelledby="claim-h">
          <h2 id="claim-h" className="font-editorial text-2xl font-semibold text-burgundy">Earlier data</h2>
          <p className="mt-2 text-[0.9375rem] text-ink">This server holds GiftBro searches and saved gifts from before accounts existed. They can be copied to one account, once. The original file is not changed.</p>
          <form onSubmit={claim} className="mt-3 flex flex-wrap items-end gap-3">
            <Field label="Confirm your password">{(id) => <GbInput id={id} name="password" type="password" autoComplete="current-password" required />}</Field>
            <GbButton type="submit" variant="secondary" disabled={busy}>Copy earlier data to my account</GbButton>
          </form>
        </section>
      )}

      <section aria-labelledby="data-h">
        <h2 id="data-h" className="font-editorial text-2xl font-semibold text-burgundy">Your data</h2>
        <div className="mt-3 flex flex-wrap gap-3">
          <GbButton variant="secondary" onClick={download} data-testid="export">Download my data</GbButton>
          <GbButton variant="quiet" onClick={() => setConfirmDelete((v) => !v)} aria-expanded={confirmDelete} data-testid="delete-toggle">Delete my account</GbButton>
        </div>
        {confirmDelete && (
          <form onSubmit={del} className="mt-4 space-y-4 rounded-slab bg-burgundy-wash p-5" data-testid="delete-form">
            <p className="text-[0.9375rem] text-ink"><strong>This permanently deletes your account and everything stored with it</strong>: recipients, notes, occasions, gift history, wishlist, bundles, preferences and choices. It cannot be undone. Backup copies may hold it until they expire (see “Backups” above).</p>
            <Field label="Enter your password to confirm">{(id) => <GbInput id={id} name="password" type="password" autoComplete="current-password" required />}</Field>
            <GbButton type="submit" disabled={busy} data-testid="delete-confirm">{busy ? "Deleting…" : "Permanently delete my account"}</GbButton>
          </form>
        )}
      </section>
      <Notice kind="ok" testId="privacy-ok">{msg}</Notice>
      <Notice kind="error" testId="privacy-error">{error}</Notice>
    </div>
  );
}
