import { expect, test } from "@playwright/test";
import { cookieName, cookieOptions, cookieSecure, mint, sessionSecret, sign, trustedClientIp, ttlDays, verify } from "../lib/session";

// Pure logic (no browser): signing, cookie attributes and the trusted-proxy rule.
const SECRET = "0123456789abcdef0123456789abcdef";
// Produced by the Python side (ratelimit/identity.py) so both languages are proven to agree.
const PY_VECTOR = "AAAAAAAAAAAAAAAAAAAAAA.qINTmXDVf-vQrBTLenbfEi7qNPxIdWl1OWKgj8ZNcc0";

test.describe("session cookie logic", () => {
  test("signature matches the Python implementation", () => {
    expect(sign(SECRET, "AAAAAAAAAAAAAAAAAAAAAA")).toBe(PY_VECTOR);
    expect(verify(SECRET, PY_VECTOR)).toBe("AAAAAAAAAAAAAAAAAAAAAA");
  });

  test("minted ids are random, 22 characters, and verify", () => {
    const a = mint(SECRET);
    const b = mint(SECRET);
    expect(a.sid).toMatch(/^[A-Za-z0-9_-]{22}$/);
    expect(a.sid).not.toBe(b.sid);
    expect(verify(SECRET, a.token)).toBe(a.sid);
  });

  test("tampered, forged, malformed and wrong-secret tokens are rejected", () => {
    const { sid, token } = mint(SECRET);
    const sig = token.split(".")[1];
    for (const bad of [undefined, null, "", sid, `${sid}.`, `.${sig}`, `${sid}.${sig.slice(0, -1)}${sig.endsWith("A") ? "B" : "A"}`, `${token}x`, `${token}.y`, `short.${sig}`, "A".repeat(300)]) {
      expect(verify(SECRET, bad as string | null | undefined), String(bad)).toBeNull();
    }
    expect(verify("another-secret-another-secret-12345", token)).toBeNull();
  });

  test("cookie attributes: HttpOnly, SameSite=Lax, Path=/, 7 days, Secure in production", () => {
    const opts = cookieOptions(true, {} as NodeJS.ProcessEnv);
    expect(opts).toEqual({ httpOnly: true, secure: true, sameSite: "lax", path: "/", maxAge: 7 * 86_400 });
    expect(ttlDays({ GIFTBRO_SESSION_TTL_DAYS: "3" } as unknown as NodeJS.ProcessEnv)).toBe(3);
    expect(ttlDays({ GIFTBRO_SESSION_TTL_DAYS: "0" } as unknown as NodeJS.ProcessEnv)).toBe(7);
    expect(cookieName(true, {} as NodeJS.ProcessEnv)).toBe("__Host-gb_sid");
    expect(cookieName(false, {} as NodeJS.ProcessEnv)).toBe("gb_sid");
  });

  test("Secure is on in production except on a loopback address", () => {
    const prod = { NODE_ENV: "production" } as unknown as NodeJS.ProcessEnv;
    expect(cookieSecure("giftbro.example", prod)).toBe(true);
    expect(cookieSecure("giftbro.example:443", prod)).toBe(true);
    expect(cookieSecure("127.0.0.1:3000", prod)).toBe(false);
    expect(cookieSecure("localhost:3000", prod)).toBe(false);
    expect(cookieSecure("giftbro.example", { NODE_ENV: "development" } as unknown as NodeJS.ProcessEnv)).toBe(false);
    expect(cookieSecure("127.0.0.1", { NODE_ENV: "production", GIFTBRO_COOKIE_SECURE: "1" } as unknown as NodeJS.ProcessEnv)).toBe(true);
    expect(cookieSecure("giftbro.example", { NODE_ENV: "production", GIFTBRO_COOKIE_SECURE: "0" } as unknown as NodeJS.ProcessEnv)).toBe(false);
  });

  test("secret handling: required and strong in production, dev default only outside it", () => {
    const e = (o: Record<string, string>) => o as unknown as NodeJS.ProcessEnv;
    expect(sessionSecret(e({ GIFTBRO_ENV: "production" }))).toBeNull();
    expect(sessionSecret(e({ GIFTBRO_ENV: "production", GIFTBRO_SESSION_SECRET: "short" }))).toBeNull();
    expect(sessionSecret(e({ GIFTBRO_ENV: "production", GIFTBRO_SESSION_SECRET: SECRET }))).toBe(SECRET);
    expect(sessionSecret(e({}))).toContain("dev-only");
  });

  test("forwarded addresses are ignored unless trusted proxy hops are configured, then read from the right", () => {
    const off = {} as NodeJS.ProcessEnv;
    expect(trustedClientIp("9.9.9.9", off)).toBeNull();
    const one = { GIFTBRO_TRUSTED_PROXY_HOPS: "1" } as unknown as NodeJS.ProcessEnv;
    expect(trustedClientIp("198.51.100.7", one)).toBe("198.51.100.7");
    expect(trustedClientIp("6.6.6.6, 198.51.100.7", one)).toBe("198.51.100.7"); // a spoofed left entry is ignored
    const two = { GIFTBRO_TRUSTED_PROXY_HOPS: "2" } as unknown as NodeJS.ProcessEnv;
    expect(trustedClientIp("6.6.6.6, 198.51.100.7, 10.0.0.2", two)).toBe("198.51.100.7");
    expect(trustedClientIp("not-an-ip", one)).toBeNull();
    expect(trustedClientIp(null, one)).toBeNull();
  });
});
