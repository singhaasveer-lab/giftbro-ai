import { expect, request as pwRequest, test, type APIRequestContext } from "@playwright/test";
import { setCookieHeaders } from "./helpers";
import { E2E_CLOCK_TOKEN, STACKS, webUrl } from "./stacks";

const START = { op: "start" } as const;

async function visitor(stack: Parameters<typeof webUrl>[0]): Promise<APIRequestContext> {
  return pwRequest.newContext({ baseURL: webUrl(stack) }); // its own cookie jar = one anonymous visitor
}

const post = (ctx: APIRequestContext, data: object) => ctx.post("/api/discover", { data });

/** Move the session stack's TEST clock forward (the API's own port; the website does not forward this route). */
async function advanceClock(seconds: number) {
  const api = await pwRequest.newContext();
  const r = await api.post(`http://127.0.0.1:${STACKS.session.api}/__test__/clock/advance`, { data: { seconds }, headers: { "x-test-clock-token": E2E_CLOCK_TOKEN } });
  expect(r.status(), await r.text()).toBe(200);
  await api.dispose();
}

/** A refused request must stay refused until what Retry-After said, and be allowed then. */
async function expiresExactlyAsAdvertised(retry: () => ReturnType<typeof post>, wait: number) {
  await advanceClock(wait - 5);
  const early = await retry();
  expect(early.status(), "still refused five seconds early").toBe(429);
  const left = Number(early.headers()["retry-after"]);
  expect(left).toBeGreaterThanOrEqual(1);
  expect(left).toBeLessThanOrEqual(6);
  await advanceClock(left);
  expect((await retry()).status(), "allowed when Retry-After said").toBe(200);
}

