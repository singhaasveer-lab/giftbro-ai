import { expect, test, type Page } from "@playwright/test";
import { DIALOG, say, waitSettled } from "./helpers";
import { webUrl } from "./stacks";

// The gifting layer end to end: Gift Bundler, Gift Studio, gift history, the wishlist, repeat-gift awareness and navigation. The "accounts" stack has its
// own throw-away accounts database; retailers are the labelled development mock; no AI is used. Accounts are registered through the app's own proxy.
const BASE = webUrl("accounts");
const PW = "Correct-Horse-9x";
const unique = () => `gf-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`;
const settled = (page: Page) => expect(page.getByTestId("sculpture-status")).toHaveAttribute("data-state", /^(responding|idle|listening|error)$/, { timeout: 30_000 });

async function signUp(page: Page, email = unique()) {
  const res = await page.request.post(`${BASE}/api/account/auth/register`, { data: { email, password: PW, display_name: "Owner" }, headers: { origin: BASE } });
  expect(res.status(), await res.text()).toBe(201);
  const body = await res.json();
  return { email, csrf: body.csrf_token as string };
}
async function api(page: Page, csrf: string, method: "GET" | "POST" | "PUT" | "DELETE" | "PATCH", path: string, data?: unknown) {
  const res = await page.request.fetch(`${BASE}/api/account/${path}`, { method, data, headers: { origin: BASE, "x-csrf-token": csrf } });
  expect(res.status(), `${method} ${path}: ${await res.text()}`).toBeLessThan(300);
  return res.status() === 204 ? null : res.json();
}
async function mum(page: Page, csrf: string, name = "Mum") {
  await api(page, csrf, "PUT", "account/consents", { kind: "memory", granted: true });
  const r = (await api(page, csrf, "POST", "recipients", { name, relationship: "Mother", memory_enabled: true, traits: { practical: 0.9 } })) as { id: string };
  await api(page, csrf, "POST", `recipients/${r.id}/memories`, { kind: "likes", text: "gardening, reading" });
  return r;
}
async function closeReveal(page: Page) {
  const opened = await page.locator(DIALOG).waitFor({ state: "visible", timeout: 2_500 }).then(() => true, () => false);
  if (opened) {
    await waitSettled(page);
    await page.keyboard.press("Escape");
    await expect(page.locator(DIALOG)).toHaveCount(0);
  }
}
const dash = (page: Page, tab: string) => page.goto(`${BASE}/dashboard?tab=${tab}`);

test.describe("navigation", () => {
  test("the main navigation reaches Discover, Bundler, Studio and Dashboard; nothing is labelled a preview any more", async ({ page }) => {
    await page.goto(BASE);
    const nav = page.getByRole("navigation", { name: "Primary" });
    for (const label of ["Discover", "Bundler", "Studio", "Dashboard"]) await expect(nav.getByRole("link", { name: label })).toBeVisible();
    await expect(nav).not.toContainText("preview");
    await nav.getByRole("link", { name: "Bundler" }).click();
    await expect(page).toHaveURL(/\/bundler$/);
    await expect(page.getByRole("heading", { level: 1 })).toContainText("A few gifts that go together");
  });

  test("the dashboard has tabs for memory, history, wishlist and bundles, and honours a deep link", async ({ page }) => {
    const { csrf } = await signUp(page);
    await mum(page, csrf);
    await dash(page, "history");
    await expect(page.getByTestId("history-section")).toBeVisible();
    for (const [id, testid] of [["wishlist", "wishlist-section"], ["bundles", "bundles-section"], ["memory", "memory-section"]]) {
      await page.getByTestId(`tab-${id}`).click();
      await expect(page.getByTestId(testid)).toBeVisible();
    }
    await expect(page.getByTestId("memory-card")).toContainText("likes".replace("likes", "Likes"));
    await expect(page.getByTestId("memory-card")).toContainText("gardening, reading");
  });
});

