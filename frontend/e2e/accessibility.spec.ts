import { expect, test, type Page } from "@playwright/test";
import { addDays, todayLocal } from "../lib/calendar";
import { api, closeReveal, makeMum, settled, signUp } from "./account-helpers";
import { audit, reflow } from "./a11y-audit";
import { say } from "./helpers";
import { webUrl } from "./stacks";

// Automated accessibility checks towards WCAG 2.2 AA, without extra dependencies. They catch missing names, duplicate ids, heading problems,
// low text contrast, small targets, sideways scrolling when zoomed, and keyboard/focus behaviour. They are NOT a certification and do not replace
// testing with a real screen reader (docs/ACCESSIBILITY_MANUAL_CHECKLIST.md).
const BASE = webUrl("accounts");

async function seed(page: Page) {
  const { csrf } = await signUp(page);
  const m = await makeMum(page, csrf, { birthday_month_day: "03-14" });
  await api(page, csrf, "PUT", "account/consents", { kind: "reminders", granted: true });
  const o = (await api(page, csrf, "POST", "occasions", { title: "Anniversary of the very long named celebration dinner", recipient_id: m.id, date: addDays(todayLocal(), 4), remind_days: [7], note: "Book a table" })) as { id: string };
  await api(page, csrf, "POST", "gifts", { recipient_id: m.id, title: "Silk scarf", status: "given", event_date: "2026-03-14", amount_minor: 150000, note: "Loved it" });
  await api(page, csrf, "POST", "wishlist", { item_type: "manual", title: "Embroidered shawl", recipient_id: m.id });
  await api(page, csrf, "POST", "bundles", { name: "Birthday set", budget_minor: 300000, recipient_id: m.id, items: [{ kind: "idea", title: "Tea sampler", allocation_minor: 300000, why: ["Because"] }] });
  return { csrf, mum: m, occasion: o };
}

test.describe("automated page audits", () => {
  test("the audit itself reports the problems it is meant to catch", async ({ page }) => {
    await page.goto(`${BASE}/studio`);
    await expect(page.locator("h1")).toBeVisible();
    await page.evaluate(() => {
      const box = document.createElement("div");
      box.innerHTML = '<h1>Second heading</h1><p style="color:#b9b2a8;background:#f2ebdd">Pale text on cream</p><button style="width:40px;height:40px"></button><button style="width:12px;height:12px;overflow:hidden">x</button><span id="dup">a</span><span id="dup">b</span><div style="width:900px">wide</div>';
      document.querySelector("main, body")!.appendChild(box);
    });
    const found = (await audit(page)).join("\n");
    for (const expected of ["contrast", "no accessible name", "duplicate id: dup", "expected one h1, found 2", "target smaller than 24px"]) expect(found).toContain(expected);
    expect((await reflow(page, "probe")).join()).toContain("scrolls sideways at 320px");
  });

  test("dashboard tabs, including the calendar views and its dialogs", async ({ page }) => {
    test.setTimeout(180_000);
    await seed(page);
    const found: string[] = [];
    const check = async (where: string, narrow = true) => {
      for (const p of await audit(page)) found.push(`${where}: ${p}`);
      if (narrow) found.push(...(await reflow(page, where)));
    };
    await page.goto(`${BASE}/dashboard`);
    await expect(page.getByTestId("reminder")).toBeVisible();
    await check("overview");
    for (const [tab, ready] of [["calendar", "occasion-card"], ["recipients", "recipient-list"], ["memory", "memory-card"], ["history", "gift-entry"], ["wishlist", "wish-card"], ["bundles", "bundle-card"], ["preferences", "account-dashboard"], ["privacy", "storage-explainer"], ["account", "signed-in-email"]]) {
      await page.getByTestId(`tab-${tab}`).click();
      await expect(page.getByTestId(ready).first()).toBeVisible();
      await check(tab);
    }
    await page.getByTestId("storage-explainer").count();
    await page.getByTestId("tab-calendar").click();
    for (const view of ["month", "timeline", "past"]) {
      await page.getByTestId(`cal-tab-${view}`).click();
      await check(`calendar ${view}`);
    }
    await page.getByTestId("cal-tab-upcoming").click();
    await page.getByTestId("occasion-add").click();
    await expect(page.getByTestId("occasion-form")).toBeVisible();
    await check("occasion form dialog");
    await page.keyboard.press("Escape");
    await page.getByTestId("occasion-open").first().click();
    await expect(page.getByTestId("detail-history")).toBeVisible();
    await check("occasion detail dialog");
    await page.keyboard.press("Escape");
    await page.getByTestId("tab-bundles").click();
    await page.getByTestId("bundle-open-btn").click();
    await expect(page.getByTestId("bundle-open")).toBeVisible();
    await check("open bundle");
    expect(found).toEqual([]);
  });

  test("bundler, studio, discovery with a saved recipient, and the public pages", async ({ page }) => {
    test.setTimeout(180_000);
    const { occasion } = await seed(page);
    const found: string[] = [];
    const check = async (where: string) => {
      for (const p of await audit(page)) found.push(`${where}: ${p}`);
      found.push(...(await reflow(page, where)));
    };
    await page.goto(`${BASE}/bundler?plan=${occasion.id}`);
    await expect(page.getByTestId("bundler-planned")).toBeVisible();
    await page.getByTestId("bundler-build").click();
    await expect(page.getByTestId("bundle-result")).toBeVisible();
    await check("bundler");
    await page.goto(`${BASE}/studio`);
    await page.getByTestId("studio-generate").click();
    await expect(page.getByTestId("concept-card")).toBeVisible();
    await check("studio concept");
    await page.getByTestId("studio-tab-message").click();
    await page.getByTestId("message-generate").click();
    await expect(page.getByTestId("message-card")).toBeVisible();
    await check("studio message");
    await page.goto(`${BASE}/discover?plan=${occasion.id}`);
    await expect(page.getByTestId("plan-offer")).toBeVisible();
    await check("discover plan offer");
    await page.getByTestId("plan-budget").fill("3000");
    await page.getByTestId("plan-with-profile").click();
    await expect(page.getByTestId("plan-active")).toBeVisible();
    await settled(page);
    await page.getByTestId("plan-search").click();
    await settled(page);
    await closeReveal(page);
    await check("discover results");
    await page.context().clearCookies();
    for (const path of ["/", "/dashboard"]) {
      await page.goto(`${BASE}${path}`);
      await expect(page.locator("h1").first()).toBeVisible();
      await check(`signed out ${path}`);
    }
    await page.goto(`${BASE}/discover`);
    await say(page, "A birthday gift for my girlfriend who likes painting, budget ₹3,000");
    await settled(page);
    await closeReveal(page);
    await check("anonymous discover");
    expect(found).toEqual([]);
  });
});