test.describe("anonymous session cookie", () => {
  test("is issued with the required security attributes and no personal data", async () => {
    const ctx = await visitor("normal");
    const res = await post(ctx, START);
    expect(res.status()).toBe(200);
    const cookies = setCookieHeaders(res);
    expect(cookies).toHaveLength(1);
    const c = cookies[0];
    expect(c).toMatch(/^gb_sid=[A-Za-z0-9_-]{22}\.[A-Za-z0-9_-]{43};/); // random id + HMAC signature, nothing else
    expect(c).toMatch(/HttpOnly/i);
    expect(c).toMatch(/SameSite=Lax/i);
    expect(c).toMatch(/Path=\//i);
    expect(c).toMatch(/Max-Age=604800/); // seven days
    expect(c).not.toMatch(/Domain=/i);
    // Secure is deliberately absent here: this stack runs over plain http on a loopback address. It is asserted for
    // production hosts in session-unit.spec.ts (cookieSecure).
    expect(c).not.toMatch(/;\s*Secure/i);
    await ctx.dispose();
  });

  test("a valid cookie is reused (same id) and its expiry is refreshed", async () => {
    const ctx = await visitor("normal");
    const first = setCookieHeaders(await post(ctx, START))[0];
    const second = setCookieHeaders(await post(ctx, START))[0];
    expect(second.split(";")[0]).toBe(first.split(";")[0]);
    expect(second).toMatch(/Max-Age=604800/);
    await ctx.dispose();
  });

  test("a tampered or forged cookie is replaced by a fresh server-issued session", async () => {
    const ctx = await visitor("normal");
    const issued = setCookieHeaders(await post(ctx, START))[0].split(";")[0];
    const value = issued.split("=")[1];
    for (const forged of [`${value}x`, `${"A".repeat(22)}.${"B".repeat(43)}`, `${value.split(".")[0]}.${"A".repeat(43)}`]) {
      const attacker = await pwRequest.newContext({ baseURL: webUrl("normal"), extraHTTPHeaders: { cookie: `gb_sid=${forged}` } });
      const res = await post(attacker, START);
      expect(res.status()).toBe(200);
      const replaced = setCookieHeaders(res)[0].split(";")[0];
      expect(replaced).not.toBe(`gb_sid=${forged}`); // the browser's value was not accepted
      expect(replaced).toMatch(/^gb_sid=[A-Za-z0-9_-]{22}\.[A-Za-z0-9_-]{43}$/);
      await attacker.dispose();
    }
    await ctx.dispose();
  });

  test("identity headers sent by a browser are ignored (it cannot choose its own rate-limit identity)", async () => {
    const forged = `${"Z".repeat(22)}.${"Z".repeat(43)}`;
    const issued = new Set<string>();
    for (let i = 0; i < 3; i++) {
      const ctx = await pwRequest.newContext({
        baseURL: webUrl("normal"),
        extraHTTPHeaders: { "x-giftbro-session": forged, "x-giftbro-new-session": "1", "x-giftbro-client-ip": "9.9.9.9", "x-forwarded-for": "9.9.9.9" },
      });
      const res = await post(ctx, START);
      expect(res.status()).toBe(200);
      const c = setCookieHeaders(res)[0].split(";")[0];
      expect(c).not.toContain("ZZZZZZZZZZ"); // the browser-supplied identity was not adopted
      issued.add(c);
      await ctx.dispose();
    }
    expect(issued.size).toBe(3); // every visitor got its own server-issued session
  });
});

test.describe("per-session limit (6 a minute) and new-conversation limit (3 per 10 min) on the session stack", () => {
  test("two independent sessions: one exhausting its limit does not affect the other", async () => {
    const a = await visitor("session");
    const b = await visitor("session");
    const start = await (await post(a, START)).json();
    const cid = start.conversation_id as string;
    const msg = { op: "message", conversation_id: cid, message: "hello there friend" };
    for (let i = 0; i < 5; i++) expect((await post(a, msg)).status()).toBe(200); // 1 start + 5 = 6 used
    const refused = await post(a, msg);
    expect(refused.status()).toBe(429);
    expect(await post(b, START).then((r) => r.status())).toBe(200); // B has its own allowance
    await a.dispose();
    await b.dispose();
  });

  test("HTTP 429: JSON contract, Retry-After header, exact message, and no limit values leaked", async () => {
    const a = await visitor("session");
    const cid = (await (await post(a, START)).json()).conversation_id as string;
    const msg = { op: "message", conversation_id: cid, message: "hello there friend" };
    for (let i = 0; i < 5; i++) await post(a, msg);
    const r = await post(a, msg);
    expect(r.status()).toBe(429);
    const body = await r.json();
    expect(Object.keys(body).sort()).toEqual(["code", "detail", "retry_after"]);
    expect(body.code).toBe("rate_limited");
    expect(body.detail).toBe("You're making requests a little too quickly. Please wait before trying again.");
    expect(body.retry_after).toBeGreaterThanOrEqual(1);
    expect(body.retry_after).toBeLessThanOrEqual(61);
    expect(r.headers()["retry-after"]).toBe(String(body.retry_after));
    expect(body.detail).not.toMatch(/\d/);
    await a.dispose();
  });

  test("the per-minute session limit expires exactly when Retry-After says", async () => {
    const a = await visitor("session");
    const cid = (await (await post(a, START)).json()).conversation_id as string;
    const msg = { op: "message", conversation_id: cid, message: "hello there friend" };
    for (let i = 0; i < 5; i++) expect((await post(a, msg)).status()).toBe(200);
    const r = await post(a, msg);
    expect(r.status()).toBe(429);
    const wait = Number(r.headers()["retry-after"]);
    expect(wait).toBeGreaterThan(50);
    expect(wait).toBeLessThanOrEqual(61);
    await expiresExactlyAsAdvertised(() => post(a, msg), wait);
    await a.dispose();
  });

  test("the browser-facing site offers no way to move the clock", async () => {
    const a = await visitor("session");
    expect((await a.post("/__test__/clock/advance", { data: { seconds: 60 } })).status()).toBeGreaterThanOrEqual(404);
    expect((await post(a, { op: "clock_advance", seconds: 60 })).status()).toBe(422); // unknown operation
    const direct = await a.post(`http://127.0.0.1:${STACKS.session.api}/__test__/clock/advance`, { data: { seconds: 60 } });
    expect(direct.status()).toBe(404); // no token
    expect((await a.post(`http://127.0.0.1:${STACKS.normal.api}/__test__/clock/advance`, { data: { seconds: 60 }, headers: { "x-test-clock-token": E2E_CLOCK_TOKEN } })).status()).toBe(404); // the ordinary app has no such route
    await a.dispose();
  });

  test("new-conversation limit trips at 3 in the window, then resets after Retry-After", async () => {
    const a = await visitor("session");
    for (let i = 0; i < 3; i++) expect((await post(a, START)).status()).toBe(200);
    const r = await post(a, START);
    expect(r.status()).toBe(429);
    const wait = Number(r.headers()["retry-after"]);
    expect(wait).toBeGreaterThan(590);
    expect(wait).toBeLessThanOrEqual(601);
    await expiresExactlyAsAdvertised(() => post(a, START), wait); // the window slid: allowed again (rate-limit reset)
    await a.dispose();
  });

  test("concurrent requests from one session admit exactly the limit", async () => {
    const a = await visitor("session");
    const cid = (await (await post(a, START)).json()).conversation_id as string; // 1 of 6 used
    const msg = { op: "message", conversation_id: cid, message: "hello there friend" };
    const codes = await Promise.all(Array.from({ length: 20 }, () => post(a, msg).then((r) => r.status())));
    expect(codes.filter((c) => c === 200)).toHaveLength(5);
    expect(codes.filter((c) => c === 429)).toHaveLength(15);
    await a.dispose();
  });
});

test.describe("per-IP limit (10 a minute) even when every request is a brand-new session", () => {
  test("clearing cookies does not escape the IP-level protection", async () => {
    const codes: number[] = [];
    for (let i = 0; i < 13; i++) {
      const fresh = await visitor("ip"); // new cookie jar each time = repeated session reset
      codes.push((await post(fresh, START)).status());
      await fresh.dispose();
    }
    expect(codes.filter((c) => c === 200)).toHaveLength(10);
    expect(codes.slice(10)).toEqual([429, 429, 429]);
  });
});

test.describe("new-session creation limit (4 a minute per IP)", () => {
  test("only newly created sessions consume it; reusing a valid session never does", async () => {
    const existing = await visitor("newsession");
    expect((await post(existing, START)).status()).toBe(200); // creates session #1
    for (let i = 0; i < 12; i++) expect((await post(existing, START)).status()).toBe(200); // reuse: not counted
    const codes: number[] = [];
    const refusedCookies: string[][] = [];
    for (let i = 0; i < 5; i++) {
      const fresh = await visitor("newsession");
      const r = await post(fresh, START);
      codes.push(r.status());
      if (r.status() === 429) refusedCookies.push(setCookieHeaders(r));
      await fresh.dispose();
    }
    expect(codes).toEqual([200, 200, 200, 429, 429]); // #1 above + 3 more = 4 new sessions allowed
    for (const c of refusedCookies) expect(c).toHaveLength(0); // a refused request does not persist a session, so retrying cannot dodge the cap
    expect((await post(existing, START)).status()).toBe(200); // the existing visitor is unaffected while minting is blocked
    await existing.dispose();
  });
});
