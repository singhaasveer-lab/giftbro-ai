import { expect, test, type Page } from "@playwright/test";
import { addDays, todayLocal } from "../lib/calendar";
import { audit, reflow } from "./a11y-audit";
import { api, closeReveal, makeMum, settled, signUp } from "./account-helpers";
import { DIALOG, say, waitSettled } from "./helpers";
import { webUrl } from "./stacks";

// The vintage pull-cord theme switch and the site-wide light and dark themes.
const BASE = webUrl("accounts");
const cord = (page: Page) => page.getByTestId("theme-cord");
const menuButton = (page: Page) => page.getByTestId("theme-menu-button");
const menu = (page: Page) => page.getByTestId("theme-menu");
const option = (page: Page, v: "light" | "dark" | "system") => page.getByTestId(`theme-option-${v}`);
const theme = (page: Page) => page.evaluate(() => document.documentElement.dataset.theme);
const stored = (page: Page) => page.evaluate(() => localStorage.getItem("giftbro-theme"));
const canvas = (page: Page) => page.evaluate(() => getComputedStyle(document.body).backgroundColor);
const lit = (page: Page) => page.locator(".gb-bulb-lit");
const LIGHT_CANVAS = "rgb(242, 235, 221)"; // the approved warm cream, unchanged
const DARK_CANVAS = "rgb(23, 18, 26)";

async function open(page: Page, scheme: "light" | "dark" = "light", path = "/") {
  await page.emulateMedia({ colorScheme: scheme });
  await page.goto(`${BASE}${path}`);
  await expect(cord(page)).toHaveAttribute("aria-pressed", /true|false/); // the page has taken over
}
/** Console errors, uncaught errors and CSP violations (a hydration mismatch shows up here). */
function watch(page: Page) {
  const problems: string[] = [];
  page.on("pageerror", (e) => problems.push(`pageerror: ${e.message}`));
  page.on("console", (m) => {
    const text = m.text();
    if ((m.type() === "error" && !/Failed to load resource/.test(text)) || /hydrat|Content Security Policy/i.test(text)) problems.push(`console: ${text.slice(0, 200)}`);
  });
  return problems;
}