test.describe("keyboard and focus", () => {
  test("the skip link comes first and every tab stop shows a focus ring", async ({ page }) => {
    await seed(page);
    await page.goto(`${BASE}/dashboard?tab=calendar`);
    await expect(page.getByTestId("occasion-card").first()).toBeVisible();
    await page.keyboard.press("Tab");
    await expect(page.getByRole("link", { name: "Skip to content" })).toBeFocused();
    const invisible: string[] = [];
    for (let i = 0; i < 40; i++) {
      await page.keyboard.press("Tab");
      const bad = await page.evaluate(() => {
        const el = document.activeElement as HTMLElement | null;
        if (!el || el === document.body) return null;
        const s = getComputedStyle(el);
        const ring = (s.outlineStyle !== "none" && parseFloat(s.outlineWidth) > 0) || s.boxShadow !== "none";
        const box = el.getBoundingClientRect();
        return ring && box.width > 0 ? null : `${el.tagName} ${el.textContent?.trim().slice(0, 30)}`;
      });
      if (bad) invisible.push(bad);
    }
    expect(invisible).toEqual([]);
  });

  test("a dialog opens from the keyboard, keeps focus inside, closes with Escape and returns focus", async ({ page }) => {
    await seed(page);
    await page.goto(`${BASE}/dashboard?tab=calendar`);
    const opener = page.getByTestId("occasion-add");
    await opener.focus();
    await page.keyboard.press("Enter");
    const dialog = page.getByRole("dialog", { name: "Add occasion" });
    await expect(dialog).toBeVisible();
    await expect(dialog).toHaveAttribute("aria-modal", "true");
    for (let i = 0; i < 30; i++) {
      await page.keyboard.press(i % 7 === 6 ? "Shift+Tab" : "Tab");
      expect(await page.evaluate(() => !!document.activeElement?.closest('[role="dialog"]'))).toBe(true);
    }
    // typing is never interrupted by focus jumping back to the first control
    await page.getByTestId("occasion-title").focus();
    await page.keyboard.type("Typed without interruption");
    await expect(page.getByTestId("occasion-title")).toHaveValue("Typed without interruption");
    await page.keyboard.press("Escape");
    await expect(dialog).toHaveCount(0);
    await expect(opener).toBeFocused();
  });

  test("tabs follow the arrow keys; Studio text survives switching", async ({ page }) => {
    await page.goto(`${BASE}/studio`);
    const concept = page.getByRole("tab", { name: "Gift concepts" });
    const message = page.getByRole("tab", { name: "Messages" });
    await page.getByTestId("studio-name").fill("Asha");
    await concept.focus();
    await page.keyboard.press("ArrowRight");
    await expect(message).toBeFocused();
    await expect(message).toHaveAttribute("aria-selected", "true");
    await expect(concept).toHaveAttribute("tabindex", "-1");
    await expect(page.getByRole("tabpanel")).toHaveAttribute("aria-labelledby", "studio-tab-message");
    await page.keyboard.press("ArrowRight");
    await expect(concept).toBeFocused(); // wraps
    await page.keyboard.press("End");
    await expect(message).toBeFocused();
    await page.keyboard.press("Home");
    await expect(page.getByTestId("studio-name")).toHaveValue("Asha");
  });

  test("Studio component editing and Bundler budget fields explain themselves", async ({ page }) => {
    await page.goto(`${BASE}/studio`);
    await page.getByTestId("studio-generate").click();
    const parts = page.getByTestId("concept-component");
    await expect(parts.first()).toBeVisible(); // the concept has arrived before anything is counted
    const count = await parts.count();
    expect(count).toBeGreaterThan(1);
    await expect(parts.first()).toHaveAccessibleName(/Component 1 name, suggested ₹/);
    await expect(parts.first()).toHaveAccessibleDescription(/rename or remove any component/);
    await page.getByRole("button", { name: /^Remove component 1:/ }).focus();
    await page.keyboard.press("Enter");
    await expect(parts).toHaveCount(count - 1);
    await expect(page.getByTestId("studio-status")).toContainText("Removed");
    await expect(page.getByRole("heading", { name: "Suggested budget" })).toBeFocused();

    await page.goto(`${BASE}/bundler`);
    const budget = page.getByTestId("bundler-budget");
    await budget.fill("abc");
    await expect(budget).toHaveAttribute("aria-invalid", "true");
    await expect(budget).toHaveAccessibleDescription(/at least 50/i);
    await page.getByTestId("bundler-size").focus();
    await page.getByTestId("bundler-build").press("Enter");
    await expect(budget).toBeFocused();
    await expect(page.locator('p[role="alert"]')).toContainText("at least ₹50");
    await budget.fill("2000");
    await page.getByTestId("bundler-interests").fill("tea, reading");
    await budget.press("Enter");
    await expect(page.getByTestId("bundle-item").first()).toBeVisible();
    await expect(page.getByRole("heading", { name: "Your bundle" })).toBeFocused();
    const price = page.getByTestId("bundle-item-price").first();
    await expect(price).toHaveAccessibleName(/Price you found \(₹\) for .+/);
    await price.fill("12x");
    await expect(price).toHaveAccessibleDescription(/last valid amount/);
  });

  test("success messages land in a polite region that was already there", async ({ page }) => {
    await seed(page);
    await page.goto(`${BASE}/dashboard?tab=calendar`);
    await expect(page.getByTestId("occasion-card").first()).toBeVisible();
    const regions = await page.getByTestId("calendar-section").locator('[aria-live="polite"][aria-atomic="true"]').count();
    expect(regions).toBeGreaterThan(0);
    await page.getByTestId("occasion-handled").first().click();
    await expect(page.locator('[aria-live="polite"] [data-testid="calendar-status"]')).toContainText("handled");
  });

  test("reduced motion: transitions finish at once", async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.goto(`${BASE}/studio`);
    const slowest = await page.evaluate(() => Math.max(0, ...[...document.querySelectorAll("body *")].flatMap((e) => {
      const s = getComputedStyle(e);
      return [...s.transitionDuration.split(","), ...(s.animationName === "none" ? [] : s.animationDuration.split(","))].map((d) => parseFloat(d));
    })));
    expect(slowest).toBeLessThanOrEqual(0.001);
  });
});
