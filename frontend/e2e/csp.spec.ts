import { expect, test } from "@playwright/test";
import { API_CSP, buildCsp, httpsEnabled, newNonce } from "../lib/csp";
import { webUrl } from "./stacks";

// ---------------------------------------------------------------------------------------------------------------- pure policy logic
test.describe("CSP builder", () => {
  test("nonces are 128 random bits, base64, and never repeat", () => {
    const seen = new Set<string>();
    for (let i = 0; i < 2000; i++) {
      const n = newNonce();
      expect(n).toMatch(/^[A-Za-z0-9+/]{22}==$/); // 16 bytes in base64
      expect(Buffer.from(n, "base64")).toHaveLength(16);
      seen.add(n);
    }
    expect(seen.size).toBe(2000);
  });

  test("production policy: nonce + same-origin only, no unsafe-inline, no unsafe-eval, no strict-dynamic, inline handlers and plugins refused", () => {
    const csp = buildCsp({ nonce: "NONCE123", dev: false, https: false });
    const dir = (name: string) => csp.split("; ").find((d) => d.startsWith(name + " ")) ?? "";
    expect(dir("script-src")).toBe("script-src 'self' 'nonce-NONCE123'");
    expect(csp).not.toContain("strict-dynamic");
    expect(dir("style-src")).toBe("style-src 'self' 'nonce-NONCE123'");
    expect(dir("script-src-attr")).toBe("script-src-attr 'none'");
    expect(csp).not.toContain("unsafe-inline");
    expect(csp).not.toContain("unsafe-eval");
    expect(csp).not.toContain("style-src-attr"); // off unless explicitly enabled
    for (const d of ["default-src 'self'", "connect-src 'self'", "object-src 'none'", "base-uri 'self'", "form-action 'self'", "frame-ancestors 'none'", "font-src 'self'"]) expect(csp).toContain(d);
    expect(csp).not.toMatch(/(script|connect|default)-src[^;]*(\*|http:)/);
    expect(csp).not.toContain("upgrade-insecure-requests"); // only for declared HTTPS
  });

  test("development policy is separate: eval and websockets for tooling, never HSTS or upgrade-insecure-requests", () => {
    const csp = buildCsp({ nonce: "N", dev: true, https: true });
    expect(csp).toContain("'unsafe-eval'");
    expect(csp).toContain("connect-src 'self' ws: wss:");
    expect(csp).not.toContain("upgrade-insecure-requests"); // dev ignores the https flag entirely
    expect(buildCsp({ nonce: "N", dev: false, https: false })).not.toContain("unsafe-eval");
  });

  test("HTTPS-only behaviour: upgrade-insecure-requests and HSTS follow GIFTBRO_HTTPS in production only", () => {
    expect(buildCsp({ nonce: "N", dev: false, https: true })).toContain("upgrade-insecure-requests");
    expect(httpsEnabled({ NODE_ENV: "production", GIFTBRO_HTTPS: "1" })).toBe(true);
    expect(httpsEnabled({ NODE_ENV: "production", GIFTBRO_HTTPS: "0" })).toBe(false);
    expect(httpsEnabled({ NODE_ENV: "production" })).toBe(false);
    expect(httpsEnabled({ NODE_ENV: "development", GIFTBRO_HTTPS: "1" })).toBe(false);
  });

  test("the style-attribute allowance is explicit and opt-in", () => {
    expect(buildCsp({ nonce: "N", dev: false, https: false, styleAttrInline: true })).toContain("style-src-attr 'unsafe-inline'");
  });

  test("API responses may not load or frame anything", () => {
    expect(API_CSP).toBe("default-src 'none'; frame-ancestors 'none'");
  });
});

// ---------------------------------------------------------------------------------------------------------------- the real policy
const BASE = webUrl("normal");
const nonceOf = (csp: string) => /'nonce-([^']+)'/.exec(csp)?.[1] ?? "";