test.describe("the pull-cord switch", () => {
  test("pulling the cord switches between light and dark, and the bulb shows it", async ({ page }) => {
    await open(page, "light");
    expect([await theme(page), await canvas(page), await stored(page)]).toEqual(["light", LIGHT_CANVAS, null]); // nothing is stored until a choice is made
    await expect(cord(page)).toHaveAttribute("aria-pressed", "false");
    await expect(lit(page)).toHaveCSS("opacity", "0");
    await expect(page.getByTestId("theme-bulb")).not.toHaveCSS("filter", /255, 205, 105/);

    await cord(page).click();
    await expect(cord(page)).toHaveAttribute("aria-pressed", "true");
    expect([await theme(page), await stored(page)]).toEqual(["dark", "dark"]);
    await expect.poll(() => canvas(page)).toBe(DARK_CANVAS);
    await expect(lit(page)).toHaveCSS("opacity", "1");
    await expect(page.getByTestId("theme-bulb")).toHaveCSS("filter", /255, 205, 105/); // the warm glow
    await expect(page.getByTestId("theme-status")).toHaveText("Dark mode on.");
    await expect(menuButton(page)).toHaveAccessibleName("Theme: Dark Mode"); // not told by the glow alone

    await cord(page).click();
    await expect(lit(page)).toHaveCSS("opacity", "0");
    await expect.poll(() => canvas(page)).toBe(LIGHT_CANVAS);
    expect(await stored(page)).toBe("light");
    await expect(page.getByTestId("theme-status")).toHaveText("Light mode on.");
    await expect(menu(page)).toHaveCount(0); // the cord never opens the menu
  });

  test("Enter, Space, tap and a short drag each pull exactly once", async ({ page, browser }) => {
    await open(page, "light");
    await cord(page).focus();
    await expect(cord(page)).toHaveCSS("outline-style", "solid"); // a visible focus ring
    await page.keyboard.press("Enter");
    expect(await theme(page)).toBe("dark");
    await page.keyboard.press("Space");
    expect(await theme(page)).toBe("light");
    const box = (await cord(page).boundingBox())!;
    for (const dy of [30, 90]) { // released inside the control, then well below it
      const before = await theme(page);
      await page.mouse.move(box.x + box.width / 2, box.y + box.height - 14);
      await page.mouse.down();
      await page.mouse.move(box.x + box.width / 2, box.y + box.height - 14 + dy, { steps: 5 });
      await page.mouse.up();
      expect(await theme(page)).not.toBe(before);
    }
    expect(await theme(page)).toBe("light");
    const phone = await browser.newContext({ viewport: { width: 360, height: 740 }, hasTouch: true, isMobile: true, colorScheme: "light" });
    const p = await phone.newPage();
    await p.goto(BASE);
    await expect(cord(p)).toHaveAttribute("aria-pressed", "false");
    await cord(p).tap();
    expect(await theme(p)).toBe("dark");
    await phone.close();
  });

  test("the chain tugs and settles; with reduced motion it stays still and the colours change at once", async ({ page }) => {
    await open(page, "light");
    // the tug itself (a script animation); CSS colour transitions on the same element are not movement
    const running = () => page.getByTestId("theme-chain").evaluate((e) => e.getAnimations().filter((a) => !(a instanceof CSSTransition) && !(a instanceof CSSAnimation)).length);
    await cord(page).click();
    expect(await running()).toBe(1);
    await expect.poll(running).toBe(0); // it comes back to rest
    await expect(page.getByTestId("theme-chain")).toHaveCSS("transform", /none|matrix\(1, 0, 0, 1, 0, 0\)/);

    await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
    await cord(page).click();
    expect(await running()).toBe(0);
    await expect(lit(page)).toHaveCSS("transition-duration", /^(1e-05s|0\.00001s)/);
    expect(await canvas(page)).toBe(LIGHT_CANVAS);
  });
});

test.describe("system mode and persistence", () => {
  test("with no choice the device decides, live; a pull then picks the opposite explicitly", async ({ page }) => {
    await open(page, "dark");
    expect([await theme(page), await stored(page)]).toEqual(["dark", null]);
    await expect(menuButton(page)).toHaveAccessibleName("Theme: System (Auto)");
    await expect(lit(page)).toHaveCSS("opacity", "1");
    await page.emulateMedia({ colorScheme: "light" });
    await expect.poll(() => theme(page)).toBe("light");
    await expect(cord(page)).toHaveAttribute("aria-pressed", "false");
    await page.emulateMedia({ colorScheme: "dark" });
    await expect.poll(() => theme(page)).toBe("dark");

    await cord(page).click(); // system showing dark -> explicit light
    expect([await theme(page), await stored(page)]).toEqual(["light", "light"]);
    await page.emulateMedia({ colorScheme: "light" });
    await page.emulateMedia({ colorScheme: "dark" });
    expect(await theme(page)).toBe("light"); // an explicit choice ignores the device

    await menuButton(page).click();
    await option(page, "system").click();
    await expect.poll(() => theme(page)).toBe("dark");
    expect(await stored(page)).toBe("system");
    await expect(page.getByTestId("theme-status")).toHaveText("Theme follows your device. Dark mode on.");
  });

  test("the choice survives reloads and navigation, applies before the app's scripts run, and stores nothing else", async ({ page }) => {
    await open(page, "light");
    await cord(page).click();
    await page.reload();
    await expect(cord(page)).toHaveAttribute("aria-pressed", "true");
    await page.goto(`${BASE}/studio`);
    expect(await theme(page)).toBe("dark");
    expect(await page.evaluate(() => Object.entries(localStorage).filter(([k]) => k.includes("theme")))).toEqual([["giftbro-theme", "dark"]]);
    expect(await page.evaluate(() => sessionStorage.length)).toBe(0);
    // no flash: with every application script blocked, the saved theme is still applied by the inline script in <head>
    await page.route("**/_next/static/**/*.js", (r) => r.abort());
    await page.goto(`${BASE}/`, { waitUntil: "domcontentloaded" });
    expect([await theme(page), await canvas(page)]).toEqual(["dark", DARK_CANVAS]);
  });

  test("blocked or nonsense storage falls back to the device and still works", async ({ page }) => {
    await page.addInitScript(() => localStorage.setItem("giftbro-theme", "<script>"));
    await open(page, "dark");
    expect(await theme(page)).toBe("dark");
    await page.addInitScript(() => Object.defineProperty(window, "localStorage", { get: () => { throw new Error("blocked"); } }));
    const problems = watch(page);
    await open(page, "light", "/studio");
    await cord(page).click();
    expect(await theme(page)).toBe("dark");
    expect(problems.filter((p) => /theme|hydrat/i.test(p))).toEqual([]);
  });
});

