import { createHmac, randomBytes, timingSafeEqual } from "node:crypto";
import { isIP } from "node:net";

/**
 * Anonymous session cookie, used ONLY as an anonymous rate-limiting identifier (never verified identity, never for
 * advertising or tracking). Value: `<random id>.<HMAC-SHA256 signature>`. The Python API verifies the same signature, so a
 * browser can neither choose nor guess a rate-limit identity. Nothing personal is stored in it.
 * Server-only (uses node:crypto); see docs/RATE_LIMITING.md.
 */

export const SESSION_HEADER = "x-giftbro-session";
export const NEW_SESSION_HEADER = "x-giftbro-new-session";
export const CLIENT_IP_HEADER = "x-giftbro-client-ip";

// Must equal DEV_SESSION_SECRET in ratelimit/config.py. Public on purpose: it is only ever accepted outside production.
const DEV_SECRET = "giftbro-dev-only-session-secret-not-for-production-use";
const SID = /^[A-Za-z0-9_-]{22,64}$/;

export function sessionSecret(env: NodeJS.ProcessEnv = process.env): string | null {
  const s = (env.GIFTBRO_SESSION_SECRET ?? "").trim();
  // Same switch as the Python API (GIFTBRO_ENV=production). `next start` alone is not "production" here, so local runs work.
  const production = (env.GIFTBRO_ENV ?? "").trim().toLowerCase() === "production";
  if (!s) return production ? null : DEV_SECRET;
  if (s.length < 32) return null;
  if (production && s === DEV_SECRET) return null;
  return s;
}

export function sign(secret: string, sid: string): string {
  return `${sid}.${createHmac("sha256", secret).update(sid).digest("base64url")}`;
}

/** The session id if `token` is well formed and correctly signed (constant-time compare), otherwise null. */
export function verify(secret: string, token: string | undefined | null): string | null {
  if (!token || token.length > 160) return null;
  const parts = token.split(".");
  if (parts.length !== 2 || !SID.test(parts[0])) return null;
  const expected = Buffer.from(sign(secret, parts[0]).split(".")[1]);
  const given = Buffer.from(parts[1]);
  return given.length === expected.length && timingSafeEqual(given, expected) ? parts[0] : null;
}

export function mint(secret: string): { sid: string; token: string } {
  const sid = randomBytes(16).toString("base64url"); // 128 bits from the OS CSPRNG, 22 characters
  return { sid, token: sign(secret, sid) };
}

export function ttlDays(env: NodeJS.ProcessEnv = process.env): number {
  const n = Number.parseInt(env.GIFTBRO_SESSION_TTL_DAYS ?? "", 10);
  return Number.isFinite(n) && n >= 1 && n <= 365 ? n : 7;
}

/** Secure in production, except on a loopback address (where http is the only option for local development). */
export function cookieSecure(host: string | null, env: NodeJS.ProcessEnv = process.env): boolean {
  const setting = (env.GIFTBRO_COOKIE_SECURE ?? "auto").trim().toLowerCase();
  if (["1", "true", "yes"].includes(setting)) return true;
  if (["0", "false", "no"].includes(setting)) return false;
  if ((env.NODE_ENV ?? "") !== "production") return false;
  const h = (host ?? "").replace(/:\d+$/, "").replace(/^\[|\]$/g, "").toLowerCase();
  return !(h === "localhost" || h === "127.0.0.1" || h === "::1");
}

export function cookieName(secure: boolean, env: NodeJS.ProcessEnv = process.env): string {
  const configured = (env.GIFTBRO_SESSION_COOKIE_NAME ?? "").trim();
  if (configured) return configured;
  return secure ? "__Host-gb_sid" : "gb_sid"; // the __Host- prefix is only valid for Secure cookies
}

export function cookieOptions(secure: boolean, env: NodeJS.ProcessEnv = process.env) {
  return { httpOnly: true, secure, sameSite: "lax" as const, path: "/", maxAge: ttlDays(env) * 86_400 };
}

/**
 * The client address to forward to the API, or null. By default (0 trusted proxy hops) NOTHING is forwarded: the
 * X-Forwarded-For header can be set by the client, and Next.js only fills it in when it is missing, so it is not
 * trustworthy unless a proxy we operate overwrites it. With N > 0 hops, the Nth entry from the RIGHT is the address our
 * outermost trusted proxy saw. No hosting-provider-specific header is read here.
 */
export function trustedClientIp(forwardedFor: string | null, env: NodeJS.ProcessEnv = process.env): string | null {
  const hops = Number.parseInt(env.GIFTBRO_TRUSTED_PROXY_HOPS ?? "0", 10);
  if (!Number.isFinite(hops) || hops < 1 || !forwardedFor) return null;
  const parts = forwardedFor.split(",").map((p) => p.trim()).filter(Boolean);
  const ip = parts[parts.length - hops];
  return ip && isIP(ip) ? ip : null;
}
