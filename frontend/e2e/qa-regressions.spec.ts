import { expect, test, type Page } from "@playwright/test";
import { webUrl } from "./stacks";

// Regressions found by the pre-launch audit, in the browser and at the web server's own routes.
const BASE = webUrl("noretailer");
const LONG = "Wolfeschlegelsteinhausenbergerdorffwelchevoralternwarengewissenhaft";
const sideways = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

test("the discovery route refuses odd bodies cleanly", async ({ request }) => {
  for (const data of ["null", "[]", "42", '"x"', '{"op":"__proto__"}', '{"op":"constructor"}', '{"op":"toString"}']) {
    const r = await request.post(`${BASE}/api/discover`, { data, headers: { "content-type": "application/json", origin: BASE } });
    expect(r.status(), data).toBe(422);
  }
});

test("long unbroken names and titles never push a phone screen sideways", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 640 });
  const call = async (path: string, data: object, csrf = "", method = "POST") => {
    const r = await page.request.fetch(`${BASE}/api/account/${path}`, { method, data, headers: { origin: BASE, "x-csrf-token": csrf } });
    expect(r.ok(), `${path} ${r.status()}`).toBe(true);
    return r.json();
  };
  const { csrf_token: t } = await call("auth/register", { email: `long-${Date.now()}@example.com`, password: "Correct-Horse-Battery-9", display_name: LONG.slice(0, 60) });
  await call("account/consents", { kind: "memory", granted: true }, t, "PUT");
  const person = await call("recipients", { name: LONG, memory_enabled: true }, t);
  await call(`recipients/${person.id}/memories`, { kind: "likes", text: LONG }, t);
  await call("gifts", { recipient_id: person.id, title: LONG, status: "given", note: LONG }, t);
  await call("wishlist", { item_type: "manual", title: LONG, recipient_id: person.id, note: LONG }, t);
  await call("bundles", { name: LONG, budget_minor: 100000, recipient_id: person.id, items: [{ title: LONG }] }, t);
  await call("occasions", { title: LONG, date: "2027-01-05", recipient_id: person.id }, t);
  for (const tab of ["overview", "recipients", "calendar", "memory", "history", "wishlist", "bundles", "account"]) {
    await page.goto(`${BASE}/dashboard?tab=${tab}`);
    await expect(page.getByTestId("account-dashboard")).toBeVisible();
    await page.waitForLoadState("networkidle");
    expect(await sideways(page), tab).toBeLessThanOrEqual(0);
  }
  await page.goto(`${BASE}/discover`);
  await page.waitForSelector("text=Who is the gift for?");
  await page.fill('input[aria-label="Your message"]', `A gift for my friend who likes ${LONG}`);
  await page.press('input[aria-label="Your message"]', "Enter");
  await expect(page.getByRole("log")).toContainText("friend");
  expect(await sideways(page), "discover").toBeLessThanOrEqual(0);
  expect(await page.getByRole("log").evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(0);
});

test("an unknown address gets GiftBro's own page, in both themes", async ({ page }) => {
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme });
    const response = await page.goto(`${BASE}/no-such-page`);
    expect(response?.status()).toBe(404);
    await expect(page.getByRole("heading", { level: 1, name: "Page not found" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Go to the homepage" })).toBeVisible();
    await expect(page.locator("html")).toHaveAttribute("data-theme", colorScheme);
  }
});

test("a session that ends while the dashboard is open offers sign-in again", async ({ page }) => {
  const r = await page.request.post(`${BASE}/api/account/auth/register`, { data: { email: `ended-${Date.now()}@example.com`, password: "Correct-Horse-Battery-9" }, headers: { origin: BASE } });
  const { csrf_token } = await r.json();
  await page.goto(`${BASE}/dashboard`);
  await expect(page.getByTestId("account-dashboard")).toBeVisible();
  await page.waitForLoadState("networkidle");
  await page.request.post(`${BASE}/api/account/auth/logout`, { headers: { origin: BASE, "x-csrf-token": csrf_token } }); // signed out elsewhere
  await page.getByTestId("tab-wishlist").click();
  await expect(page.getByTestId("session-ended")).toHaveText("Your session has ended. Please sign in again.");
  await expect(page.getByTestId("auth-panel")).toBeVisible();
});

test("hearted items are forgotten when a signed-in session ends, and an anonymous visitor keeps theirs", async ({ page }) => {
  const KEY = "giftbro.wishlist.v1";
  const heart = () => page.evaluate((k) => localStorage.setItem(k, JSON.stringify([{ name: "Surprise ring", category: "Jewellery", price: 900, savedAt: 1 }])), KEY);
  const stored = () => page.evaluate((k) => localStorage.getItem(k), KEY);
  const password = "Correct-Horse-Battery-9";
  const register = async () => (await (await page.request.post(`${BASE}/api/account/auth/register`, { data: { email: `heart-${Date.now()}-${Math.random().toString(36).slice(2)}@example.com`, password }, headers: { origin: BASE } })).json()).csrf_token as string;
  const open = async () => {
    await page.goto(`${BASE}/dashboard`);
    await expect(page.getByTestId("account-dashboard")).toBeVisible();
    await page.waitForLoadState("networkidle");
  };

  await page.goto(`${BASE}/dashboard`);
  await expect(page.getByTestId("auth-panel")).toBeVisible();
  await heart();
  await page.reload();
  await expect(page.getByTestId("saved-gifts")).toContainText("Surprise ring"); // nobody signed in: it stays

  await register();
  await open();
  await page.getByTestId("tab-account").click();
  await page.getByTestId("sign-out").click();
  await expect(page.getByTestId("auth-panel")).toBeVisible();
  expect(await stored()).toBeNull();
  await expect(page.getByTestId("saved-gifts")).not.toContainText("Surprise ring");

  const csrf = await register(); // the next account on the same browser starts empty, and an ended session clears too
  await open();
  await heart();
  await page.request.post(`${BASE}/api/account/auth/logout`, { headers: { origin: BASE, "x-csrf-token": csrf } });
  await page.getByTestId("tab-wishlist").click();
  await expect(page.getByTestId("session-ended")).toBeVisible();
  expect(await stored()).toBeNull();

  await register();
  await open();
  await heart();
  await page.getByTestId("tab-privacy").click();
  await page.getByTestId("delete-toggle").click();
  await page.getByTestId("delete-form").locator('input[name="password"]').fill(password);
  await page.getByTestId("delete-confirm").click();
  await expect(page.getByTestId("auth-panel")).toBeVisible();
  expect(await stored()).toBeNull();
});

test("high contrast hides the decorative lettering that would cover the text", async ({ page }) => {
  await page.emulateMedia({ forcedColors: "active" });
  await page.goto(BASE);
  for (const mark of await page.locator("[data-watermark]").all()) await expect(mark).toBeHidden();
  await expect(page.locator("[data-watermark]")).toHaveCount(2);
});

test("a lost connection is explained in plain words", async ({ page, context }) => {
  await page.goto(`${BASE}/discover`);
  await page.waitForSelector("text=Who is the gift for?");
  await page.waitForLoadState("networkidle");
  await context.setOffline(true);
  await page.fill('input[aria-label="Your message"]', "a gift for my mum");
  await page.press('input[aria-label="Your message"]', "Enter");
  await expect(page.locator("main")).toContainText("We couldn't reach GiftBro. Check your connection and try again.");
  await expect(page.locator("main")).not.toContainText("Failed to fetch");
});