test.describe("the real nonce-based policy on the running application", () => {
  test("each request gets a different nonce, and every script and style element of the page carries THAT request's nonce", async ({ request }) => {
    const nonces = new Set<string>();
    for (let i = 0; i < 4; i++) {
      const res = await request.get(`${BASE}/discover`);
      const csp = res.headers()["content-security-policy"];
      const nonce = nonceOf(csp);
      expect(nonce).toMatch(/^[A-Za-z0-9+/]{22}==$/);
      nonces.add(nonce);
      const html = await res.text();
      const inline = [...html.matchAll(/<script(?![^>]*\bsrc=)[^>]*>/g)].map((m) => m[0]);
      expect(inline.length, "page has inline bootstrap scripts").toBeGreaterThan(0);
      for (const tag of inline) expect(tag, tag).toContain(`nonce="${nonce}"`);
      for (const tag of [...html.matchAll(/<script[^>]*\bsrc=[^>]*>/g)].map((m) => m[0])) expect(tag, tag).toContain(`nonce="${nonce}"`);
      for (const tag of [...html.matchAll(/<style[^>]*>/g)].map((m) => m[0])) expect(tag, tag).toContain(`nonce="${nonce}"`);
      expect(res.headers()["cache-control"] ?? "").not.toMatch(/s-maxage|public|immutable/); // a nonce page must never be cached for others
    }
    expect(nonces.size).toBe(4);
  });

  test("every page and the API routes carry a policy; pages have no unsafe-inline or unsafe-eval", async ({ request }) => {
    for (const path of ["/", "/discover", "/dashboard", "/studio", "/chat", "/definitely-not-a-page"]) {
      const csp = (await request.get(`${BASE}${path}`)).headers()["content-security-policy"] ?? "";
      expect(csp, path).toMatch(/script-src 'self' 'nonce-[^']+'(;|$)/);
      expect(csp.split("; ").find((d) => d.startsWith("script-src ")), path).not.toMatch(/unsafe-|strict-dynamic/);
      expect(csp.split("; ").find((d) => d.startsWith("style-src ")), path).not.toContain("unsafe-inline"); // style ELEMENTS need the nonce
      expect(csp, path).toContain("style-src-attr 'unsafe-inline'"); // the one documented exception: style attributes only
    }
    for (const path of ["/api/discover", "/api/account/auth/me"]) {
      expect((await request.get(`${BASE}${path}`)).headers()["content-security-policy"], path).toBe("default-src 'none'; frame-ancestors 'none'");
    }
  });

  test("the browser refuses injected markup: inline scripts, inline handlers, foreign scripts, a replayed old nonce and <style>", async ({ page, request }) => {
    const old = nonceOf((await request.get(`${BASE}/discover`)).headers()["content-security-policy"]); // a nonce stolen from an earlier request
    await page.addInitScript(() => {
      (window as unknown as { __v: string[] }).__v = [];
      document.addEventListener("securitypolicyviolation", (e) => (window as unknown as { __v: string[] }).__v.push(`${e.violatedDirective}`));
    });
    await page.goto(`${BASE}/discover`);
    await page.waitForSelector("text=Who is the gift for?");
    const result = await page.evaluate(async (oldNonce) => {
      const w = window as unknown as Record<string, unknown>;
      const out: Record<string, string> = {};
      const holder = document.createElement("div");
      holder.innerHTML = '<img src="x" onerror="window.__handler = 1">'; // 4. inline event handler attribute
      document.body.appendChild(holder);
      const st = document.createElement("style"); // 5. injected <style> element without the nonce
      st.textContent = "body { outline: 9px solid red !important }";
      document.head.appendChild(st);
      // (eval is NOT tested here: code run through the test harness is exempt from eval restrictions. The policy has no 'unsafe-eval';
      //  that is asserted on the real response headers above and in the builder tests.)
      // Even running script cannot load a foreign script:
      out.foreign = await new Promise<string>((res) => {
        const s = document.createElement("script");
        s.src = "https://evil.example/y.js";
        s.onload = () => res("LOADED");
        s.onerror = () => res("blocked");
        document.head.appendChild(s);
        setTimeout(() => res("blocked"), 3000);
      });
      await new Promise((r) => setTimeout(r, 500));
      out.styleApplied = getComputedStyle(document.body).outlineStyle !== "none" ? "APPLIED" : "blocked";
      out.violationsBefore = String((w.__v as string[]).length);
      // Last, because document.write replaces the whole document: parser-inserted injection is what a real XSS looks like.
      // Parser-inserted injection is what a real XSS looks like (markup reaching the HTML parser), so that is what is tested:
      document.write("<script>window.__inline = 1</" + "script>"); // 1. inline script, no nonce
      document.write('<script nonce="' + oldNonce + '">window.__replay = 1</' + "script>"); // 2. nonce replayed from another request
      document.write('<script src="https://evil.example/x.js"></' + "script>"); // 3. script from another origin (parser-inserted)
      await new Promise((r) => setTimeout(r, 400));
      const all: Record<string, string> = { ...out, inline: String(w.__inline), replay: String(w.__replay), handler: String(w.__handler) };
      return all;
    }, old);
    expect(result.inline, "inline script without nonce").toBe("undefined");
    expect(result.replay, "script with a replayed nonce").toBe("undefined");
    expect(result.handler, "inline event handler").toBe("undefined");
    expect(result.foreign).toBe("blocked");
    expect(result.styleApplied).toBe("blocked");
    expect(Number(result.violationsBefore), "the browser itself reported the blocks").toBeGreaterThanOrEqual(3); // inline handler, foreign script, injected <style>
  });

  test("the real application works under the policy: every page renders, the discovery flow and Gift Reveal run, with ZERO violations", async ({ page }) => {
    const seen: string[] = [];
    await page.addInitScript(() => {
      (window as unknown as { __v: string[] }).__v = [];
      document.addEventListener("securitypolicyviolation", (e) => (window as unknown as { __v: string[] }).__v.push(`${e.violatedDirective} ${e.blockedURI}`));
    });
    const drain = async () => seen.push(...(await page.evaluate(() => (window as unknown as { __v: string[] }).__v)));
    const errors: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    for (const path of ["/", "/discover", "/dashboard", "/studio", "/chat"]) {
      const r = await page.goto(`${BASE}${path}`, { waitUntil: "networkidle" });
      expect(r?.status(), path).toBe(200);
      await page.waitForTimeout(400);
      await drain();
    }
    await page.goto(`${BASE}/discover`);
    await page.waitForSelector("text=Who is the gift for?");
    const say = async (t: string) => { await page.fill('input[aria-label="Your message"]', t); await page.press('input[aria-label="Your message"]', "Enter"); };
    await say("Find a gift for my girlfriend");
    await page.waitForSelector("text=What's the occasion?");
    await page.click('button:has-text("Skip this question")');
    await page.waitForSelector("text=What's your budget?");
    await page.waitForSelector('button:has-text("Skip this question"):not([disabled])');
    await say("Budget is ₹3,000");
    await page.waitForSelector("text=What do they enjoy?");
    await say("She likes painting and travelling");
    const dialog = page.locator('[data-testid="gift-reveal"]');
    await expect(dialog).toBeVisible({ timeout: 30_000 });
    await page.waitForFunction(() => document.querySelector('[data-testid="gift-reveal"]')?.getAttribute("data-settled") === "true", null, { timeout: 30_000 });
    await page.getByRole("button", { name: /explore my gifts/i }).click();
    await expect(dialog).toHaveCount(0);
    await drain();
    expect(seen, "CSP violations").toEqual([]);
    expect(errors, "uncaught page errors").toEqual([]);
  });
});
