import { expect, test, type Page } from "@playwright/test";
import { DIALOG, MESSAGE, accessibleNodes, inertCount, openReveal, pageRankCount, waitSettled } from "./helpers";
import { webUrl } from "./stacks";

const BASE = webUrl("normal");
const dialog = (page: Page) => page.getByRole("dialog", { name: "Your gift recommendations" });
const activeLabel = (page: Page) => page.evaluate(() => (document.activeElement?.getAttribute("aria-label") || document.activeElement?.textContent || "").trim().slice(0, 40));

// These tests drive the ACTUAL recommendation dialog in the real Discover flow (the development mock retailer supplies TEST
// data), plus the labelled demo page for the case where nothing opened the dialog.
test.describe("recommendation dialog (real Discover flow)", () => {
  test("semantics: role, accessible name, description, announcements", async ({ page }) => {
    await openReveal(page, BASE);
    const d = dialog(page);
    await expect(d).toHaveAttribute("aria-modal", "true");
    await expect(d).toHaveAccessibleDescription(/Press Escape to close this dialog/);
    const live = page.getByTestId("reveal-announcement");
    await expect(live).toHaveAttribute("aria-live", "polite");
    await expect(live).toHaveText("Preparing your recommendations.");
    await waitSettled(page);
    await expect(live).toHaveText(/^Your \d+ gift recommendations? (is|are) ready\. Press Explore my gifts to continue, or Escape to close\.$/);
  });

  test("background is inert while open: not in the accessibility tree, not focusable, restored on close", async ({ page }) => {
    await openReveal(page, BASE);
    expect(await inertCount(page)).toBeGreaterThan(0);
    // every ancestor-level sibling of the dialog is inert, and the dialog itself is not
    const insideInert = await page.evaluate(() => !!document.querySelector('[data-testid="gift-reveal"]')?.closest("[inert]"));
    expect(insideInert).toBe(false);
    expect(await page.locator(MESSAGE).evaluate((el) => !!el.closest("[inert]"))).toBe(true);
    const seen = await accessibleNodes(page); // the browser's accessibility tree, as a screen reader gets it
    const has = (role: string, name: RegExp) => seen.some((n) => n.role === role && name.test(n.name));
    expect(has("textbox", /Your message/)).toBe(false);
    expect(has("heading", /^Recommendations$/)).toBe(false);
    expect(seen.some((n) => n.role === "navigation")).toBe(false); // the site navigation behind the dialog is not reachable either
    expect(has("dialog", /Your gift recommendations/)).toBe(true);
    // programmatic focus (what assistive technology can do) cannot reach the background
    await page.locator(MESSAGE).evaluate((el) => (el as HTMLElement).focus());
    expect(await page.evaluate(() => document.activeElement?.getAttribute("aria-label"))).not.toBe("Your message");
    await page.keyboard.press("Escape");
    await expect(page.locator(DIALOG)).toHaveCount(0);
    expect(await inertCount(page)).toBe(0); // the page is exactly as it was
  });

  test("focus is trapped: 40 Tab and Shift+Tab presses never leave the dialog, and Tab never reaches the recommendations behind it", async ({ page }) => {
    await openReveal(page, BASE);
    await waitSettled(page);
    const reached = new Set<string>();
    for (let i = 0; i < 40; i++) {
      await page.keyboard.press(i % 2 === 0 ? "Tab" : "Shift+Tab");
      expect(await page.evaluate(() => !!document.activeElement?.closest('[data-testid="gift-reveal"]')), `press ${i}`).toBe(true);
      reached.add(await activeLabel(page));
    }
    for (let i = 0; i < 20; i++) {
      await page.keyboard.press("Tab");
      expect(await page.evaluate(() => !!document.activeElement?.closest('[data-testid="gift-reveal"]'))).toBe(true);
    }
    expect([...reached].some((l) => /Explore/i.test(l))).toBe(true);
    expect([...reached].some((l) => /Replay/i.test(l))).toBe(true);
  });

  test("Escape closes the COMPLETED dialog: recommendations stay, nothing navigates, focus returns to the opener", async ({ page }) => {
    await openReveal(page, BASE);
    await waitSettled(page);
    const url = page.url();
    const before = await pageRankCount(page);
    expect(before).toBeGreaterThanOrEqual(3); // the recommendation cards behind the dialog
    await page.keyboard.press("Escape");
    await expect(page.locator(DIALOG)).toHaveCount(0);
    expect(page.url()).toBe(url); // no navigation
    expect(await pageRankCount(page)).toBe(before); // no recommendation was deleted
    await expect(page.getByRole("heading", { name: "Recommendations" })).toBeVisible();
    expect(await activeLabel(page)).toBe("Your message"); // the element focused when the dialog opened
    expect(await inertCount(page)).toBe(0);
  });

  test("Escape DURING playback closes it without skipping, restarting or deleting anything", async ({ page }) => {
    await openReveal(page, BASE);
    const step = await page.locator(DIALOG).getAttribute("data-step");
    expect(Number(step)).toBeLessThan(5); // still animating
    const url = page.url();
    await page.keyboard.press("Escape");
    await expect(page.locator(DIALOG)).toHaveCount(0);
    expect(page.url()).toBe(url);
    expect(await pageRankCount(page)).toBeGreaterThanOrEqual(3);
    expect(await activeLabel(page)).toBe("Your message");
    // the animation really stopped: it does not come back, and nothing reopened
    await page.waitForTimeout(3000);
    await expect(page.locator(DIALOG)).toHaveCount(0);
  });

  test("a second Escape (or a double press) is harmless", async ({ page }) => {
    await openReveal(page, BASE);
    await page.keyboard.press("Escape");
    await page.keyboard.press("Escape");
    await expect(page.locator(DIALOG)).toHaveCount(0);
    expect(await pageRankCount(page)).toBeGreaterThanOrEqual(3);
  });

  test("EXPLORE MY GIFTS is unchanged: Enter and Space both close the dialog and restore focus", async ({ page }) => {
    for (const key of ["Enter", "Space"]) {
      // Each key is tried in a FRESH conversation. Returning to /discover in the same tab now resumes the previous conversation,
      // so the tab's remembered conversation id is cleared first, as it would be for a new visit.
      if (page.url() !== "about:blank") await page.evaluate(() => window.sessionStorage.clear());
      await openReveal(page, BASE);
      await waitSettled(page);
      const explore = page.getByRole("button", { name: /explore my gifts/i });
      await expect(explore).toBeFocused();
      await page.keyboard.press(key);
      await expect(page.locator(DIALOG)).toHaveCount(0);
      expect(await activeLabel(page)).toBe("Your message");
    }
  });

  test("focus returns to the control that opened it: Replay reveal, then Escape", async ({ page }) => {
    await openReveal(page, BASE);
    await page.keyboard.press("Escape");
    await expect(page.locator(DIALOG)).toHaveCount(0);
    const replay = page.getByRole("button", { name: /Replay reveal/ });
    await replay.focus();
    await page.keyboard.press("Enter"); // reopen with the keyboard
    await expect(page.locator(DIALOG)).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.locator(DIALOG)).toHaveCount(0);
    await expect(replay).toBeFocused(); // back on the opener
  });

  test("Replay animation inside the dialog restarts it and does not close it", async ({ page }) => {
    await openReveal(page, BASE);
    await waitSettled(page);
    await page.getByRole("button", { name: "Replay animation" }).click();
    await expect(page.locator(DIALOG)).toHaveAttribute("data-settled", "false");
    await expect(page.locator(DIALOG)).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.locator(DIALOG)).toHaveCount(0);
  });

  test("reduced motion: completed at once, Escape closes, focus restored", async ({ browser }) => {
    const ctx = await browser.newContext({ reducedMotion: "reduce" });
    const page = await ctx.newPage();
    await openReveal(page, BASE);
    await expect(page.getByRole("button", { name: /explore my gifts/i })).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.locator(DIALOG)).toHaveCount(0);
    expect(await activeLabel(page)).toBe("Your message");
    expect(await pageRankCount(page)).toBeGreaterThanOrEqual(3);
    await ctx.close();
  });
});

test.describe("recommendation dialog (labelled demo page, DEMO DATA fixtures)", () => {
  test("nothing opened it: Escape closes it and focus lands on the Recommendations heading, never lost to <body>", async ({ page }) => {
    await page.goto(`${BASE}/demo/reveal`);
    await expect(page.locator(DIALOG)).toBeVisible();
    await waitSettled(page);
    const url = page.url();
    await page.keyboard.press("Escape");
    await expect(page.locator(DIALOG)).toHaveCount(0);
    expect(page.url()).toBe(url);
    await expect(page.getByTestId("demo-results")).toBeVisible();
    await expect(page.getByRole("heading", { name: "Recommendations" })).toBeFocused();
    expect(await inertCount(page)).toBe(0);
  });
});