test.describe("Gift Bundler (no account)", () => {
  test("builds a varied bundle, keeps suggestions apart from prices, replaces a gift, and never calls an over-budget bundle within budget", async ({ page }) => {
    await page.goto(`${BASE}/bundler`);
    await page.getByTestId("bundler-budget").fill("2000");
    await page.getByTestId("bundler-occasion").fill("birthday");
    await page.getByTestId("bundler-interests").fill("gardening, reading, tea");
    await page.getByTestId("bundler-build").click();
    await expect(page.getByTestId("bundle-result")).toBeVisible();
    const items = page.getByTestId("bundle-item");
    await expect(items).toHaveCount(3);
    await expect(page.getByTestId("bundle-budget-status")).toContainText("Within your budget");
    await expect(page.getByTestId("total-suggested")).toHaveText("₹2,000");
    await expect(page.getByTestId("total-own")).toHaveText("₹0");
    await expect(page.getByTestId("bundle-result")).toContainText("not products");
    await expect(page.getByTestId("bundle-signin-hint")).toBeVisible();
    await expect(page.getByTestId("bundle-save")).toHaveCount(0);

    // replace one gift: a different title, the same suggested amount
    const before = await items.nth(1).getByTestId("bundle-item-title").inputValue();
    const share = await items.nth(1).getByTestId("bundle-item-allocation").innerText();
    await items.nth(1).getByTestId("bundle-item-replace").click();
    await expect(page.getByTestId("bundler-status")).toContainText("Replaced gift 2");
    expect(await items.nth(1).getByTestId("bundle-item-title").inputValue()).not.toBe(before);
    await expect(items.nth(1).getByTestId("bundle-item-allocation")).toHaveText(share);

    // typing a real price changes the counted total and the honest status; the suggested shares do not move
    await items.nth(0).getByTestId("bundle-item-price").fill("2500");
    await expect(page.getByTestId("total-own")).toHaveText("₹2,500");
    await expect(page.getByTestId("total-suggested")).toHaveText("₹2,000");
    await expect(page.getByTestId("bundle-budget-status")).toContainText("Over your budget by");
    await expect(page.getByTestId("bundle-budget-status")).not.toContainText("Within");
    await items.nth(0).getByTestId("bundle-item-price").fill("12x");
    await expect(page.getByRole("alert").filter({ hasText: "Use a number" })).toBeVisible();
    await items.nth(0).getByTestId("bundle-item-price").fill("");
    await expect(page.getByTestId("bundle-budget-status")).toContainText("Within your budget");

    // remove, and "try a different bundle"
    await items.nth(2).getByTestId("bundle-item-remove").click();
    await expect(items).toHaveCount(2);
    await page.getByTestId("bundle-another").click();
    await expect(items).toHaveCount(3);
  });

  test("a bad budget is explained, a tiny one shrinks the bundle, and nothing personal is kept in browser storage", async ({ page }) => {
    await page.goto(`${BASE}/bundler`);
    await page.getByTestId("bundler-budget").fill("10");
    await page.getByTestId("bundler-build").click();
    await expect(page.locator('p[role="alert"]')).toContainText("at least ₹50");
    await page.getByTestId("bundler-budget").fill("120");
    await page.getByTestId("bundler-size").selectOption("5");
    await page.getByTestId("bundler-interests").fill("tea");
    await page.getByTestId("bundler-build").click();
    await expect(page.getByTestId("bundle-item")).toHaveCount(2);
    await expect(page.getByTestId("bundle-result")).toContainText("only stretches to 2 gifts");
    const stored = await page.evaluate(() => JSON.stringify({ l: { ...localStorage }, s: { ...sessionStorage } }));
    expect(stored).not.toContain("tea");
    expect(stored).not.toContain("birthday");
  });
});

