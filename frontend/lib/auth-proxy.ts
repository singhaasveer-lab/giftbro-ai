/**
 * Pure helpers for the account proxy (app/api/account/[...path]/route.ts). No I/O here, so they are unit-tested directly.
 *
 * The browser never talks to the Python API. It calls /api/account/<path> on the Next.js server, which:
 *   1. only forwards an explicit ALLOW-LIST of paths (the admin API is deliberately not reachable from a browser),
 *   2. refuses state-changing calls that are not same-origin (CSRF layer 1; the API verifies the CSRF token itself, layer 2),
 *   3. keeps the login session in an HttpOnly cookie the page's JavaScript can never read.
 */

export const AUTH_HEADER = "x-giftbro-auth";
export const CSRF_HEADER = "x-csrf-token";
export const UNSAFE = new Set(["POST", "PUT", "PATCH", "DELETE"]);

const ID = "[A-Za-z0-9_-]{1,64}";
export type Access = "public" | "auth";
type Rule = { methods: string[]; re: RegExp; access: Access };

const RULES: Rule[] = [
  { methods: ["POST"], re: /^auth\/(register|login)$/, access: "public" },
  { methods: ["POST"], re: /^auth\/password-reset\/(request|confirm)$/, access: "public" },
  { methods: ["GET"], re: /^auth\/password-reset\/status$/, access: "public" },
  { methods: ["POST"], re: /^auth\/(logout|password|claim-legacy)$/, access: "auth" },
  { methods: ["GET"], re: /^auth\/me$/, access: "auth" },
  { methods: ["PATCH"], re: /^account\/profile$/, access: "auth" },
  { methods: ["GET", "PUT"], re: /^account\/(consents|preferences)$/, access: "auth" },
  { methods: ["GET"], re: /^account\/export$/, access: "auth" },
  { methods: ["DELETE"], re: /^account$/, access: "auth" },
  { methods: ["GET"], re: /^dashboard$/, access: "auth" },
  { methods: ["GET", "POST"], re: /^recipients$/, access: "auth" },
  { methods: ["GET", "PATCH", "DELETE"], re: new RegExp(`^recipients/${ID}$`), access: "auth" },
  { methods: ["GET", "POST", "DELETE"], re: new RegExp(`^recipients/${ID}/memories$`), access: "auth" },
  { methods: ["PATCH", "DELETE"], re: new RegExp(`^recipients/${ID}/memories/${ID}$`), access: "auth" },
  { methods: ["GET", "POST"], re: /^(gifts|wishlist|bundles)$/, access: "auth" },
  { methods: ["GET", "PATCH", "DELETE"], re: new RegExp(`^(gifts|wishlist|bundles)/${ID}$`), access: "auth" },
  { methods: ["POST"], re: new RegExp(`^wishlist/${ID}/to-history$`), access: "auth" },
  { methods: ["POST"], re: new RegExp(`^bundles/${ID}/duplicate$`), access: "auth" },
  { methods: ["GET"], re: new RegExp(`^recipients/${ID}/deletion-preview$`), access: "auth" },
  { methods: ["GET"], re: /^account\/data-retention$/, access: "auth" },
  { methods: ["GET", "POST"], re: /^occasions$/, access: "auth" },
  { methods: ["GET", "PATCH", "DELETE"], re: new RegExp(`^occasions/${ID}$`), access: "auth" },
  { methods: ["POST"], re: new RegExp(`^occasions/${ID}/reminder$`), access: "auth" },
  { methods: ["GET"], re: /^reminders$/, access: "auth" },
];

const SEGMENT = /^[A-Za-z0-9_-]{1,64}$/;

/** The upstream path and access class for an allowed (method, segments) pair, or null (route answers 404 / 405). */
export function resolveTarget(method: string, segments: string[] | undefined): { path: string; access: Access; unsafe: boolean } | null {
  if (!segments || segments.length === 0 || segments.length > 4 || !segments.every((s) => SEGMENT.test(s))) return null;
  const joined = segments.join("/");
  const rule = RULES.find((r) => r.re.test(joined) && r.methods.includes(method.toUpperCase()));
  return rule ? { path: `/${joined}`, access: rule.access, unsafe: UNSAFE.has(method.toUpperCase()) } : null;
}

type H = { get(name: string): string | null };

/**
 * True when a state-changing request really came from this site. Uses the Origin header (compared with the Host the browser
 * addressed). If a browser omits Origin, Sec-Fetch-Site must say "same-origin". Anything else, including non-browser callers that
 * send neither, is refused.
 */
export function sameOrigin(headers: H): boolean {
  const host = headers.get("host");
  const origin = headers.get("origin");
  if (origin) {
    try {
      return !!host && new URL(origin).host.toLowerCase() === host.toLowerCase();
    } catch {
      return false;
    }
  }
  return (headers.get("sec-fetch-site") ?? "").toLowerCase() === "same-origin";
}

export const authCookieName = (secure: boolean, env: NodeJS.ProcessEnv = process.env) =>
  (env.GIFTBRO_AUTH_COOKIE_NAME ?? "").trim() || (secure ? "__Host-gb_auth" : "gb_auth");

export function authCookieOptions(secure: boolean, maxAge: number) {
  const age = Number.isFinite(maxAge) ? Math.min(Math.max(Math.round(maxAge), 60), 365 * 86_400) : 30 * 86_400;
  return { httpOnly: true, secure, sameSite: "lax" as const, path: "/", maxAge: age };
}

export const clearedAuthCookie = (secure: boolean) => ({ httpOnly: true, secure, sameSite: "lax" as const, path: "/", maxAge: 0 });

/** Only these fields ever go back to the browser from an error: never a stack trace, never an upstream internal message. */
export function publicError(status: number, body: unknown): { status: number; json: Record<string, unknown>; retryAfter?: number } {
  const b = (typeof body === "object" && body ? body : {}) as { detail?: unknown; code?: unknown; retry_after?: unknown };
  // 503 is passed through only for the one case that is a statement about this server's configuration, not about an upstream failure
  const known = [400, 401, 403, 404, 409, 413, 422, 429].includes(status) || (status === 503 && b.code === "email_not_configured");
  if (!known) return { status: 502, json: { detail: "The service is unavailable. Please try again later.", code: "upstream_unavailable" } };
  const detail = typeof b.detail === "string" && b.detail.length <= 300 ? b.detail : status === 422 ? "Please check what you entered." : "Request could not be completed.";
  const out: Record<string, unknown> = { detail, code: typeof b.code === "string" ? b.code.slice(0, 40) : "error" };
  let retryAfter: number | undefined;
  if (typeof b.retry_after === "number" && Number.isFinite(b.retry_after)) {
    retryAfter = Math.min(Math.max(Math.round(b.retry_after), 1), 86_400);
    out.retry_after = retryAfter;
  }
  return { status, json: out, retryAfter };
}
