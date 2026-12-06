/** Client-side handling of the discovery API's rate-limit contract. See docs/RATE_LIMITING.md. */

export const CODE_RATE_LIMITED = "rate_limited"; // HTTP 429: this visitor is going too fast (countdown, then Retry)
export const CODE_DAILY_LIMIT = "daily_limit"; // HTTP 429: today's AI allowance for this visitor is used up
export const CODE_UNAVAILABLE = "service_unavailable"; // HTTP 503: the assistant is unavailable service-wide

/** A non-OK response from /api/discover. `retryAfter` is whole seconds (from the JSON body or the Retry-After header). */
export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public code?: string,
    public retryAfter?: number,
    public resetAt?: string,
  ) {
    super(message);
  }
}

/** Retry-After as seconds. Accepts a number or an HTTP date; bounded so a bad value can never lock the page. */
export function parseRetryAfter(value: unknown, now = Date.now()): number | undefined {
  if (value === null || value === undefined || value === "") return undefined;
  const n = typeof value === "number" ? value : Number(String(value).trim());
  let seconds: number;
  if (Number.isFinite(n)) seconds = n;
  else {
    const t = Date.parse(String(value));
    if (Number.isNaN(t)) return undefined;
    seconds = (t - now) / 1000;
  }
  return Math.min(Math.max(Math.ceil(seconds), 1), 3600);
}

/** "42 seconds", "1 second", "2 min 5 s" */
export function formatWait(seconds: number): string {
  const s = Math.max(0, Math.ceil(seconds));
  if (s < 60) return `${s} second${s === 1 ? "" : "s"}`;
  const m = Math.floor(s / 60);
  const r = s % 60;
  return r ? `${m} min ${r} s` : `${m} min`;
}

/**
 * When the daily allowance resets, in the visitor's LOCAL time zone (for example "6:30 PM GMT+5:30", with the weekday and date
 * when it is not later today). Returns null when the instant is missing, invalid, in the past or more than 48 hours away, so a
 * wrong time is never shown. `timeZone` and `locale` exist for tests; by default the browser's own are used.
 */
export function formatResetTime(iso: string | undefined | null, now: Date = new Date(), locale?: string, timeZone?: string): string | null {
  if (!iso) return null;
  const at = new Date(iso);
  const ms = at.getTime() - now.getTime();
  if (!Number.isFinite(ms) || ms <= 0 || ms > 48 * 3_600_000) return null;
  const day = (d: Date) => new Intl.DateTimeFormat("en-CA", { timeZone, year: "numeric", month: "2-digit", day: "2-digit" }).format(d);
  const sameDay = day(at) === day(now);
  return new Intl.DateTimeFormat(locale, {
    timeZone,
    hour: "numeric",
    minute: "2-digit",
    timeZoneName: "short",
    ...(sameDay ? {} : { weekday: "short", day: "numeric", month: "short" }),
  }).format(at);
}

/** Server side: the API reset instant if it is plausible (in the future, within 48 h), otherwise derived from Retry-After. ISO UTC. */
export function plausibleResetAt(value: unknown, retrySeconds: number, now: number = Date.now()): string {
  const t = typeof value === "string" ? Date.parse(value) : Number.NaN;
  const ok = Number.isFinite(t) && t > now && t <= now + 48 * 3_600_000;
  return new Date(ok ? t : now + retrySeconds * 1000).toISOString();
}
