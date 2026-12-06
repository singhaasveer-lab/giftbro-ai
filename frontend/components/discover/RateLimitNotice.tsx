"use client";

import { useEffect, useRef } from "react";
import { RotateCcw } from "lucide-react";
import { GbButton } from "@/components/gb";
import { formatResetTime, formatWait } from "@/lib/rate-limit";
import { useCountdown } from "@/lib/useCountdown";

export const RATE_LIMIT_MESSAGE = "You're making requests a little too quickly. Please wait before trying again.";

/**
 * Shown after an HTTP 429. Live countdown from Retry-After, then a Retry button that sends the stored request exactly once.
 * It never retries by itself. Screen readers hear the message once, then a polite update every 10 seconds and when the wait
 * is over (not every second).
 */
export function RateLimitNotice({ until, message = RATE_LIMIT_MESSAGE, onRetry }: { until: number; message?: string; onRetry: () => void }) {
  const remaining = useCountdown(until);
  // Announced politely: once when the notice appears, then only when the rounded value changes (every 10 seconds, then at
  // 10 and 5 seconds left), then when the wait is over. Never every second. The wording says "about", and rounds down.
  const spoken = remaining > 10 ? Math.floor(remaining / 10) * 10 : remaining > 5 ? 10 : remaining > 0 ? 5 : 0;
  const announcement = remaining === 0 ? "You can try again now." : `Please wait about ${formatWait(spoken)} before trying again.`;
  const retryRef = useRef<HTMLButtonElement>(null);

  // Keyboard users were typing in a control that is disabled during the wait; bring them to the button when it appears.
  useEffect(() => {
    if (remaining !== 0) return;
    const a = document.activeElement;
    if (!a || a === document.body || (a instanceof HTMLElement && a.hasAttribute("disabled"))) retryRef.current?.focus({ preventScroll: true });
  }, [remaining]);

  return (
    <div className="rounded-plane bg-burgundy-wash px-4 py-3 text-[0.9375rem] text-ink" data-testid="rate-limit-notice" data-remaining={remaining}>
      <p role="alert">{message}</p>
      {remaining > 0 ? (
        <p className="mt-1" aria-hidden="true" data-testid="rate-limit-countdown">
          You can try again in {formatWait(remaining)}.
        </p>
      ) : (
        <GbButton ref={retryRef} variant="ai" size="sm" className="mt-3" onClick={onRetry} data-testid="rate-limit-retry">
          <RotateCcw size={14} aria-hidden /> Try again
        </GbButton>
      )}
      <p role="status" aria-live="polite" className="sr-only" data-testid="rate-limit-live">
        {announcement}
      </p>
    </div>
  );
}

export const DAILY_LIMIT_MESSAGE = "You've reached your daily GiftBro AI limit. Your allowance will reset at the displayed time.";
const DAILY_LIMIT_NO_TIME = "You've reached your daily GiftBro AI limit. Please try again later.";

/** Shown after the individual daily AI allowance is used up. The reset time is shown in the visitor's own time zone; if it cannot be
 * shown correctly, the message says so honestly instead of promising a time. The conversation and brief are untouched. */
export function DailyLimitNotice({ resetAt }: { resetAt?: string }) {
  const time = formatResetTime(resetAt);
  return (
    <div className="rounded-plane bg-burgundy-wash px-4 py-3 text-[0.9375rem] text-ink" data-testid="daily-limit-notice">
      <p role="alert">{time ? DAILY_LIMIT_MESSAGE : DAILY_LIMIT_NO_TIME}</p>
      {time && (
        <p className="mt-1 font-semibold" data-testid="daily-limit-reset">
          Resets at {time}
        </p>
      )}
    </div>
  );
}
