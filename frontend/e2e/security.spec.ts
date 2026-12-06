import { expect, request as pwRequest, test } from "@playwright/test";
import { webUrl } from "./stacks";

// Security checks through the real browser stack: response headers, Content-Security-Policy compatibility, CORS on the proxy routes,
// stored-XSS rendering and request-size limits. Isolated test stacks, test data only.
const NORMAL = webUrl("normal");
const ACCOUNTS = webUrl("accounts");
const PW = "Correct-Horse-9x";

test.describe("response headers", () => {
  test("every page carries the security headers, a Content-Security-Policy, and no server banner; HSTS is absent on plain HTTP", async ({ request }) => {
    for (const path of ["/", "/discover", "/dashboard"]) {
      const res = await request.get(`${NORMAL}${path}`);
      const h = res.headers();
      const csp = h["content-security-policy"] ?? "";
      for (const d of ["default-src 'self'", "object-src 'none'", "base-uri 'self'", "form-action 'self'", "frame-ancestors 'none'", "connect-src 'self'"]) expect(csp, `${path}: ${d}`).toContain(d);
      expect(csp).not.toContain("unsafe-eval");
      expect(csp).not.toMatch(/script-src[^;]*\*/); // no wildcard script sources
      expect(h["x-content-type-options"]).toBe("nosniff");
      expect(h["x-frame-options"]).toBe("DENY");
      expect(h["referrer-policy"]).toBe("strict-origin-when-cross-origin");
      expect(h["permissions-policy"]).toContain("camera=()");
      expect(h["cross-origin-opener-policy"]).toBe("same-origin");
      expect(h["x-powered-by"]).toBeUndefined();
      expect(h["strict-transport-security"]).toBeUndefined(); // never from local HTTP
      expect(csp).not.toContain("upgrade-insecure-requests");
    }
  });

  test("API routes answer with no-store and JSON, never HTML", async ({ request }) => {
    const res = await request.post(`${ACCOUNTS}/api/account/auth/login`, { data: { email: "a@example.com", password: PW }, headers: { origin: ACCOUNTS } });
    expect(res.headers()["cache-control"]).toBe("no-store");
    expect(res.headers()["content-type"]).toContain("application/json");
  });
});

test.describe("CORS on the browser-facing routes", () => {
  test("no cross-origin access is granted: no allow-origin header for any origin, preflights are not honoured", async ({ request }) => {
    for (const origin of ["https://evil.example", "null", NORMAL]) {
      for (const path of ["/api/discover", "/api/account/auth/me", "/api/recommend"]) {
        const simple = await request.get(`${ACCOUNTS}${path}`, { headers: { origin } });
        expect(simple.headers()["access-control-allow-origin"], `${origin} -> ${path}`).toBeUndefined();
        expect(simple.headers()["access-control-allow-credentials"]).toBeUndefined();
        const pre = await request.fetch(`${ACCOUNTS}${path}`, { method: "OPTIONS", headers: { origin, "access-control-request-method": "POST", "access-control-request-headers": "content-type,x-csrf-token" } });
        expect(pre.headers()["access-control-allow-origin"], `preflight ${origin} -> ${path}`).toBeUndefined();
      }
    }
  });

  test("a state-changing request from another origin is refused even with a valid-looking body", async ({ request }) => {
    const res = await request.post(`${ACCOUNTS}/api/account/auth/register`, { data: { email: "csrf@example.com", password: PW }, headers: { origin: "https://evil.example" } });
    expect([res.status(), (await res.json()).code]).toEqual([403, "csrf_failed"]);
  });
});

test.describe("stored XSS and hostile text", () => {
  test("hostile recipient names are shown as text and never run script or inject elements", async ({ page }) => {
    const email = `xss${Date.now()}@example.com`;
    await page.goto(`${ACCOUNTS}/dashboard`);
    await page.getByTestId("auth-switch").click();
    await page.getByLabel("Email").fill(email);
    await page.getByLabel("Password").fill(PW);
    await page.getByTestId("auth-submit").click();
    await page.getByTestId("account-dashboard").waitFor();
    const payloads = [`<img src=x onerror="window.__xss=1">`, `<script>window.__xss=2</script>`, `"><svg onload=window.__xss=3>`, `javascript:window.__xss=4`, `'; DROP TABLE users; --`];
    await page.getByTestId("tab-recipients").click();
    for (const p of payloads) {
      await page.getByTestId("add-recipient").click();
      await page.getByLabel("Name", { exact: true }).fill(p);
      await page.getByLabel("Relationship (optional)").fill(p.slice(0, 60));
      await page.getByTestId("recipient-save").click();
      await page.getByTestId("recipient-list").waitFor();
    }
    const list = page.getByTestId("recipient-list");
    await expect(list).toContainText(`<script>window.__xss=2</script>`); // shown literally
    await expect(list).toContainText(`'; DROP TABLE users; --`);
    expect(await list.locator("img, script, svg[onload]").count()).toBe(0); // nothing was injected as an element
    expect(await page.evaluate(() => (window as unknown as { __xss?: number }).__xss)).toBeUndefined(); // nothing executed
    await page.reload();
    await page.getByTestId("tab-recipients").click();
    await expect(page.getByTestId("recipient-list")).toContainText(`<img src=x onerror="window.__xss=1">`); // persisted text is still inert after a reload
    expect(await page.evaluate(() => (window as unknown as { __xss?: number }).__xss)).toBeUndefined();
    // the database survived the SQL payload: the account still works
    await expect(page.getByTestId("account-dashboard")).toBeVisible();
  });

  test("hostile text in the discovery chat is rendered inert", async ({ page }) => {
    await page.goto(`${NORMAL}/discover`);
    await page.waitForSelector("text=Who is the gift for?");
    const payload = `<img src=x onerror="window.__xss=9"><b>bold</b>`;
    await page.fill('input[aria-label="Your message"]', payload);
    await page.press('input[aria-label="Your message"]', "Enter");
    await page.waitForTimeout(1500);
    expect(await page.evaluate(() => (window as unknown as { __xss?: number }).__xss)).toBeUndefined();
    expect(await page.locator('[aria-label="Conversation messages"] img, [aria-label="Conversation messages"] b').count()).toBe(0);
  });
});

test.describe("request size and shape", () => {
  test("oversized and malformed bodies are refused with short safe errors", async () => {
    const c = await pwRequest.newContext({ baseURL: ACCOUNTS, extraHTTPHeaders: { origin: ACCOUNTS } });
    const big = await c.post("/api/account/auth/register", { data: Buffer.from(JSON.stringify({ email: "x@example.com", password: "x".repeat(50_000) })), headers: { "content-type": "application/json" } });
    expect(big.status()).toBe(413);
    const junk = await c.post("/api/account/auth/login", { data: Buffer.from("{nope"), headers: { "content-type": "application/json" } });
    expect(junk.status()).toBe(400);
    const body = await junk.text();
    expect(body).not.toMatch(/Traceback|node_modules|at \w+ \(|C:\\/);
    const disc = await pwRequest.newContext({ baseURL: NORMAL, extraHTTPHeaders: { origin: NORMAL } });
    const bigDiscover = await disc.post("/api/discover", { data: Buffer.from(JSON.stringify({ op: "start", message: "x".repeat(50_000) })), headers: { "content-type": "application/json" } });
    expect(bigDiscover.status()).toBe(413);
    await c.dispose();
    await disc.dispose();
  });
});
