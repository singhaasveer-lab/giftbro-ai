import { expect, test, type Page } from "@playwright/test";
import { addDays, todayLocal } from "../lib/calendar";
import { audit, reflow } from "./a11y-audit";
import { api, closeReveal, makeMum, settled, signUp } from "./account-helpers";
import { say } from "./helpers";
import { webUrl } from "./stacks";

// Accessibility of editing states, recipient selection and discovery: dialogs, inline forms, memory proposals; where focus goes after something
// disappears; enlarged text; forced colours. Automated only: no screen reader or person has tested these (docs/ACCESSIBILITY_MANUAL_CHECKLIST.md).
const BASE = webUrl("accounts");

async function seed(page: Page) {
  const { csrf } = await signUp(page);
  const m = await makeMum(page, csrf, { birthday_month_day: "03-14" });
  await api(page, csrf, "PUT", "account/consents", { kind: "reminders", granted: true });
  await api(page, csrf, "POST", "occasions", { title: "Dinner", recipient_id: m.id, date: addDays(todayLocal(), 4), remind_days: [7] });
  for (const title of ["Silk scarf", "Leather journal"]) await api(page, csrf, "POST", "gifts", { recipient_id: m.id, title, status: "planned" });
  for (const title of ["Embroidered shawl", "Tea chest"]) await api(page, csrf, "POST", "wishlist", { item_type: "manual", title, recipient_id: m.id });
  await api(page, csrf, "POST", "bundles", { name: "Birthday set", budget_minor: 300000, recipient_id: m.id, items: [{ kind: "idea", title: "Tea sampler", allocation_minor: 200000 }, { kind: "idea", title: "Journal", allocation_minor: 100000 }] });
  return { csrf, mum: m };
}
const tab = (page: Page, id: string) => page.goto(`${BASE}/dashboard?tab=${id}`);
/** Focus must be on a real element, never dropped to the page body (which sends keyboard and screen-reader users to the top). */
const focused = (page: Page) => page.evaluate(() => (document.activeElement && document.activeElement !== document.body ? `${document.activeElement.tagName} ${document.activeElement.textContent?.trim().slice(0, 40)}` : "BODY"));
const keepsFocus = (page: Page, after: string) => expect.poll(() => focused(page), { message: `focus after ${after}` }).not.toBe("BODY");

test.describe("audits of editing states", () => {
  test("recipient editing, gift and wishlist dialogs", async ({ page }) => {
    test.setTimeout(180_000);
    await seed(page);
    const found: string[] = [];
    const check = async (where: string) => {
      for (const p of await audit(page)) found.push(`${where}: ${p}`);
      found.push(...(await reflow(page, where)));
    };
    await tab(page, "recipients");
    await page.getByRole("button", { name: "Edit Mum" }).click();
    await expect(page.getByTestId("memories")).toBeVisible();
    await check("recipient editor");
    await page.getByTestId("memory-dashboard-edit").first().click();
    await check("memory inline edit");
    await tab(page, "recipients");
    await page.getByTestId("add-recipient").click();
    await check("new recipient");
    await tab(page, "history");
    await page.getByTestId("gift-add").click();
    await expect(page.getByTestId("gift-form")).toBeVisible();
    await check("gift dialog");
    await tab(page, "wishlist");
    await page.getByTestId("wish-add").click();
    await check("wishlist add dialog");
    await page.keyboard.press("Escape");
    await page.getByTestId("wish-move").first().click();
    await check("move to history dialog");
    await page.keyboard.press("Escape");
    await page.getByTestId("wish-remove").first().click();
    await check("delete confirmation");
    expect(found).toEqual([]);
  });

  test("recipient selection, saved profile, memory proposals and ideas in discovery", async ({ page }) => {
    test.setTimeout(180_000);
    await seed(page);
    const found: string[] = [];
    const check = async (where: string) => {
      for (const p of await audit(page)) found.push(`${where}: ${p}`);
      found.push(...(await reflow(page, where)));
    };
    await page.goto(`${BASE}/discover`);
    await page.waitForSelector("text=Who is the gift for?");
    await expect(page.getByTestId("recipient-chip").first()).toBeVisible();
    await check("recipient selection");
    await page.getByTestId("recipient-chip").filter({ hasText: "Mum" }).click();
    await expect(page.getByTestId("profile-preview")).toBeVisible();
    await check("profile preview");
    await page.getByTestId("profile-use").click();
    await expect(page.getByTestId("profile-active")).toBeVisible();
    await settled(page);
    await say(page, "A birthday gift, budget ₹3,000. She doesn't like strong fragrances and she prefers handmade gifts.");
    await settled(page);
    await closeReveal(page);
    await expect(page.getByTestId("memory-prompt")).toBeVisible();
    await check("memory proposals and ideas");
    await page.getByTestId("memory-edit").first().click();
    await check("memory proposal editing");
    expect(found).toEqual([]);
  });
});

