import { expect, request as pwRequest, test, type APIRequestContext, type Page } from "@playwright/test";
import { setCookieHeaders } from "./helpers";
import { webUrl } from "./stacks";

// Accounts end to end, against the "accounts" stack: a production build of Next.js, the real Python API and a throw-away accounts
// database. No AI, no retailers, no real credentials.
const BASE = webUrl("accounts");
const PW = "Correct-Horse-9x";
const uniq = () => `u${Date.now()}${Math.floor(Math.random() * 1e6)}@example.com`;

/** A visitor with their own cookie jar that behaves like a browser tab of THIS site (it sends the Origin header). */
const visitor = () => pwRequest.newContext({ baseURL: BASE, extraHTTPHeaders: { origin: BASE } });
const post = (c: APIRequestContext, path: string, data?: object, csrf?: string) =>
  c.post(`/api/account/${path}`, { data, headers: csrf ? { "x-csrf-token": csrf } : {} });

async function signup(c: APIRequestContext, email = uniq()) {
  const res = await post(c, "auth/register", { email, password: PW });
  expect(res.status(), await res.text()).toBe(201);
  return { email, csrf: (await res.json()).csrf_token as string, res };
}

test.describe("account proxy: session cookie and CSRF", () => {
  test("registration sets an HttpOnly, SameSite=Lax login cookie and never puts the session token in the response body", async () => {
    const c = await visitor();
    const { res, csrf } = await signup(c);
    const body = await res.json();
    expect(Object.keys(body).sort()).toEqual(["csrf_token", "user"]);
    expect(JSON.stringify(body)).not.toMatch(/session_token|password|argon2/i);
    const cookie = setCookieHeaders(res).find((x) => x.startsWith("gb_auth="))!;
    expect(cookie).toMatch(/^gb_auth=[A-Za-z0-9_-]{40,}/);
    expect(cookie).toMatch(/HttpOnly/i);
    expect(cookie).toMatch(/SameSite=lax/i);
    expect(cookie).toMatch(/Path=\//i);
    expect(cookie).toMatch(/Max-Age=2592000/); // 30 days absolute
    expect(cookie).not.toMatch(/Domain=/i);
    expect(cookie).not.toMatch(/;\s*Secure/i); // plain http on loopback in this stack; Secure is asserted in the unit spec and the HTTPS check
    const sessionToken = cookie.split("=")[1].split(";")[0];
    expect(await (await c.get("/api/account/auth/me")).text()).not.toContain(sessionToken);
    expect(csrf).toMatch(/^[0-9a-f]{64}$/);
    await c.dispose();
  });

  test("a state-changing call from another site, or from a caller that sends no Origin, is refused before it reaches the API", async () => {
    const c = await visitor();
    const { csrf } = await signup(c);
    const evil = await c.post("/api/account/recipients", { data: { name: "x" }, headers: { origin: "https://evil.example", "x-csrf-token": csrf } });
    expect([evil.status(), (await evil.json()).code]).toEqual([403, "csrf_failed"]);
    const bare = await pwRequest.newContext({ baseURL: BASE }); // no Origin, no Sec-Fetch-Site
    const res = await bare.post("/api/account/auth/login", { data: { email: "a@example.com", password: PW } });
    expect([res.status(), (await res.json()).code]).toEqual([403, "csrf_failed"]);
    await bare.dispose();
    await c.dispose();
  });

  test("same-origin calls still need the per-session CSRF token (the API verifies it too)", async () => {
    const c = await visitor();
    const { csrf } = await signup(c);
    const none = await post(c, "recipients", { name: "x" });
    expect([none.status(), (await none.json()).code]).toEqual([403, "csrf_failed"]);
    const wrong = await post(c, "recipients", { name: "x" }, "0".repeat(64));
    expect(wrong.status()).toBe(403);
    const ok = await post(c, "recipients", { name: "x" }, csrf);
    expect(ok.status()).toBe(201);
    expect((await c.get("/api/account/recipients")).status()).toBe(200); // reads need no CSRF token
    await c.dispose();
  });

  test("signed out: 401 and a clear message; logout clears the cookie and ends the session", async () => {
    const c = await visitor();
    expect((await c.get("/api/account/auth/me")).status()).toBe(401);
    expect((await c.get("/api/account/dashboard")).status()).toBe(401);
    const { csrf } = await signup(c);
    expect((await c.get("/api/account/auth/me")).status()).toBe(200);
    const out = await post(c, "auth/logout", undefined, csrf);
    expect(out.status()).toBe(204);
    expect(setCookieHeaders(out).find((x) => x.startsWith("gb_auth="))).toMatch(/Max-Age=0/);
    expect((await c.get("/api/account/auth/me")).status()).toBe(401);
    await c.dispose();
  });

  test("only allow-listed paths are reachable: the admin API, wrong methods and path tricks are 404", async () => {
    const c = await visitor();
    await signup(c);
    for (const path of ["admin/users", "discover/conversations", "auth/..%2Fadmin%2Fusers", "recipients/%2e%2e", "nope"]) {
      expect((await c.get(`/api/account/${path}`)).status(), path).toBe(404);
    }
    expect((await c.get("/api/account/auth/register")).status()).toBe(404);
    expect((await c.post("/api/account/admin/users/x/disable", { data: {} })).status()).toBe(404);
    await c.dispose();
  });

  test("sign-in failures are generic, and repeated failures lock out with a Retry-After", async () => {
    const c = await visitor();
    const { email } = await signup(c);
    const other = await visitor();
    const codes: number[] = [];
    let last = await post(other, "auth/login", { email, password: "Wrong-Password-1" });
    codes.push(last.status());
    const known = (await last.json()).detail;
    const unknown = await post(other, "auth/login", { email: "nobody-here@example.com", password: "Wrong-Password-1" });
    expect((await unknown.json()).detail).toBe(known); // an unknown account looks exactly like a wrong password
    for (let i = 0; i < 4; i++) codes.push((last = await post(other, "auth/login", { email, password: "Wrong-Password-1" })).status());
    codes.push((last = await post(other, "auth/login", { email, password: PW })).status()); // the RIGHT password is refused while locked
    expect(codes).toEqual([401, 401, 401, 401, 401, 429]);
    expect(Number(last.headers()["retry-after"])).toBeGreaterThan(0);
    expect((await last.json()).code).toBe("login_locked");
    await c.dispose();
    await other.dispose();
  });

  test("a failed sign-in attempt does NOT sign out someone who is already signed in (regression found in the Phase 5 review)", async () => {
    const c = await visitor();
    const { email } = await signup(c);
    const bad = await post(c, "auth/login", { email, password: "Wrong-Password-1" });
    expect([bad.status(), (await bad.json()).code]).toEqual([401, "invalid_credentials"]);
    expect(setCookieHeaders(bad).find((x) => x.startsWith("gb_auth="))).toBeUndefined(); // the login cookie is left alone
    expect((await c.get("/api/account/auth/me")).status()).toBe(200); // still signed in
    // ...whereas a session the API no longer recognises IS forgotten
    const ghost = await pwRequest.newContext({ baseURL: BASE, extraHTTPHeaders: { origin: BASE, cookie: "gb_auth=not-a-real-session-token-0123456789abcdef0123456789" } });
    const gone = await ghost.get("/api/account/auth/me");
    expect(gone.status()).toBe(401);
    expect(setCookieHeaders(gone).find((x) => x.startsWith("gb_auth="))).toMatch(/Max-Age=0/);
    await ghost.dispose();
    await c.dispose();
  });

  test("other users' objects are 404 through the proxy, and unchanged", async () => {
    const a = await visitor(), b = await visitor();
    const ua = await signup(a), ub = await signup(b);
    const rec = await (await post(a, "recipients", { name: "Private" }, ua.csrf)).json();
    const probes: [string, string, object | undefined][] = [["GET", `recipients/${rec.id}`, undefined], ["PATCH", `recipients/${rec.id}`, { name: "x" }], ["DELETE", `recipients/${rec.id}`, undefined], ["GET", `recipients/${rec.id}/memories`, undefined]];
    for (const [m, p, d] of probes) {
      const r = await b.fetch(`/api/account/${p}`, { method: m, data: d, headers: { "x-csrf-token": ub.csrf } });
      expect([r.status(), (await r.json()).code], `${m} ${p}`).toEqual([404, "not_found"]);
    }
    expect((await (await a.get(`/api/account/recipients/${rec.id}`)).json()).name).toBe("Private");
    await a.dispose();
    await b.dispose();
  });

  test("validation and size limits give short, safe errors", async () => {
    const c = await visitor();
    const { csrf } = await signup(c);
    const bad = await post(c, "recipients", { name: "" }, csrf);
    expect(bad.status()).toBe(422);
    expect(JSON.stringify(await bad.json())).not.toMatch(/Traceback|pydantic|File "/);
    const junk = await c.post("/api/account/recipients", { data: Buffer.from("{not json"), headers: { "content-type": "application/json", "x-csrf-token": csrf } });
    expect(junk.status()).toBe(400);
    const big = await c.post("/api/account/recipients", { data: Buffer.from(JSON.stringify({ name: "x".repeat(30_000) })), headers: { "content-type": "application/json", "x-csrf-token": csrf } });
    expect(big.status()).toBe(413);
    await c.dispose();
  });
});

// ------------------------------------------------------------------------------------------------------------------ UI
async function registerInUi(page: Page, email = uniq(), name = "Tester") {
  await page.goto(`${BASE}/dashboard`);
  await expect(page.getByTestId("auth-panel")).toBeVisible();
  await page.getByTestId("auth-switch").click();
  await page.getByLabel("Your name (optional)").fill(name);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PW);
  await page.getByTestId("auth-submit").click();
  await expect(page.getByTestId("account-dashboard")).toBeVisible();
  return email;
}

test.describe("account pages", () => {
  test("register, add a recipient, turn on memory, remember a detail, export, sign out and sign back in", async ({ page }) => {
    const email = await registerInUi(page);
    await expect(page.getByRole("heading", { name: "Hello, Tester" })).toBeVisible();
    expect(await page.evaluate(() => document.cookie)).not.toContain("gb_auth"); // the login session is invisible to page scripts

    await page.getByTestId("tab-recipients").click();
    await expect(page.getByTestId("no-recipients")).toBeVisible();
    await page.getByTestId("add-recipient").click();
    await page.getByLabel("Name", { exact: true }).fill("Mum");
    await page.getByLabel("Relationship (optional)").fill("Parent");
    await page.getByLabel("Creative").selectOption("0.8");
    await expect(page.getByLabel(/Remember details about this person/)).toBeDisabled(); // memory is off until it is switched on under Privacy
    await page.getByTestId("recipient-save").click();
    await expect(page.getByTestId("recipient-list")).toContainText("Mum");

    await page.getByTestId("tab-privacy").click();
    const memory = page.getByTestId("consent-memory");
    await expect(memory).not.toBeChecked(); // off by default
    await memory.check();
    await expect(page.getByTestId("privacy-ok")).toContainText("on");

    await page.getByTestId("tab-recipients").click();
    await page.getByRole("button", { name: "Edit Mum" }).click();
    const rem = page.getByLabel(/Remember details about this person/);
    await expect(rem).toBeEnabled();
    await rem.check();
    await page.getByTestId("recipient-save").click();
    await page.getByRole("button", { name: "Edit Mum" }).click();
    await page.getByLabel("Detail to remember").fill("loves green tea");
    await page.getByRole("button", { name: "Remember", exact: true }).click();
    await expect(page.getByTestId("memories")).toContainText("loves green tea");

    await page.getByRole("button", { name: "Cancel" }).click();
    await page.getByTestId("tab-privacy").click();
    const [download] = await Promise.all([page.waitForEvent("download"), page.getByTestId("export").click()]);
    const exported = JSON.parse(await (await import("node:fs/promises")).readFile((await download.path())!, "utf8"));
    expect(exported.user.email).toBe(email);
    expect(exported.recipients[0].name).toBe("Mum");
    expect(exported.recipients[0].memories[0].text).toBe("loves green tea");
    expect(JSON.stringify(exported)).not.toMatch(/password|argon2|token/i);

    await page.getByTestId("tab-account").click();
    await expect(page.getByTestId("signed-in-email")).toHaveText(email);
    await page.getByTestId("sign-out").click();
    await expect(page.getByTestId("auth-panel")).toBeVisible();
    await page.reload();
    await expect(page.getByTestId("auth-panel")).toBeVisible(); // still signed out after a reload: the cookie really is gone

    await page.getByLabel("Email").fill(email);
    await page.getByLabel("Password").fill(PW);
    await page.getByTestId("auth-submit").click();
    await expect(page.getByTestId("account-dashboard")).toBeVisible();
    await expect(page.getByTestId("count-recipients")).toHaveText("1");
  });

  test("a signed-in session survives a reload; wrong passwords show one generic, announced message; lockout says how long to wait", async ({ page }) => {
    const email = await registerInUi(page);
    await page.reload();
    await expect(page.getByTestId("account-dashboard")).toBeVisible();
    await page.getByTestId("tab-account").click();
    await page.getByTestId("sign-out").click();
    for (let i = 0; i < 5; i++) {
      await page.getByLabel("Email").fill(email);
      await page.getByLabel("Password").fill("Wrong-Password-1");
      await page.getByTestId("auth-submit").click();
      await expect(page.getByTestId("auth-error")).toHaveText("Incorrect email or password.");
      await expect(page.getByTestId("auth-error")).toHaveAttribute("role", "alert");
    }
    await page.getByLabel("Password").fill(PW);
    await page.getByTestId("auth-submit").click();
    await expect(page.getByTestId("auth-error")).toContainText(/Too many attempts.*Try again in about \d+ (minute|second)/);
    await expect(page.getByTestId("account-dashboard")).toHaveCount(0);
  });

  test("deleting the account asks for the password, then removes everything and signs out", async ({ page }) => {
    const email = await registerInUi(page);
    await page.getByTestId("tab-privacy").click();
    await page.getByTestId("delete-toggle").click();
    await page.getByTestId("delete-form").getByLabel("Enter your password to confirm").fill("Wrong-Password-1");
    await page.getByTestId("delete-confirm").click();
    await expect(page.getByTestId("privacy-error")).toContainText("not correct");
    await expect(page.getByTestId("account-dashboard")).toBeVisible(); // nothing was deleted
    await page.getByTestId("delete-form").getByLabel("Enter your password to confirm").fill(PW);
    await page.getByTestId("delete-confirm").click();
    await expect(page.getByTestId("auth-panel")).toBeVisible();
    await page.getByLabel("Email").fill(email);
    await page.getByLabel("Password").fill(PW);
    await page.getByTestId("auth-submit").click();
    await expect(page.getByTestId("auth-error")).toHaveText("Incorrect email or password."); // the account no longer exists
  });

  test("form fields have accessible names, the register form explains the password rule, and weak passwords are refused with a clear message", async ({ page }) => {
    await page.goto(`${BASE}/dashboard`);
    await page.getByTestId("auth-switch").click();
    await expect(page.getByRole("textbox", { name: "Email" })).toBeVisible();
    await expect(page.getByLabel("Password")).toHaveAccessibleDescription(/12 characters/);
    await page.getByLabel("Email").fill(uniq());
    await page.getByLabel("Password").fill("short");
    await page.getByTestId("auth-submit").click();
    await expect(page.getByTestId("auth-error")).toContainText("at least 12 characters");
  });

  test("form fields are visually distinguishable from the card behind them (an invisible-field defect found in the Phase 5 review)", async ({ page }) => {
    await page.goto(`${BASE}/dashboard`);
    await page.getByTestId("auth-switch").click();
    // For every text field, its background must differ from the first opaque background behind it, otherwise it has no visible edge.
    const result = await page.evaluate(() => {
      const opaque = (c: string) => !/^rgba?\(.*,\s*0\)$/.test(c) && c !== "transparent";
      return [...document.querySelectorAll<HTMLInputElement>("[data-testid=auth-panel] input")].map((el) => {
        let p: HTMLElement | null = el.parentElement;
        while (p && !opaque(getComputedStyle(p).backgroundColor)) p = p.parentElement;
        return { name: el.name, field: getComputedStyle(el).backgroundColor, behind: p ? getComputedStyle(p).backgroundColor : "none" };
      });
    });
    expect(result.length).toBeGreaterThanOrEqual(3);
    for (const r of result) expect(r.field, `${r.name}: field vs card`).not.toBe(r.behind);
  });

  test("anonymous use is unchanged: no account is needed to chat, and saved gifts stay visible when signed out", async ({ page }) => {
    await page.goto(`${BASE}/dashboard`);
    await expect(page.getByTestId("saved-gifts")).toBeVisible();
    await page.goto(`${BASE}/discover`);
    await expect(page.getByText("Who is the gift for?")).toBeVisible();
    const res = await page.request.post(`${BASE}/api/discover`, { data: { op: "start" }, headers: { origin: BASE } });
    expect(res.status()).toBe(200);
  });
});

// ------------------------------------------------------------------------------------------------------------------ default (shared loopback address)
// Local development: every visitor reaches the API from the same loopback address. Per-address limits are DEFERRED there (project decision),
// so one visitor's failed attempts must not lock other people out. Per-account protection still applies.
test.describe("shared loopback address (default settings)", () => {
  const SHARED = webUrl("shared");
  const vis = () => pwRequest.newContext({ baseURL: SHARED, extraHTTPHeaders: { origin: SHARED } });
  const send = (c: APIRequestContext, path: string, data: object) => c.post(`/api/account/${path}`, { data });

  test("many failed sign-ins by one visitor do not lock a different user out; each account keeps its own lockout", async () => {
    const victim = await vis();
    const email = uniq();
    expect((await send(victim, "auth/register", { email, password: PW })).status()).toBe(201);
    const noisy = await vis();
    const codes: number[] = [];
    for (let i = 0; i < 45; i++) codes.push((await send(noisy, "auth/login", { email: `nobody${i}-${Date.now()}@example.com`, password: "Wrong-Pass-123" })).status());
    expect(new Set(codes)).toEqual(new Set([401])); // forty-five failures across accounts: no address-wide lock
    const other = await vis();
    expect((await send(other, "auth/login", { email, password: PW })).status()).toBe(200); // the legitimate user still signs in
    // the per-account lockout is unaffected (15 failures against ONE account)
    const target = uniq();
    await send(await vis(), "auth/register", { email: target, password: PW });
    const guesser = await vis();
    let last = 0;
    for (let i = 0; i < 16; i++) last = (await send(guesser, "auth/login", { email: target, password: "Wrong-Pass-123" })).status();
    expect(last).toBe(429);
    await Promise.all([victim, noisy, other, guesser].map((c) => c.dispose()));
  });

  test("sign-ups are not capped per shared address", async () => {
    const codes: number[] = [];
    for (let i = 0; i < 14; i++) codes.push((await send(await vis(), "auth/register", { email: uniq(), password: PW })).status());
    expect(new Set(codes)).toEqual(new Set([201])); // the default would otherwise refuse the 11th within an hour
  });
});
