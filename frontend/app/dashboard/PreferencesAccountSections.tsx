"use client";

import { useState, type FormEvent } from "react";
import { GbButton, GbInput, Surface } from "@/components/gb";
import { account, type AccountUser, type Preferences } from "@/lib/account-client";
import { Field, Notice, errorText } from "./ui";

const list = (s: string) => s.split(",").map((x) => x.trim()).filter(Boolean).slice(0, 12);
const num = (v: FormDataEntryValue | null) => {
  const s = String(v ?? "").trim();
  return s === "" ? undefined : Math.round(Number(s));
};

export function PreferencesSection({ initial, onSaved }: { initial: Preferences; onSaved: () => void }) {
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    const f = new FormData(e.currentTarget);
    const p: Preferences = { default_budget_min: num(f.get("min")), default_budget_max: num(f.get("max")), gift_style: list(String(f.get("style") ?? "")), excluded_categories: list(String(f.get("excl") ?? "")) };
    if ([p.default_budget_min, p.default_budget_max].some((v) => v !== undefined && !(v >= 0))) return setError("Budgets must be zero or more.");
    if (p.default_budget_min !== undefined && p.default_budget_max !== undefined && p.default_budget_min > p.default_budget_max) return setError("The lowest budget can't be above the highest.");
    setBusy(true); setError(""); setMsg("");
    try {
      await account.savePreferences(p);
      setMsg("Preferences saved.");
      onSaved();
    } catch (err) { setError(errorText(err)); }
    finally { setBusy(false); }
  }
  return (
    <div>
      <h2 className="font-editorial text-2xl font-semibold text-burgundy">Preferences</h2>
      <p className="mt-2 text-[0.9375rem] text-ink/80">Saved with your account so they are there next time. They are stored; using them to shape recommendations comes in a later release.</p>
      <Surface tone="cream" radius="slab" className="mt-4 p-6 md:p-8">
        <form onSubmit={save} className="space-y-5" noValidate>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Usual lowest budget (₹)">{(id) => <GbInput id={id} name="min" type="number" inputMode="numeric" min={0} max={10000000} defaultValue={initial.default_budget_min ?? ""} />}</Field>
            <Field label="Usual highest budget (₹)">{(id) => <GbInput id={id} name="max" type="number" inputMode="numeric" min={0} max={10000000} defaultValue={initial.default_budget_max ?? ""} />}</Field>
          </div>
          <Field label="Gift styles you like" hint="Separate with commas, for example: minimal, handmade">{(id, d) => <GbInput id={id} name="style" aria-describedby={d} defaultValue={(initial.gift_style ?? []).join(", ")} />}</Field>
          <Field label="Categories to avoid" hint="Separate with commas">{(id, d) => <GbInput id={id} name="excl" aria-describedby={d} defaultValue={(initial.excluded_categories ?? []).join(", ")} />}</Field>
          <Notice kind="error" testId="prefs-error">{error}</Notice>
          <Notice kind="ok" testId="prefs-ok">{msg}</Notice>
          <GbButton type="submit" disabled={busy} data-testid="prefs-save">{busy ? "Saving…" : "Save preferences"}</GbButton>
        </form>
      </Surface>
    </div>
  );
}

export function AccountSection({ user, onUpdated, onSignedOut }: { user: AccountUser; onUpdated: (u: AccountUser) => void; onSignedOut: () => void }) {
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function profile(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    setBusy(true); setError(""); setMsg("");
    try {
      onUpdated(await account.updateProfile({ display_name: String(new FormData(e.currentTarget).get("name") ?? "") }));
      setMsg("Profile saved.");
    } catch (err) { setError(errorText(err)); }
    finally { setBusy(false); }
  }
  async function password(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    const form = e.currentTarget;
    const f = new FormData(form);
    setBusy(true); setError(""); setMsg("");
    try {
      await account.changePassword(String(f.get("current")), String(f.get("next")));
      form.reset();
      setMsg("Password changed. You were signed out on your other devices.");
    } catch (err) { setError(errorText(err)); }
    finally { setBusy(false); }
  }
  async function out() {
    try { await account.logout(); } finally { onSignedOut(); }
  }

  return (
    <div className="space-y-8">
      <section aria-labelledby="profile-h">
        <h2 id="profile-h" className="font-editorial text-2xl font-semibold text-burgundy">Profile</h2>
        <p className="mt-1 text-[0.9375rem] text-ink/80">Signed in as <strong data-testid="signed-in-email">{user.email}</strong></p>
        <Surface tone="cream" radius="slab" className="mt-4 p-6">
          <form onSubmit={profile} className="space-y-4">
            <Field label="Your name">{(id) => <GbInput id={id} name="name" maxLength={60} defaultValue={user.display_name ?? ""} />}</Field>
            <GbButton type="submit" variant="secondary" disabled={busy}>Save name</GbButton>
          </form>
        </Surface>
      </section>
      <section aria-labelledby="pw-h">
        <h2 id="pw-h" className="font-editorial text-2xl font-semibold text-burgundy">Change password</h2>
        <Surface tone="cream" radius="slab" className="mt-4 p-6">
          <form onSubmit={password} className="space-y-4">
            <Field label="Current password">{(id) => <GbInput id={id} name="current" type="password" autoComplete="current-password" required maxLength={128} />}</Field>
            <Field label="New password" hint="At least 12 characters, with upper and lower case letters and a digit.">{(id, d) => <GbInput id={id} name="next" type="password" autoComplete="new-password" required maxLength={128} aria-describedby={d} />}</Field>
            <GbButton type="submit" variant="secondary" disabled={busy}>Change password</GbButton>
          </form>
        </Surface>
      </section>
      <Notice kind="ok" testId="account-ok">{msg}</Notice>
      <Notice kind="error" testId="account-error">{error}</Notice>
      <GbButton variant="primary" onClick={out} data-testid="sign-out">Sign out</GbButton>
    </div>
  );
}
