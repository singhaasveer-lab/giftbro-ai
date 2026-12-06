"use client";

import { useEffect, useState } from "react";
import { GbButton, GbContainer } from "@/components/gb";
import { AccountApiError, SIGNED_OUT_EVENT, account, type AccountUser } from "@/lib/account-client";
import { AccountDashboard } from "./AccountDashboard";
import { AuthPanel } from "./AuthPanel";
import { SavedGifts } from "./SavedGifts";

type State = { status: "loading" } | { status: "out"; ended?: boolean } | { status: "in"; user: AccountUser } | { status: "error" };

/** Checks the session once, then shows sign-in or the dashboard. Signing in is never required to use GiftBro itself. */
export function AccountApp() {
  const [s, setS] = useState<State>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let live = true;
    account.me().then(
      (o) => live && setS({ status: "in", user: o.user }),
      (e) => live && setS(e instanceof AccountApiError && e.status === 401 ? { status: "out" } : { status: "error" }),
    );
    return () => { live = false; };
  }, [attempt]);

  // The session can end while the dashboard is open: show sign-in, with the reason, instead of a dashboard that can do nothing.
  useEffect(() => {
    const ended = () => setS((cur) => (cur.status === "in" ? { status: "out", ended: true } : cur));
    window.addEventListener(SIGNED_OUT_EVENT, ended);
    return () => window.removeEventListener(SIGNED_OUT_EVENT, ended);
  }, []);

  return (
    <GbContainer className="py-10 md:py-14">
      {s.status === "loading" && <p role="status" className="text-ink" data-testid="session-loading">Checking your session…</p>}
      {s.status === "error" && (
        <div role="alert" className="rounded-plane bg-burgundy-wash p-5 text-ink">
          <p>We could not reach the account service. Gift search still works without an account.</p>
          <GbButton className="mt-3" variant="secondary" onClick={() => { setS({ status: "loading" }); setAttempt((n) => n + 1); }}>Try again</GbButton>
        </div>
      )}
      {s.status === "out" && (
        <div className="space-y-14">
          {s.ended && <p role="status" className="rounded-plane bg-powder-wash p-5 text-ink" data-testid="session-ended">Your session has ended. Please sign in again.</p>}
          <AuthPanel onSignedIn={(user) => setS({ status: "in", user })} />
          <SavedGifts />
        </div>
      )}
      {s.status === "in" && <AccountDashboard user={s.user} onUser={(user) => setS({ status: "in", user })} onSignedOut={() => setS({ status: "out" })} />}
    </GbContainer>
  );
}