test.describe("the theme menu", () => {
  test("three options with the current one marked; selection applies and closes; Escape and outside clicks close it", async ({ page }) => {
    await open(page, "light");
    await expect(menuButton(page)).toHaveAttribute("aria-haspopup", "menu");
    await menuButton(page).click();
    await expect(menuButton(page)).toHaveAttribute("aria-expanded", "true");
    await expect(menu(page).getByRole("menuitemradio")).toHaveText(["Dark Mode", "Light Mode", "System (Auto)"]);
    await expect(menu(page).locator("svg")).toHaveCount(4); // an icon for each, and the tick
    await expect(option(page, "system")).toHaveAttribute("aria-checked", "true");
    expect(await theme(page)).toBe("light"); // opening changes nothing
    await option(page, "dark").click();
    await expect(menu(page)).toHaveCount(0);
    await expect(menuButton(page)).toBeFocused();
    expect(await theme(page)).toBe("dark");
    await menuButton(page).click();
    await expect(option(page, "dark")).toHaveAttribute("aria-checked", "true");
    await page.keyboard.press("Escape");
    await expect(menu(page)).toHaveCount(0);
    await expect(menuButton(page)).toBeFocused();
    await menuButton(page).click();
    await page.mouse.click(300, 400);
    await expect(menu(page)).toHaveCount(0);
    // the menu and the cord are independent: pulling while the menu is open closes it and switches once
    await menuButton(page).click();
    await cord(page).click();
    await expect(menu(page)).toHaveCount(0);
    expect(await theme(page)).toBe("light");
  });

  test("works from the keyboard alone", async ({ page }) => {
    await open(page, "light");
    await menuButton(page).focus();
    await page.keyboard.press("Enter");
    await expect(option(page, "system")).toBeFocused();
    await page.keyboard.press("ArrowDown");
    await expect(option(page, "dark")).toBeFocused(); // wraps
    await page.keyboard.press("End");
    await expect(option(page, "system")).toBeFocused();
    await page.keyboard.press("Home");
    await page.keyboard.press("Enter");
    expect(await theme(page)).toBe("dark");
    await expect(menuButton(page)).toBeFocused();
    await page.keyboard.press("ArrowDown");
    await expect(option(page, "dark")).toBeFocused();
    await page.keyboard.press("ArrowDown");
    await page.keyboard.press("Space");
    expect(await theme(page)).toBe("light");
    await page.keyboard.press("Enter");
    await page.keyboard.press("Tab");
    await expect(menu(page)).toHaveCount(0);
    await expect(cord(page)).toBeFocused();
  });
});