test.describe("Gift Studio (no account)", () => {
  test("creates a concept from what you typed, regenerates, changes theme and budget, and never invents a memory", async ({ page }) => {
    await page.goto(`${BASE}/studio`);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Make it personal");
    await page.getByTestId("studio-theme").selectOption("memory");
    await page.getByTestId("studio-name").fill("Asha");
    await page.getByTestId("studio-generate").click();
    const card = page.getByTestId("concept-card");
    await expect(card).toBeVisible();
    await expect(page.getByTestId("concept-needs-details")).toContainText("we will not make one up");
    await expect(card).toContainText("A concept, not a product");
    for (const heading of ["Why it suits", "Materials", "Suggested budget", "Step by step", "Presenting it", "Ways to personalise"]) await expect(card.getByRole("heading", { name: heading })).toBeVisible();
    await expect(page.getByTestId("concept-total")).toContainText("₹1,500 of ₹1,500");

    await page.getByTestId("studio-details").fill("She taught me to bake bread");
    await page.getByTestId("studio-generate").click();
    await expect(page.getByTestId("concept-needs-details")).toHaveCount(0);
    await expect(card).toContainText("You mentioned: She taught me to bake bread");

    const title = await page.getByTestId("concept-title").innerText();
    await page.getByTestId("studio-regenerate").click();
    await expect(page.getByTestId("concept-title")).not.toHaveText(title);
    await page.getByTestId("studio-budget").fill("800");
    await page.getByTestId("studio-theme").selectOption("experience");
    await page.getByTestId("studio-generate").click();
    await expect(card).toContainText("Experience");
    await expect(page.getByTestId("concept-total")).toContainText("₹800 of ₹800");

    // replace and edit a component
    await page.getByTestId("concept-component").first().fill("A picnic basket");
    await expect(page.getByTestId("concept-component").first()).toHaveValue("A picnic basket");
    await expect(page.getByTestId("studio-signin-hint")).toBeVisible();
    await expect(page.getByTestId("studio-save")).toHaveCount(0);
  });

  test("messages are editable drafts that use only the detail you give, with a bracketed gap when there is none", async ({ page }) => {
    await page.goto(`${BASE}/studio`);
    await page.getByTestId("studio-tab-message").click();
    await page.getByTestId("message-name").fill("Mum");
    await page.getByTestId("message-sender").fill("Asha");
    await page.getByTestId("message-generate").click();
    await expect(page.getByTestId("message-text")).toHaveValue(/Dear Mum,[\s\S]*\[Add one specific thing/);
    await expect(page.getByTestId("message-needs-details")).toBeVisible();
    await page.getByTestId("message-details").fill("the monsoon chai we shared");
    await page.getByTestId("message-tone").selectOption("heartfelt");
    await page.getByTestId("message-kind").selectOption("letter");
    await page.getByTestId("message-generate").click();
    await expect(page.getByTestId("message-text")).toHaveValue(/the monsoon chai we shared/);
    await expect(page.getByTestId("message-needs-details")).toHaveCount(0);
    await page.getByTestId("message-text").fill("My own words.");
    await expect(page.getByTestId("message-text")).toHaveValue("My own words.");
    const first = await page.getByTestId("message-text").inputValue();
    await page.getByTestId("message-another").click();
    await expect(page.getByTestId("message-text")).not.toHaveValue(first);
  });
});

test.describe("gift history", () => {
  test("record, filter, search, mark given only by choice, edit and remove; empty and permission states are explained", async ({ page }) => {
    await page.goto(`${BASE}/dashboard?tab=history`);
    await expect(page.getByRole("heading", { name: /sign in|create/i }).first()).toBeVisible(); // signed out: the sign-in form, no history

    const { csrf } = await signUp(page);
    await dash(page, "history");
    await expect(page.getByTestId("history-no-recipients")).toBeVisible();
    const m = await mum(page, csrf);
    await api(page, csrf, "POST", "recipients", { name: "Dad", relationship: "Father" });
    await dash(page, "history");
    await expect(page.getByTestId("history-empty")).toBeVisible();

    await page.getByTestId("gift-add").click();
    await page.getByTestId("gift-recipient").selectOption(m.id);
    await page.getByTestId("gift-title").fill("Herb garden kit");
    await page.getByTestId("gift-occasion").fill("Birthday");
    await page.getByTestId("gift-date").fill("2026-03-14");
    await page.getByTestId("gift-amount").fill("1299.50");
    await page.getByTestId("gift-note").fill("She loved it");
    await page.getByTestId("gift-save").click();
    await expect(page.getByTestId("history-status")).toHaveText("Gift recorded.");
    const entry = page.getByTestId("gift-entry").first();
    await expect(entry).toContainText("Herb garden kit");
    await expect(entry.getByTestId("gift-entry-status")).toHaveText("Considering"); // never assumed purchased or given
    await expect(entry.getByTestId("gift-entry-amount")).toContainText("₹1,299.50");
    await expect(entry.getByTestId("gift-entry-amount")).toContainText("Entered by you");
    await expect(page.getByTestId("history-timeline")).toContainText("March 2026");
    await expect(page.getByTestId("recently-given")).toHaveCount(0);

    await entry.getByRole("button", { name: "Mark Herb garden kit as given" }).click();
    await expect(entry.getByTestId("gift-entry-status")).toHaveText("Given");
    await expect(page.getByTestId("recently-given")).toContainText("Herb garden kit");

    // a second gift, to prove the filters
    await page.getByTestId("gift-add").click();
    await page.getByTestId("gift-recipient").selectOption({ label: "Dad" });
    await page.getByTestId("gift-title").fill("Leather wallet");
    await page.getByTestId("gift-status").selectOption("planned");
    await page.getByTestId("gift-occasion").fill("Diwali");
    await page.getByTestId("gift-save").click();
    await expect(page.getByTestId("gift-entry")).toHaveCount(2);
    await page.getByTestId("history-filter-recipient").selectOption({ label: "Mum" });
    await expect(page.getByTestId("gift-entry")).toHaveCount(1);
    await page.getByTestId("history-filter-recipient").selectOption("");
    await page.getByTestId("history-filter-occasion").selectOption("Diwali");
    await expect(page.getByTestId("gift-entry")).toHaveCount(1);
    await expect(page.getByTestId("gift-entry")).toContainText("Leather wallet");
    await page.getByTestId("history-filter-occasion").selectOption("");
    await page.getByTestId("history-filter-status").selectOption("given");
    await expect(page.getByTestId("gift-entry")).toHaveCount(1);
    await page.getByTestId("history-filter-status").selectOption("");
    await page.getByTestId("history-search").fill("zzz");
    await expect(page.getByTestId("history-no-match")).toBeVisible();
    await page.getByTestId("history-search").fill("wallet");
    await expect(page.getByTestId("gift-entry")).toHaveCount(1);
    await page.getByTestId("history-search").fill("");

    // edit, then a validation error, then remove (two steps)
    await page.getByRole("button", { name: "Edit Leather wallet" }).click();
    await page.getByTestId("gift-title").fill("Brown leather wallet");
    await page.getByTestId("gift-amount").fill("abc");
    await page.getByTestId("gift-save").click();
    await expect(page.getByRole("alert").filter({ hasText: "Use a number" })).toBeVisible();
    await page.getByTestId("gift-amount").fill("");
    await page.getByTestId("gift-save").click();
    await expect(page.getByTestId("history-status")).toHaveText("Changes saved.");
    await expect(page.getByTestId("gift-entry").filter({ hasText: "Brown leather wallet" })).toHaveCount(1);
    await page.getByRole("button", { name: "Remove Brown leather wallet" }).click();
    await page.getByTestId("gift-remove-yes").click();
    await expect(page.getByTestId("gift-entry")).toHaveCount(1);

    // from the Recipients tab straight to one person's history
    await page.getByTestId("tab-recipients").click();
    await page.getByRole("button", { name: "Gift history for Mum" }).click();
    await expect(page.getByTestId("history-filter-recipient")).toHaveValue(m.id);
  });

  test("another account cannot read or change someone's history, even with the ids", async ({ page, browser }) => {
    const a = await signUp(page);
    const m = await mum(page, a.csrf);
    const gift = (await api(page, a.csrf, "POST", "gifts", { recipient_id: m.id, title: "Private gift" })) as { id: string };
    const ctx = await browser.newContext();
    const other = await ctx.newPage();
    const b = await signUp(other);
    expect(((await api(other, b.csrf, "GET", "gifts")) as { gifts: unknown[] }).gifts).toEqual([]);
    for (const [method, path, data] of [["PATCH", `gifts/${gift.id}`, { note: "x" }], ["DELETE", `gifts/${gift.id}`, undefined]] as const) {
      const res = await other.request.fetch(`${BASE}/api/account/${path}`, { method, data, headers: { origin: BASE, "x-csrf-token": b.csrf } });
      expect(res.status()).toBe(404);
    }
    const anon = await page.context().browser()!.newContext();
    expect((await anon.request.get(`${BASE}/api/account/gifts`)).status()).toBe(401);
    await ctx.close();
    await anon.close();
  });
});

test.describe("wishlist", () => {
  test("add your own, see the four kinds apart, filter, prioritise, and move to gift history by choice", async ({ page }) => {
    const { csrf } = await signUp(page);
    const m = await mum(page, csrf);
    await api(page, csrf, "POST", "wishlist", { item_type: "idea", title: "Indoor herb kit", recipient_id: m.id, priority: "high", source_label: "Suggested for birthday", payload: { reasons: ["Matches Mum's saved interest in gardening"] } });
    await api(page, csrf, "POST", "wishlist", { item_type: "concept", title: "A memory jar", payload: { steps: ["a", "b"], difficulty: "Easy", minutes: 60 } });
    await api(page, csrf, "POST", "wishlist", { item_type: "bundle", title: "Birthday bundle", payload: { items: [{ title: "Tea sampler", allocation_minor: 100000 }] } });
    await dash(page, "wishlist");
    await expect(page.getByTestId("wishlist-empty")).toHaveCount(0);

    await page.getByTestId("wish-add").click();
    await page.getByTestId("wish-title").fill("Embroidered shawl");
    await page.getByTestId("wish-recipient").selectOption(m.id);
    await page.getByTestId("wish-priority").selectOption("low");
    await page.getByTestId("wish-save").click();
    await expect(page.getByTestId("wishlist-status")).toHaveText("Added to your wishlist.");
    await expect(page.getByTestId("wish-card")).toHaveCount(4);
    const types = await page.getByTestId("wish-type").allInnerTexts();
    expect(types.map((t) => t.trim().toLowerCase()).sort()).toEqual(["gift bundle", "gift idea", "gift studio concept", "your own entry"]);
    await expect(page.getByTestId("wishlist-section")).toContainText("not verified products");
    // no price anywhere: the only amount is a bundle's own labelled "suggested" share of a budget
    expect(((await page.getByTestId("wishlist-section").innerText()).replace(/suggested ₹[\d,]+/g, ""))).not.toContain("₹");
    const idea = page.getByTestId("wish-card").filter({ hasText: "Indoor herb kit" });
    await expect(idea).toContainText("Matches Mum's saved interest in gardening"); // the original reason is kept
    await expect(idea.getByTestId("wish-source")).toHaveText("Suggested for birthday");

    await page.getByTestId("wish-filter-type").selectOption("manual");
    await expect(page.getByTestId("wish-card")).toHaveCount(1);
    await page.getByTestId("wish-filter-type").selectOption("");
    await page.getByTestId("wish-filter-priority").selectOption("high");
    await expect(page.getByTestId("wish-card")).toHaveCount(1);
    await page.getByTestId("wish-filter-priority").selectOption("");
    await page.getByTestId("wish-search").fill("jar");
    await expect(page.getByTestId("wish-card")).toHaveCount(1);
    await page.getByTestId("wish-search").fill("");
    await page.getByTestId("wish-sort").selectOption("title");
    await expect(page.getByTestId("wish-card-title").first()).toHaveText("A memory jar");
    await page.getByTestId("wish-group").selectOption("type");
    await expect(page.getByTestId("wish-group-heading")).toHaveCount(4);
    await page.getByTestId("wish-group").selectOption("none");

    // the same title again is refused
    await page.getByTestId("wish-add").click();
    await page.getByTestId("wish-title").fill("embroidered SHAWL");
    await page.getByTestId("wish-recipient").selectOption(m.id);
    await page.getByTestId("wish-save").click();
    await expect(page.getByRole("alert").filter({ hasText: "already on your wishlist" })).toBeVisible();
    await page.keyboard.press("Escape");

    // priority, then move to history: only because the person chose "purchased"
    const shawl = page.getByTestId("wish-card").filter({ hasText: "Embroidered shawl" });
    await shawl.getByTestId("wish-card-priority").selectOption("high");
    await expect(page.getByTestId("wishlist-status")).toHaveText("Priority set to high.");
    await shawl.getByTestId("wish-move").click();
    await page.getByTestId("move-status").selectOption("purchased");
    await page.getByTestId("move-amount").fill("1800");
    await page.getByTestId("move-save").click();
    await expect(page.getByTestId("wishlist-status")).toContainText("Moved “Embroidered shawl” to your gift history");
    await expect(page.getByTestId("wish-card").filter({ hasText: "Embroidered shawl" })).toHaveCount(0); // "still to buy" no longer lists it
    await page.getByTestId("wish-filter-status").selectOption("purchased");
    await expect(page.getByTestId("wish-card").filter({ hasText: "Embroidered shawl" })).toHaveCount(1);
    await dash(page, "history");
    const entry = page.getByTestId("gift-entry").filter({ hasText: "Embroidered shawl" });
    await expect(entry.getByTestId("gift-entry-status")).toHaveText("Purchased");
    await expect(entry).toContainText("₹1,800");

    // edit and remove
    await dash(page, "wishlist");
    await page.getByRole("button", { name: "Edit A memory jar" }).click();
    await page.getByTestId("wish-title").fill("A memory jar for Mum");
    await page.getByTestId("wish-save").click();
    await expect(page.getByTestId("wish-card").filter({ hasText: "A memory jar for Mum" })).toHaveCount(1);
    await page.getByRole("button", { name: "Remove A memory jar for Mum" }).click();
    await page.getByTestId("wish-remove-yes").click();
    await expect(page.getByTestId("wish-card").filter({ hasText: "A memory jar for Mum" })).toHaveCount(0);
    await expect(page.getByTestId("wish-back-to-discovery")).toHaveAttribute("href", "/discover");
  });
});

test.describe("discovery integration", () => {
  async function chatAboutMum(page: Page, csrf: string) {
    const m = await mum(page, csrf);
    await page.goto(`${BASE}/discover`);
    await page.waitForSelector("text=Who is the gift for?");
    await page.getByTestId("recipient-chip").filter({ hasText: "Mum" }).click();
    await page.getByTestId("profile-use").click();
    await expect(page.getByTestId("profile-active")).toBeVisible();
    await settled(page);
    await say(page, "A birthday gift for my mum, budget ₹3,000");
    await settled(page);
    await closeReveal(page);
    await expect(page.getByTestId("idea-card").first()).toBeVisible();
    return m;
  }

  test("an idea can be saved to the wishlist with its reasons; a similar recorded gift is flagged, never removed, and can be waved through", async ({ page }) => {
    const { csrf } = await signUp(page);
    const m = await chatAboutMum(page, csrf);
    const first = page.getByTestId("idea-card").first();
    const title = (await first.getByRole("heading", { level: 3 }).innerText()).trim();
    const reasons = await first.locator("li").allInnerTexts();

    await first.getByRole("button", { name: `Save ${title} to your wishlist` }).click();
    await expect(page.getByTestId("idea-status")).toContainText("Saved to your wishlist");
    await expect(first.getByRole("button", { name: `${title} is saved to your wishlist` })).toBeDisabled();
    const saved = ((await api(page, csrf, "GET", "wishlist")) as { items: { title: string; item_type: string; recipient_id: string; payload: { reasons: string[] } }[] }).items;
    expect(saved).toHaveLength(1);
    expect(saved[0]).toMatchObject({ title, item_type: "idea", recipient_id: m.id });
    expect(saved[0].payload.reasons.length).toBeGreaterThan(0);
    for (const r of saved[0].payload.reasons) expect(reasons).toContain(r);

    // record a similar gift, then come back to the same conversation
    const count = await page.getByTestId("idea-card").count();
    await api(page, csrf, "POST", "gifts", { recipient_id: m.id, title, status: "given", event_date: "2026-01-01" });
    await page.reload();
    await expect(page.getByTestId("idea-card")).toHaveCount(count); // nothing removed
    const note = page.getByTestId("repeat-note").first();
    await expect(note).toContainText("You recorded giving Mum");
    await expect(note).toContainText("You can still choose it");
    await note.getByRole("button", { name: /That similar gift is fine/ }).click();
    await expect(page.getByTestId("repeat-note")).toHaveCount(0);
    await expect(page.getByTestId("idea-card")).toHaveCount(count);
    await expect(page.getByTestId("build-bundle-link")).toContainText("Turn this brief into a gift bundle");
  });

  test("an anonymous visitor can still discover, with no save button and no history lookups", async ({ page }) => {
    await page.goto(`${BASE}/discover`);
    await say(page, "A birthday gift for my girlfriend who likes painting, budget ₹3,000");
    await settled(page);
    await closeReveal(page);
    await expect(page.getByTestId("idea-card").first()).toBeVisible();
    await expect(page.getByRole("button", { name: /to your wishlist/ })).toHaveCount(0);
    await expect(page.getByTestId("idea-signin-hint")).toBeVisible();
    await expect(page.getByTestId("repeat-note")).toHaveCount(0);
    const keys = await page.evaluate(() => Object.keys(sessionStorage).concat(Object.keys(localStorage)));
    expect(keys.filter((k) => k !== "giftbro.conversation" && /wish|gift|bundle|history|memory/i.test(k))).toEqual([]); // only the opaque conversation id is kept
  });

  test("the chat's brief becomes a bundle for the chosen recipient, which can be saved, reopened, duplicated and deleted", async ({ page }) => {
    const { csrf } = await signUp(page);
    await chatAboutMum(page, csrf);
    await page.getByTestId("build-bundle-link").getByRole("link", { name: "Turn this brief into a gift bundle" }).click();
    await expect(page).toHaveURL(/\/bundler\?from=chat/);
    await expect(page.getByTestId("bundle-result")).toBeVisible();
    await expect(page.getByRole("heading", { name: "A bundle for Mum" })).toBeVisible();
    await page.getByTestId("bundle-name").fill("Mum's birthday set");
    await page.getByTestId("bundle-item").first().getByTestId("bundle-item-price").fill("450");
    await page.getByTestId("bundle-save").click();
    await expect(page.getByTestId("bundler-status")).toContainText("Saved “Mum's birthday set”");
    await page.getByTestId("bundle-to-wishlist").click();
    await expect(page.getByTestId("bundler-status")).toContainText("Added to your wishlist as a bundle idea");

    await dash(page, "bundles");
    const cardEl = page.getByTestId("bundle-card").filter({ hasText: "Mum's birthday set" });
    await expect(cardEl).toContainText("for Mum");
    await cardEl.getByTestId("bundle-open-btn").click();
    await expect(page.getByTestId("total-own")).toHaveText("₹450"); // the entered price survived the round trip, recomputed on the server
    await page.getByTestId("saved-bundle-name").fill("Mum's set v2");
    await page.getByTestId("saved-bundle-save").click();
    await expect(page.getByTestId("bundles-status")).toContainText("Bundle saved");
    await page.getByTestId("saved-bundle-duplicate").click();
    await expect(page.getByTestId("bundles-status")).toContainText("Made a copy");
    await page.getByRole("button", { name: "Back to all bundles" }).click();
    await expect(page.getByTestId("bundle-card")).toHaveCount(2);
    await page.getByRole("button", { name: /^Delete Mum's set v2 \(copy\)$/ }).click();
    await page.getByTestId("bundle-delete-yes").click();
    await expect(page.getByTestId("bundle-card")).toHaveCount(1);
  });

  test("with a saved recipient the Bundler applies their exclusions and wishlist; the Studio saves a concept to the wishlist and turns it into a bundle", async ({ page }) => {
    const { csrf } = await signUp(page);
    const m = await mum(page, csrf);
    await api(page, csrf, "POST", `recipients/${m.id}/memories`, { kind: "dislikes", text: "Strong fragrances" });
    await api(page, csrf, "POST", "wishlist", { item_type: "manual", title: "Embroidered shawl", recipient_id: m.id, priority: "high" });
    await page.goto(`${BASE}/bundler`);
    await page.getByTestId("bundler-recipient").selectOption(m.id);
    await page.getByTestId("bundler-budget").fill("3000");
    await page.getByTestId("bundler-size").selectOption("6");
    await page.getByTestId("bundler-occasion").fill("birthday");
    await page.getByTestId("bundler-build").click();
    await expect(page.getByTestId("bundle-result")).toContainText("A bundle for Mum");
    const titles = await page.getByTestId("bundle-item-title").evaluateAll((els) => els.map((e) => (e as HTMLInputElement).value.toLowerCase()));
    expect(titles).toContain("embroidered shawl");
    expect(titles.filter((t) => /candle|scent/.test(t))).toEqual([]);
    await page.getByTestId("bundler-use-wishlist").uncheck();
    await page.getByTestId("bundler-build").click();
    await expect(page.getByTestId("bundler-status")).toContainText("Built a bundle");
    const without = await page.getByTestId("bundle-item-title").evaluateAll((els) => els.map((e) => (e as HTMLInputElement).value.toLowerCase()));
    expect(without).not.toContain("embroidered shawl");

    await page.goto(`${BASE}/studio`);
    await page.getByTestId("studio-recipient").selectOption(m.id);
    await page.getByTestId("studio-theme").selectOption("gift_box");
    await page.getByTestId("studio-generate").click();
    await expect(page.getByTestId("concept-card")).toContainText("gardening"); // from Mum's approved likes
    await page.getByTestId("studio-save").click();
    await expect(page.getByTestId("studio-status")).toContainText("Saved to your wishlist as a Gift Studio concept");
    await page.getByTestId("studio-bundle").click();
    await expect(page.getByTestId("studio-status")).toContainText("Turned into the bundle");
    await dash(page, "wishlist");
    await expect(page.getByTestId("wish-card").filter({ has: page.getByText("Gift Studio concept", { exact: true }) })).toHaveCount(1);
    await dash(page, "bundles");
    await expect(page.getByTestId("bundle-card")).toHaveCount(1);
  });
});
