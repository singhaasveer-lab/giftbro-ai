"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";
import { GbButton, GbContainer, GbInput, Surface } from "@/components/gb";
import { account } from "@/lib/account-client";
import { Field, Notice, errorText } from "../dashboard/ui";

type State = { phase: "loading" } | { phase: "request"; available: boolean } | { phase: "choose"; token: string } | { phase: "sent" } | { phase: "done" };

/**
 * Two steps on one page. Without a token: ask for a reset link (the answer is the same for every address). With a token (the e-mail
 * link puts it after a "#", which browsers never send to any server): choose a new password. The token is removed from the address bar
 * as soon as it has been read, so it does not stay in the browser history or get copied by mistake.
 */
export function ResetPasswordApp() {
  const [state, setState] = useState<State>({ phase: "loading" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    const TOKEN = /^#token=([A-Za-z0-9_-]{20,200})$/;
    // Reads the token (if any) from the address bar and removes it from there.
    const take = () => {
      const m = TOKEN.exec(window.location.hash);
      if (m) window.history.replaceState(null, "", window.location.pathname);
      return m ? m[1] : null;
    };
    // The e-mail link may be opened in a tab that already shows this page: then only the fragment changes and nothing reloads.
    const onHashChange = () => {
      const t = take();
      if (live && t) {
        setError("");
        setBusy(false);
        setState({ phase: "choose", token: t });
      }
    };
    window.addEventListener("hashchange", onHashChange);
    const token = take();
    if (token) {
      Promise.resolve().then(() => live && setState({ phase: "choose", token }));
    } else {
      account.resetStatus().then(
        (st) => live && setState((cur) => (cur.phase === "loading" ? { phase: "request", available: st.available } : cur)),
        () => live && setState((cur) => (cur.phase === "loading" ? { phase: "request", available: false } : cur)),
      );
    }
    return () => {
      live = false;
      window.removeEventListener("hashchange", onHashChange);
    };
  }, []);

  async function request(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await account.requestReset(String(new FormData(e.currentTarget).get("email") ?? ""));
      setState({ phase: "sent" });
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }

  async function choose(e: FormEvent<HTMLFormElement>, token: string) {
    e.preventDefault();
    if (busy) return;
    const f = new FormData(e.currentTarget);
    const pw = String(f.get("password") ?? "");
    if (pw !== String(f.get("again") ?? "")) return setError("The two passwords are not the same.");
    setBusy(true);
    setError("");
    try {
      await account.confirmReset(token, pw);
      setState({ phase: "done" });
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }

  return (
    <GbContainer className="py-10 md:py-14">
      <div className="mx-auto w-full max-w-md" data-testid="reset-panel">
        <h1 className="font-editorial text-4xl font-semibold tracking-[-0.03em] text-burgundy">Reset your password</h1>
        {state.phase === "loading" && <p role="status" className="mt-4 text-ink">Loading…</p>}

        {state.phase === "request" && !state.available && (
          <div className="mt-4 space-y-3" data-testid="reset-unavailable">
            <Notice kind="error">Password reset by e-mail is not set up on this server, so no e-mail can be sent.</Notice>
            <p className="text-ink">Ask the person who runs this GiftBro server to reset it for you, or <Link href="/dashboard" className="font-bold text-burgundy underline underline-offset-4">go back to sign in</Link>.</p>
          </div>
        )}

        {state.phase === "request" && state.available && (
          <>
            <p className="mt-3 text-[1.0625rem] leading-relaxed text-ink">Enter the e-mail address of your account. If it has an account, we will send a link that works for a short time and only once.</p>
            <Surface tone="cream" radius="slab" className="mt-6 p-6 md:p-8">
              <form onSubmit={request} className="space-y-5" noValidate>
                <Field label="Email">{(id) => <GbInput id={id} name="email" type="email" autoComplete="email" required maxLength={254} />}</Field>
                <Notice kind="error" testId="reset-error">{error}</Notice>
                <GbButton type="submit" className="w-full" disabled={busy} data-testid="reset-request-submit">{busy ? "Please wait…" : "Send reset link"}</GbButton>
              </form>
            </Surface>
          </>
        )}

        {state.phase === "sent" && (
          <div className="mt-4 space-y-3" data-testid="reset-sent">
            <Notice kind="ok">If that address belongs to an account, we have sent it a link to reset the password. It can take a few minutes to arrive.</Notice>
            <p className="text-ink"><Link href="/dashboard" className="font-bold text-burgundy underline underline-offset-4">Back to sign in</Link></p>
          </div>
        )}

        {state.phase === "choose" && (
          <>
            <p className="mt-3 text-[1.0625rem] leading-relaxed text-ink">Choose a new password. You will be signed out everywhere else.</p>
            <Surface tone="cream" radius="slab" className="mt-6 p-6 md:p-8">
              <form onSubmit={(e) => choose(e, state.token)} className="space-y-5" noValidate>
                <Field label="New password" hint="At least 12 characters, with upper and lower case letters and a digit.">
                  {(id, d) => <GbInput id={id} name="password" type="password" autoComplete="new-password" required maxLength={128} aria-describedby={d} />}
                </Field>
                <Field label="New password again">{(id) => <GbInput id={id} name="again" type="password" autoComplete="new-password" required maxLength={128} />}</Field>
                <Notice kind="error" testId="reset-error">{error}</Notice>
                <GbButton type="submit" className="w-full" disabled={busy} data-testid="reset-confirm-submit">{busy ? "Please wait…" : "Set new password"}</GbButton>
              </form>
            </Surface>
            <p className="mt-4 text-[0.9375rem] text-ink">Link expired or already used? <Link href="/reset-password" className="font-bold text-burgundy underline underline-offset-4">Ask for a new one</Link>.</p>
          </>
        )}

        {state.phase === "done" && (
          <div className="mt-4 space-y-3" data-testid="reset-done">
            <Notice kind="ok">Your password was changed. Every other device was signed out.</Notice>
            <p><Link href="/dashboard" className="font-bold text-burgundy underline underline-offset-4" data-testid="reset-signin">Sign in with your new password</Link></p>
          </div>
        )}
      </div>
    </GbContainer>
  );
}