test.describe("layout", () => {
  test("the cord hangs from the top of the header at every width without covering navigation or scrolling sideways", async ({ page }) => {
    await open(page, "light");
    for (const width of [320, 390, 768, 900, 1280, 1920]) {
      await page.setViewportSize({ width, height: 800 });
      const m = await page.evaluate(() => {
        const box = (s: string) => document.querySelector(s)!.getBoundingClientRect();
        const c = box('[data-testid="theme-cord"]'), header = box("header"), bulb = box('[data-testid="theme-bulb"]'), chain = box(".gb-cord-chain");
        const others = [...document.querySelectorAll('header a, nav[aria-label="Primary"] a')].map((a) => a.getBoundingClientRect()).filter((r) => r.width > 0);
        const hits = others.filter((r) => [c, box('[data-testid="theme-menu-button"]')].some((t) => r.left < t.right - 0.5 && r.right > t.left + 0.5 && r.top < t.bottom - 0.5 && r.bottom > t.top + 0.5)).length;
        return { over: document.documentElement.scrollWidth - innerWidth, hits, cw: c.width, ch: c.height, bw: bulb.width, bh: bulb.height, top: chain.top - header.top, bottom: header.bottom - bulb.bottom,
          centred: Math.abs((bulb.left + bulb.width / 2) - (chain.left + chain.width / 2)) };
      });
      expect(m.over, `sideways at ${width}`).toBeLessThanOrEqual(1);
      expect(m.hits, `overlap at ${width}`).toBe(0);
      expect(m.cw).toBeGreaterThanOrEqual(44); // easy to tap
      expect(m.ch).toBeGreaterThanOrEqual(44);
      expect([Math.round(m.bw), Math.round(m.bh)]).toEqual([18, 29]); // a tiny bulb
      expect(Math.abs(m.top), `top at ${width}`).toBeLessThanOrEqual(1); // it emerges from the very top edge
      expect(m.bottom).toBeGreaterThanOrEqual(0); // and stays within the header
      expect(m.centred).toBeLessThanOrEqual(1);
      await menuButton(page).click();
      const box = (await menu(page).boundingBox())!;
      expect(box.x, `menu off screen at ${width}`).toBeGreaterThanOrEqual(0);
      expect(box.x + box.width).toBeLessThanOrEqual(width);
      await page.keyboard.press("Escape");
    }
  });
});

