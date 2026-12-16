"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { GbButton, GbInput, Surface } from "@/components/gb";
import { account, type AccountUser } from "@/lib/account-client";
import { Field, Notice, errorText } from "./ui";

/** Sign in or create an account. Anonymous use of GiftBro stays available without either. */
export function AuthPanel({ onSignedIn }: { onSignedIn: (u: AccountUser) => void }) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return; // no double submission
    const f = new FormData(e.currentTarget);
    const email = String(f.get("email") ?? "");
    const password = String(f.get("password") ?? "");
    setBusy(true);
    setError("");
    try {
      const out = mode === "login" ? await account.login(email, password) : await account.register(email, password, String(f.get("name") ?? "").trim() || undefined);
      onSignedIn(out.user);
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto w-full max-w-md" data-testid="auth-panel">
      <h1 className="font-editorial text-4xl font-semibold tracking-[-0.03em] text-burgundy">{mode === "login" ? "Sign in" : "Create your account"}</h1>
      <p className="mt-3 text-[1.0625rem] leading-relaxed text-ink">
        An account lets you keep recipient profiles and preferences between visits. You can still{" "}
        <Link href="/discover" className="font-bold text-burgundy underline underline-offset-4">find gift ideas without one</Link>.
      </p>
      <Surface tone="cream" radius="slab" className="mt-6 p-6 md:p-8">
        <form onSubmit={submit} className="space-y-5" noValidate>
          {mode === "register" && (
            <Field label="Your name (optional)">
              {(id) => <GbInput id={id} name="name" autoComplete="name" maxLength={60} />}
            </Field>
          )}
          <Field label="Email">
            {(id) => <GbInput id={id} name="email" type="email" autoComplete="email" required maxLength={254} />}
          </Field>
          <Field label="Password" hint={mode === "register" ? "At least 12 characters, with upper and lower case letters and a digit." : undefined}>
            {(id, d) => <GbInput id={id} name="password" type="password" autoComplete={mode === "login" ? "current-password" : "new-password"} required maxLength={128} aria-describedby={d} />}
          </Field>
          {mode === "login" && (
            <p className="px-2 text-[0.9375rem]">
              <Link href="/reset-password" className="font-bold text-burgundy underline underline-offset-4" data-testid="forgot-password">Forgot your password?</Link>
            </p>
          )}
          <Notice kind="error" testId="auth-error">{error}</Notice>
          {mode === "register" && (
            <p className="px-2 text-[0.8125rem] leading-snug text-ink/75">
              By creating an account you agree to the{" "}
              <Link href="/terms" target="_blank" rel="noopener" className="font-bold text-burgundy underline underline-offset-4">Terms</Link>{" "}
              and have read the{" "}
              <Link href="/privacy" target="_blank" rel="noopener" className="font-bold text-burgundy underline underline-offset-4">Privacy notice</Link>{" "}
              (both open in a new tab).
            </p>
          )}
          <GbButton type="submit" variant="primary" size="md" className="w-full" disabled={busy} data-testid="auth-submit">
            {busy ? "Please wait…" : mode === "login" ? "Sign in" : "Create account"}
          </GbButton>
        </form>
      </Surface>
      <p className="mt-5 text-center text-[0.9375rem] text-ink">
        {mode === "login" ? "New to GiftBro?" : "Already have an account?"}{" "}
        <button type="button" className="inline-flex min-h-8 items-center font-bold text-burgundy underline underline-offset-4" onClick={() => { setMode(mode === "login" ? "register" : "login"); setError(""); }} data-testid="auth-switch">
          {mode === "login" ? "Create an account" : "Sign in"}
        </button>
      </p>
    </div>
  );
}