test.describe("focus is never lost", () => {
  test("recipients: opening, cancelling, saving, forgetting", async ({ page }) => {
    await seed(page);
    await tab(page, "recipients");
    await page.getByRole("button", { name: "Edit Mum" }).press("Enter");
    await expect(page.getByRole("heading", { name: "Edit Mum" })).toBeFocused();
    await page.getByRole("button", { name: /^Forget: / }).first().press("Enter");
    await keepsFocus(page, "forgetting a memory");
    await page.getByRole("button", { name: "Cancel" }).first().press("Enter");
    await expect(page.getByRole("heading", { name: "Recipients" })).toBeFocused();
    await page.getByTestId("add-recipient").press("Enter");
    await expect(page.getByRole("heading", { name: "New recipient" })).toBeFocused();
  });

  test("history, wishlist and bundles after an item changes or disappears", async ({ page }) => {
    await seed(page);
    await tab(page, "history");
    await page.getByRole("button", { name: "Mark Silk scarf as given" }).press("Enter");
    await expect(page.getByTestId("history-status")).toContainText("given");
    await keepsFocus(page, "marking a gift given");
    await tab(page, "wishlist");
    await page.getByTestId("wish-card").filter({ hasText: "Tea chest" }).getByTestId("wish-move").press("Enter");
    await page.getByTestId("move-save").press("Enter");
    await expect(page.getByTestId("wishlist-status")).toContainText("Moved");
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await keepsFocus(page, "moving a wishlist item to history");
    await tab(page, "bundles");
    await page.getByTestId("bundle-open-btn").press("Enter");
    await expect(page.getByRole("heading", { name: "Birthday set" })).toBeFocused();
    await page.getByRole("button", { name: "Remove Tea sampler from the bundle" }).press("Enter");
    await keepsFocus(page, "removing a gift from a bundle");
    await page.getByRole("button", { name: "Back to all bundles" }).press("Enter");
    await expect(page.getByRole("heading", { name: "Gift bundles" })).toBeFocused();
  });

  test("bundler replacement, discovery idea actions and the plan offer", async ({ page }) => {
    const { csrf, mum } = await seed(page);
    await page.goto(`${BASE}/bundler`);
    await page.getByTestId("bundler-interests").fill("gardening, reading, tea");
    await page.getByTestId("bundler-build").press("Enter");
    await page.getByTestId("bundle-item-replace").nth(1).press("Enter");
    await expect(page.getByTestId("bundler-status")).toContainText("Replaced gift 2");
    await expect(page.getByTestId("bundle-item-title").nth(1)).toBeFocused();

    const o = (await api(page, csrf, "GET", "occasions")) as { occasions: { id: string }[] };
    await page.goto(`${BASE}/discover?plan=${o.occasions[0].id}`);
    await page.getByTestId("plan-budget").fill("3000");
    await page.getByTestId("plan-with-profile").press("Enter");
    await expect(page.getByTestId("plan-active")).toBeVisible();
    await keepsFocus(page, "starting a plan");
    await page.getByTestId("plan-search").press("Enter");
    await settled(page);
    await closeReveal(page);
    const card = page.getByTestId("idea-card").first();
    const title = (await card.getByRole("heading", { level: 3 }).innerText()).trim();
    await card.getByRole("button", { name: `Save ${title} to your wishlist` }).press("Enter");
    await expect(page.getByTestId("idea-status")).toContainText("Saved");
    await keepsFocus(page, "saving an idea");
    await api(page, csrf, "POST", "gifts", { recipient_id: mum.id, title, status: "given" });
    await page.reload();
    await page.getByTestId("repeat-note").first().getByRole("button").press("Enter");
    await expect(page.getByTestId("repeat-note")).toHaveCount(0);
    await keepsFocus(page, "dismissing a repeat note");
  });

  test("a dialog makes the page behind it inert, and still returns focus if its opener has gone", async ({ page }) => {
    await seed(page);
    await tab(page, "calendar");
    await page.getByTestId("use-birthday").press("Enter"); // this button disappears as the dialog opens
    await expect(page.getByRole("dialog")).toBeVisible();
    await expect.poll(() => page.evaluate(() => [...document.body.children].filter((e) => !e.querySelector('[role="dialog"]') && !["SCRIPT", "NEXT-ROUTE-ANNOUNCER"].includes(e.tagName)).every((e) => e.hasAttribute("inert")))).toBe(true);
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toHaveCount(0);
    expect(await page.evaluate(() => document.querySelectorAll("[inert]").length)).toBe(0);
    await keepsFocus(page, "closing a dialog whose opener was removed");
  });
});