test.describe("both themes across the site", () => {
  for (const scheme of ["dark", "light"] as const) {
    test(`public pages, discovery and the gift reveal are legible in ${scheme} mode, with no hydration or script errors`, async ({ page }) => {
      test.setTimeout(180_000);
      const problems = watch(page);
      const found: string[] = [];
      const check = async (where: string) => {
        expect(await theme(page)).toBe(scheme);
        for (const p of await audit(page)) found.push(`${where}: ${p}`);
      };
      for (const path of ["/", "/discover", "/bundler", "/studio", "/dashboard", "/reset-password", "/discover/legacy", "/chat"]) {
        await open(page, scheme, path);
        if (path === "/chat") {
          // an old, unlinked preview page that has no level-1 heading: its colours are still checked
          await expect(page.locator("main")).toBeVisible();
          for (const p of await audit(page)) if (!p.startsWith("expected one h1") && !p.startsWith("heading level")) found.push(`${path}: ${p}`);
          continue;
        }
        await expect(page.locator("h1").first()).toBeVisible();
        await check(path);
      }
      await page.goto(`${BASE}/discover`);
      await say(page, "A birthday gift for my girlfriend who likes painting, budget ₹3,000");
      await expect(page.locator(DIALOG)).toBeVisible({ timeout: 30_000 });
      await waitSettled(page);
      await check("gift reveal");
      await page.keyboard.press("Escape");
      await settled(page);
      await check("discovery results");
      await page.goto(`${BASE}/bundler`);
      await page.getByTestId("bundler-interests").fill("tea, reading");
      await page.getByTestId("bundler-build").click();
      await expect(page.getByTestId("bundle-result")).toBeVisible();
      await check("bundler result");
      await page.goto(`${BASE}/studio`);
      await page.getByTestId("studio-generate").click();
      await expect(page.getByTestId("concept-card")).toBeVisible();
      await check("studio concept");
      await menuButton(page).click();
      await check("theme menu");
      found.push(...(await reflow(page, "studio with menu")));
      expect(found).toEqual([]);
      expect(problems).toEqual([]);
    });

    test(`the signed-in screens, forms, cards and dialogs are legible in ${scheme} mode`, async ({ page }) => {
      test.setTimeout(180_000);
      const problems = watch(page);
      await page.emulateMedia({ colorScheme: scheme });
      const { csrf } = await signUp(page);
      const m = await makeMum(page, csrf, { birthday_month_day: "03-14" });
      await api(page, csrf, "PUT", "account/consents", { kind: "reminders", granted: true });
      await api(page, csrf, "POST", "occasions", { title: "Dinner", recipient_id: m.id, date: addDays(todayLocal(), 4), remind_days: [7] });
      await api(page, csrf, "POST", "gifts", { recipient_id: m.id, title: "Silk scarf", status: "given", amount_minor: 150000, note: "Loved" });
      await api(page, csrf, "POST", "wishlist", { item_type: "manual", title: "Shawl", recipient_id: m.id });
      await api(page, csrf, "POST", "bundles", { name: "Set", budget_minor: 100000, recipient_id: m.id, items: [{ title: "Tea", allocation_minor: 200000 }] });
      const found: string[] = [];
      const check = async (where: string) => {
        expect(await theme(page)).toBe(scheme);
        for (const p of await audit(page)) found.push(`${where}: ${p}`);
      };
      for (const [tab, ready] of [["overview", "reminder"], ["recipients", "recipient-list"], ["memory", "memory-card"], ["history", "gift-entry"], ["wishlist", "wish-card"], ["bundles", "bundle-card"], ["calendar", "occasion-card"], ["preferences", "account-dashboard"], ["privacy", "storage-explainer"], ["account", "signed-in-email"], ["saved", "account-dashboard"]]) {
        await page.goto(`${BASE}/dashboard?tab=${tab}`);
        await expect(page.getByTestId(ready).first()).toBeVisible();
        if (tab === "privacy") await page.getByTestId("storage-explainer").locator("summary").click();
        await check(tab);
      }
      await page.goto(`${BASE}/dashboard?tab=calendar`);
      await page.getByTestId("cal-tab-month").click();
      await check("month grid");
      await page.getByTestId("occasion-add").click();
      await page.getByTestId("occasion-save").click(); // with its error messages showing
      await check("occasion form with errors");
      await page.keyboard.press("Escape");
      await page.goto(`${BASE}/dashboard?tab=bundles`);
      await page.getByTestId("bundle-open-btn").click();
      await check("open bundle, over budget");
      await page.goto(`${BASE}/dashboard?tab=history`);
      await page.getByTestId("gift-add").click();
      await check("gift dialog");
      await page.keyboard.press("Escape");
      await page.goto(`${BASE}/dashboard?tab=recipients`);
      await page.getByTestId("recipient-delete").click();
      await expect(page.getByTestId("delete-counts")).toBeVisible();
      await check("delete dialog");
      await page.keyboard.press("Escape");
      await page.getByRole("button", { name: "Edit Mum" }).click();
      await check("recipient editor");
      await page.goto(`${BASE}/discover`);
      await page.getByTestId("recipient-chip").click();
      await expect(page.getByTestId("profile-preview")).toBeVisible();
      await check("profile preview");
      await page.getByTestId("profile-use").click();
      await settled(page);
      await say(page, "A birthday gift, budget ₹3,000. She prefers handmade gifts.");
      await settled(page);
      await closeReveal(page);
      await check("memory proposals and ideas");
      expect(found).toEqual([]);
      expect(problems).toEqual([]);
    });
  }
});
