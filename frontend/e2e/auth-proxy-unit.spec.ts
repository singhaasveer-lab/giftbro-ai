import { expect, test } from "@playwright/test";
import { authCookieName, authCookieOptions, clearedAuthCookie, publicError, resolveTarget, sameOrigin } from "../lib/auth-proxy";

// Pure logic (no browser): the account proxy's allow-list, same-origin rule, cookie settings and error scrubbing.
const h = (o: Record<string, string>) => ({ get: (n: string) => o[n.toLowerCase()] ?? null });
const ID = "3f2b8a1c-9d4e-4f6a-8b7c-1234567890ab";

test.describe("account proxy: allow-list", () => {
  test("allowed (method, path) pairs map to the API path and are classified", () => {
    for (const [m, p, access, unsafe] of [
      ["POST", "auth/register", "public", true], ["POST", "auth/login", "public", true], ["GET", "auth/me", "auth", false],
      ["POST", "auth/password-reset/request", "public", true], ["POST", "auth/password-reset/confirm", "public", true], ["GET", "auth/password-reset/status", "public", false],
      ["POST", "auth/logout", "auth", true], ["POST", "auth/password", "auth", true], ["POST", "auth/claim-legacy", "auth", true],
      ["GET", "account/consents", "auth", false], ["PUT", "account/consents", "auth", true], ["GET", "account/export", "auth", false],
      ["DELETE", "account", "auth", true], ["GET", "dashboard", "auth", false], ["GET", "recipients", "auth", false],
      ["POST", "recipients", "auth", true], ["PATCH", `recipients/${ID}`, "auth", true], ["DELETE", `recipients/${ID}/memories`, "auth", true],
      ["POST", `recipients/${ID}/memories`, "auth", true], ["PATCH", `recipients/${ID}/memories/${ID}`, "auth", true],
    ] as const) {
      expect(resolveTarget(m, p.split("/")), `${m} ${p}`).toEqual({ path: `/${p}`, access, unsafe });
    }
  });

  test("anything else is refused: admin routes, wrong methods, extra or odd segments, traversal", () => {
    for (const [m, p] of [
      ["GET", "admin/users"], ["POST", "admin/users/x/disable"], ["GET", "auth/register"], ["DELETE", "auth/me"], ["PUT", "recipients"],
      ["GET", "recipients/a/b/c/d/e"], ["GET", ".."], ["GET", "auth/..%2Fadmin"], ["GET", "auth/me/"], ["GET", "recipients/%2e%2e"],
      ["GET", "auth/password-reset/request"], ["POST", "auth/password-reset/status"], ["POST", "auth/password-reset"], ["POST", "auth/password-reset/other"],
      ["GET", "discover/conversations"], ["POST", "health"], ["GET", "recipients/" + "x".repeat(65)], ["GET", ""],
    ] as const) {
      expect(resolveTarget(m, p ? p.split("/") : []), `${m} ${p}`).toBeNull();
    }
    expect(resolveTarget("GET", undefined)).toBeNull();
  });
});

test.describe("account proxy: same-origin rule", () => {
  test("Origin must match the Host; otherwise Sec-Fetch-Site must say same-origin", () => {
    expect(sameOrigin(h({ host: "giftbro.example", origin: "https://giftbro.example" }))).toBe(true);
    expect(sameOrigin(h({ host: "localhost:3000", origin: "http://localhost:3000" }))).toBe(true);
    expect(sameOrigin(h({ host: "giftbro.example", origin: "https://evil.example" }))).toBe(false);
    expect(sameOrigin(h({ host: "giftbro.example", origin: "https://giftbro.example.evil.example" }))).toBe(false);
    expect(sameOrigin(h({ host: "giftbro.example", origin: "null" }))).toBe(false);
    expect(sameOrigin(h({ host: "giftbro.example", origin: "not a url" }))).toBe(false);
    expect(sameOrigin(h({ host: "giftbro.example", "sec-fetch-site": "same-origin" }))).toBe(true);
    expect(sameOrigin(h({ host: "giftbro.example", "sec-fetch-site": "cross-site" }))).toBe(false);
    expect(sameOrigin(h({ host: "giftbro.example", "sec-fetch-site": "same-site" }))).toBe(false);
    expect(sameOrigin(h({ host: "giftbro.example" }))).toBe(false); // a caller that sends neither is not a browser tab of this site
    expect(sameOrigin(h({ origin: "https://giftbro.example" }))).toBe(false);
  });
});

test.describe("account proxy: cookie and error handling", () => {
  test("the login cookie is HttpOnly, SameSite=Lax, path /, __Host- prefixed when Secure, with a bounded lifetime", () => {
    const e = {} as NodeJS.ProcessEnv;
    expect(authCookieName(true, e)).toBe("__Host-gb_auth");
    expect(authCookieName(false, e)).toBe("gb_auth");
    expect(authCookieOptions(true, 2_592_000)).toEqual({ httpOnly: true, secure: true, sameSite: "lax", path: "/", maxAge: 2_592_000 });
    expect(authCookieOptions(false, 5).maxAge).toBe(60);
    expect(authCookieOptions(false, 10 ** 12).maxAge).toBe(365 * 86_400);
    expect(authCookieOptions(false, NaN).maxAge).toBe(30 * 86_400);
    expect(clearedAuthCookie(true)).toMatchObject({ httpOnly: true, secure: true, maxAge: 0, path: "/" });
  });

  test("upstream errors are scrubbed: known client errors pass a short message and code; everything else is a generic 502", () => {
    expect(publicError(401, { detail: "Please sign in to continue.", code: "unauthenticated" })).toEqual({ status: 401, json: { detail: "Please sign in to continue.", code: "unauthenticated" } });
    const lock = publicError(429, { detail: "Too many attempts.", code: "login_locked", retry_after: 400 });
    expect(lock).toMatchObject({ status: 429, retryAfter: 400, json: { code: "login_locked", retry_after: 400 } });
    expect(publicError(429, { detail: "x", code: "c", retry_after: 10 ** 9 }).retryAfter).toBe(86_400);
    for (const status of [500, 502, 503, 504, 302, 418]) {
      const e = publicError(status, { detail: "Traceback (most recent call last): secret path C:\\app\\db.py", code: "boom" });
      expect(e.status).toBe(502);
      expect(JSON.stringify(e.json)).not.toMatch(/Traceback|secret|db\.py/);
    }
    expect(publicError(422, { detail: "x".repeat(400) }).json.detail).toBe("Please check what you entered."); // over-long upstream text is not forwarded
    // 503 passes through ONLY as the honest "e-mail is not configured" statement; any other 503 stays a generic 502
    expect(publicError(503, { detail: "Password reset by e-mail is not available on this server.", code: "email_not_configured" })).toMatchObject({ status: 503, json: { code: "email_not_configured" } });
    expect(publicError(503, { detail: "x", code: "something_else" }).status).toBe(502);
    expect(publicError(404, null).json).toEqual({ detail: "Request could not be completed.", code: "error" });
  });
});
