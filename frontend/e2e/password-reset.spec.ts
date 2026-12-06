import { expect, request as pwRequest, test, type APIRequestContext } from "@playwright/test";
import { startSmtpSink, decodeBody, type Captured } from "./smtp-sink";
import { SMTP_SINK_PORT, webUrl } from "./stacks";

// Password reset end to end: a real browser, the real Python API and a real SMTP conversation captured by a local sink.
// The "accounts" stack is configured for it; the "normal" stack has no e-mail settings and must say so.
const ACCOUNTS = webUrl("accounts");
const NORMAL = webUrl("normal");
const PW = "Zebra-Quartz-Lemon-9";
const NEW = "Falcon-Maple-River-7";
const uniq = () => `reset${Date.now()}${Math.floor(Math.random() * 1e6)}@example.com`;

let sink: { messages: Captured[]; close: () => Promise<void> };
test.beforeAll(async () => { sink = await startSmtpSink(SMTP_SINK_PORT); });
test.afterAll(async () => { await sink.close(); });

const visitor = (base: string) => pwRequest.newContext({ baseURL: base, extraHTTPHeaders: { origin: base } });
async function signup(c: APIRequestContext, email: string) {
  const r = await c.post("/api/account/auth/register", { data: { email, password: PW } });
  expect(r.status()).toBe(201);
}
async function waitForMessageTo(email: string, afterCount = 0): Promise<Captured> {
  await expect.poll(() => sink.messages.filter((m) => m.to.includes(email)).length, { timeout: 15_000 }).toBeGreaterThan(afterCount);
  return sink.messages.filter((m) => m.to.includes(email))[afterCount];
}
const linkOf = (m: Captured) => /(https?:\/\/[^\s]+\/reset-password#token=[A-Za-z0-9_-]+)/.exec(decodeBody(m.data))![1];

test.describe("password reset by e-mail", () => {
  test("the whole flow in a browser: request, receive the e-mail, choose a password, old password and sessions die, the link works once", async ({ page, browser }) => {
    const email = uniq();
    const c = await visitor(ACCOUNTS);
    await signup(c, email);
    // a second device is signed in
    const other = await browser.newContext();
    const otherPage = await other.newPage();
    await otherPage.goto(`${ACCOUNTS}/dashboard`);
    await otherPage.getByLabel("Email").fill(email);
    await otherPage.getByLabel("Password").fill(PW);
    await otherPage.getByTestId("auth-submit").click();
    await expect(otherPage.getByTestId("account-dashboard")).toBeVisible();

    // ask for the link from the sign-in page
    await page.goto(`${ACCOUNTS}/dashboard`);
    await page.getByTestId("forgot-password").click();
    await expect(page).toHaveURL(/\/reset-password$/);
    await page.getByLabel("Email").fill(email);
    await page.getByTestId("reset-request-submit").click();
    await expect(page.getByTestId("reset-sent")).toContainText("If that address belongs to an account");
    const mail = await waitForMessageTo(email);
    const raw = mail.data;
    expect(raw).toMatch(/Subject: Reset your GiftBro password/i);
    const link = linkOf(mail);
    expect(link).toContain("#token="); // a fragment, never a query string
    expect(link).not.toContain("?");

    // follow the link: the token is read and removed from the address bar
    await page.goto(link);
    await expect(page.getByTestId("reset-confirm-submit")).toBeVisible();
    await expect(page).toHaveURL(/\/reset-password$/); // the fragment was stripped
    await page.getByLabel("New password", { exact: true }).fill(NEW);
    await page.getByLabel("New password again").fill("Mismatch-Password-1");
    await page.getByTestId("reset-confirm-submit").click();
    await expect(page.getByTestId("reset-error")).toContainText("not the same");
    await page.getByLabel("New password again").fill(NEW);
    await page.getByTestId("reset-confirm-submit").click();
    await expect(page.getByTestId("reset-done")).toBeVisible();

    // the other device was signed out; the old password is dead; the new one works
    await otherPage.reload();
    await expect(otherPage.getByTestId("auth-panel")).toBeVisible();
    await page.getByTestId("reset-signin").click();
    await page.getByLabel("Email").fill(email);
    await page.getByLabel("Password").fill(PW);
    await page.getByTestId("auth-submit").click();
    await expect(page.getByTestId("auth-error")).toHaveText("Incorrect email or password.");
    await page.getByLabel("Password").fill(NEW);
    await page.getByTestId("auth-submit").click();
    await expect(page.getByTestId("account-dashboard")).toBeVisible();

    // the same link a second time: refused, with the generic message
    const again = await browser.newPage();
    await again.goto(link);
    await again.getByLabel("New password", { exact: true }).fill("Third-Password-Here-3");
    await again.getByLabel("New password again").fill("Third-Password-Here-3");
    await again.getByTestId("reset-confirm-submit").click();
    await expect(again.getByTestId("reset-error")).toContainText("not valid any more");
    await other.close();
    await c.dispose();
  });

  test("asking for a link answers identically for an existing and a non-existing address, and only the real one is e-mailed", async ({ page }) => {
    const email = uniq();
    await signup(await visitor(ACCOUNTS), email);
    const before = sink.messages.length;
    const answers: string[] = [];
    for (const who of ["nobody-" + email, email]) {
      await page.goto(`${ACCOUNTS}/reset-password`);
      await page.getByLabel("Email").fill(who);
      await page.getByTestId("reset-request-submit").click();
      await expect(page.getByTestId("reset-sent")).toBeVisible();
      answers.push(await page.getByTestId("reset-sent").innerText());
    }
    expect(answers[0]).toBe(answers[1]);
    await waitForMessageTo(email);
    expect(sink.messages.slice(before).filter((m) => m.to.some((t) => t.startsWith("nobody-")))).toHaveLength(0);
  });

  test("the API: tokens are not returned, a wrong or malformed token is refused, an expired-looking junk token is refused, the page never leaks the token", async () => {
    const email = uniq();
    const c = await visitor(ACCOUNTS);
    await signup(c, email);
    const res = await c.post("/api/account/auth/password-reset/request", { data: { email } });
    expect(res.status()).toBe(202);
    expect(await res.text()).not.toMatch(/[A-Za-z0-9_-]{40,}/); // no token in the response
    for (const token of ["x".repeat(43), "A".repeat(43), "' OR 1=1 --".padEnd(30, "x")]) {
      const bad = await c.post("/api/account/auth/password-reset/confirm", { data: { token, new_password: NEW } });
      expect([bad.status(), (await bad.json()).code]).toEqual([400, "invalid_reset_token"]);
    }
    const weak = await c.post("/api/account/auth/password-reset/confirm", { data: { token: "x".repeat(43), new_password: "short" } });
    expect(weak.status()).toBe(422);
    // cross-site use is refused like every other state-changing call
    const evil = await c.post("/api/account/auth/password-reset/request", { data: { email }, headers: { origin: "https://evil.example" } });
    expect([evil.status(), (await evil.json()).code]).toEqual([403, "csrf_failed"]);
    await c.dispose();
  });

  test("a server without e-mail settings says so honestly and sends nothing", async ({ page }) => {
    const c = await visitor(NORMAL);
    expect(await (await c.get("/api/account/auth/password-reset/status")).json()).toEqual({ available: false });
    const r = await c.post("/api/account/auth/password-reset/request", { data: { email: "someone@example.com" } });
    expect([r.status(), (await r.json()).code]).toEqual([503, "email_not_configured"]);
    await page.goto(`${NORMAL}/reset-password`);
    await expect(page.getByTestId("reset-unavailable")).toContainText("not set up on this server");
    await expect(page.getByTestId("reset-request-submit")).toHaveCount(0);
    await c.dispose();
  });

  test("a malformed or oversized fragment is ignored and the page offers the request form instead", async ({ page }) => {
    await page.goto(`${ACCOUNTS}/reset-password#token=short`);
    await expect(page.getByTestId("reset-request-submit")).toBeVisible();
    await page.goto(`${ACCOUNTS}/reset-password#token=${"A".repeat(300)}`);
    await expect(page.getByTestId("reset-request-submit")).toBeVisible();
  });
});