test.describe("enlarged text and forced colours", () => {
  test("text at 200% causes no sideways scrolling and clips nothing", async ({ page }) => {
    test.setTimeout(180_000);
    await seed(page);
    const found: string[] = [];
    const enlarged = async (where: string) => {
      await page.addStyleTag({ content: "html { font-size: 200% !important; }" }).catch(() => undefined);
      await page.evaluate(() => (document.documentElement.style.fontSize = "200%"));
      await page.waitForTimeout(400);
      const problems = await page.evaluate(() => {
        const out: string[] = [];
        if (document.documentElement.scrollWidth - window.innerWidth > 1) {
          const wide = [...document.querySelectorAll("body *")].filter((e) => e.getBoundingClientRect().right > window.innerWidth + 1 && !e.closest('[aria-hidden="true"]'));
          out.push(`sideways scrolling by ${document.documentElement.scrollWidth - window.innerWidth}px: ${wide.slice(0, 3).map((e) => `${e.tagName}.${String(e.getAttribute("class")).slice(0, 60)} "${e.textContent?.trim().slice(0, 20)}"`).join(" | ")}`);
        }
        for (const el of document.querySelectorAll("main *, header *, [role=dialog] *")) {
          if (el.closest('[aria-hidden="true"], [hidden], .sr-only, select')) continue;
          const s = getComputedStyle(el);
          const hasText = [...el.childNodes].some((n) => n.nodeType === 3 && (n.textContent ?? "").trim());
          const r = el.getBoundingClientRect();
          if (!hasText || r.width < 2) continue;
          if ((s.overflowX === "hidden" && el.scrollWidth > el.clientWidth + 1) || (s.overflowY === "hidden" && el.scrollHeight > el.clientHeight + 1)) out.push(`clipped: ${el.tagName} "${el.textContent?.trim().slice(0, 30)}"`);
          if (r.right > window.innerWidth + 1 && !el.closest(".overflow-x-auto")) out.push(`off screen: ${el.tagName} "${el.textContent?.trim().slice(0, 30)}"`);
        }
        return [...new Set(out)];
      });
      for (const p of problems) found.push(`${where}: ${p}`);
    };
    for (const width of [1280, 640]) {
      await page.setViewportSize({ width, height: 800 });
      for (const id of ["overview", "calendar", "memory", "history", "wishlist", "bundles", "privacy", "recipients"]) {
        await tab(page, id);
        await expect(page.getByTestId("account-dashboard")).toBeVisible();
        await enlarged(`${id} @${width}`);
      }
      for (const path of ["/bundler", "/studio", "/discover"]) {
        await page.goto(`${BASE}${path}`);
        await expect(page.locator("h1")).toBeVisible();
        await enlarged(`${path} @${width}`);
      }
    }
    expect(found).toEqual([]);
  });

  test("forced colours: selection, buttons, fields and focus stay visible without background colour", async ({ page }) => {
    await seed(page);
    await page.emulateMedia({ forcedColors: "active" });
    await tab(page, "calendar");
    const outline = (selector: string) => page.locator(selector).first().evaluate((el) => {
      const s = getComputedStyle(el);
      return { outline: s.outlineStyle !== "none" ? parseFloat(s.outlineWidth) : 0, border: s.borderTopStyle !== "none" ? parseFloat(s.borderTopWidth) : 0 };
    });
    expect((await outline('nav[aria-label="Account sections"] [aria-current="page"]')).outline).toBeGreaterThanOrEqual(2);
    expect((await outline('nav[aria-label="Account sections"] button:not([aria-current])')).outline).toBe(0);
    expect((await outline('[role="tab"][aria-selected="true"]')).outline).toBeGreaterThanOrEqual(2);
    expect((await outline('[role="tab"][aria-selected="false"]')).outline).toBe(0);
    expect((await outline('[data-testid="occasion-add"]')).border).toBeGreaterThanOrEqual(1);
    await page.getByTestId("cal-tab-month").click();
    expect((await outline('[role="gridcell"][aria-selected="true"] button')).outline).toBeGreaterThanOrEqual(2);
    await page.getByTestId("occasion-add").focus();
    await page.keyboard.press("Tab");
    await page.keyboard.press("Shift+Tab");
    expect((await outline('[data-testid="occasion-add"]')).outline).toBeGreaterThanOrEqual(2);
    await page.getByTestId("occasion-add").click();
    expect((await outline('[data-testid="occasion-title"]')).border).toBeGreaterThanOrEqual(1);
    expect((await outline('[role="dialog"]')).border).toBeGreaterThanOrEqual(1);
  });
});
