"use client";

import { useId, type ReactNode, type SelectHTMLAttributes } from "react";
import { gbField } from "@/components/gb";
import { cn } from "@/lib/utils";
import { AccountApiError } from "@/lib/account-client";

/** A labelled form control. The label is always visible and programmatically tied to the control. */
export function Field({ label, hint, children }: { label: string; hint?: string; children: (id: string, describedBy?: string) => ReactNode }) {
  const id = useId();
  const hintId = hint ? `${id}-hint` : undefined;
  return (
    <div>
      <label htmlFor={id} className="mb-1.5 block text-sm font-bold text-ink">
        {label}
      </label>
      {children(id, hintId)}
      {hint && (
        <p id={hintId} className="mt-1.5 px-2 text-[0.8125rem] leading-snug text-ink/75">
          {hint}
        </p>
      )}
    </div>
  );
}

export function Select({ className, children, ...props }: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select className={cn(gbField, "appearance-none pr-10", className)} {...props}>
      {children}
    </select>
  );
}

/** Errors are announced (role=alert); successes are polite status messages. Never shown together with raw server text beyond `detail`. */
export function Notice({ kind, children, testId }: { kind: "error" | "ok"; children: ReactNode; testId?: string }) {
  // A success message is announced by a polite region that is ALWAYS in the page: screen readers often miss a region that appears already
  // filled. (Errors use role=alert, which is announced when inserted.)
  if (kind === "ok") {
    return (
      <div aria-live="polite" aria-atomic="true" className="empty:!m-0">
        {children ? <NoticeBody kind={kind} testId={testId}>{children}</NoticeBody> : null}
      </div>
    );
  }
  return children ? <NoticeBody kind={kind} testId={testId}>{children}</NoticeBody> : null;
}

function NoticeBody({ kind, children, testId }: { kind: "error" | "ok"; children: ReactNode; testId?: string }) {
  return kind === "error" ? (
    <p role="alert" data-testid={testId} className="rounded-plane bg-burgundy-wash px-4 py-3 text-[0.9375rem] text-ink">
      {children}
    </p>
  ) : (
    <p role="status" aria-live="off" data-testid={testId} className="rounded-plane bg-sage-wash px-4 py-3 text-[0.9375rem] text-ink">
      {children}
    </p>
  );
}

export function wait(seconds: number): string {
  if (seconds < 90) return `${seconds} second${seconds === 1 ? "" : "s"}`;
  const m = Math.ceil(seconds / 60);
  return `${m} minute${m === 1 ? "" : "s"}`;
}

/** Human text for an API error. A lockout or rate limit says how long to wait; nothing else about the failure is invented. */
export function errorText(e: unknown): string {
  if (e instanceof AccountApiError) {
    if (e.retryAfter && (e.code === "login_locked" || e.code === "rate_limited" || e.status === 429)) return `${e.message} Try again in about ${wait(e.retryAfter)}.`;
    return e.message;
  }
  return "Something went wrong. Please try again.";
}

export const labelCls = "text-sm font-bold text-ink";
