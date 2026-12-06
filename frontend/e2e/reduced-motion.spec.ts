import { expect, test, type Browser, type Page } from "@playwright/test";
import { say } from "./helpers";
import { webUrl } from "./stacks";

// Reduced motion and hydration. Every check reads what is actually painted (computed opacity, blur and transform, including every
// ancestor's), because text can be "present" while being invisible.
const BASE = webUrl("noretailer");
const READABLE = "main, main h1, main h2, main h3, main p, main li, main [data-word], main [data-enter], main [style*='--gb-delay']";
const SEVEN = ["The", "art", "of", "Giving", "well."];

/** Elements matching `selector` that are not painted crisp and solid right now. */
const unreadable = (selector: string) =>
  [...document.querySelectorAll<HTMLElement>(selector)].flatMap((el) => {
    const faults: string[] = [];
    for (let node: HTMLElement | null = el; node; node = node.parentElement) {
      const s = getComputedStyle(node);
      if (Number(s.opacity) < 0.999) faults.push(`opacity ${s.opacity}`);
      if (/blur\((?!0px\))/.test(s.filter)) faults.push(s.filter);
      if (s.visibility === "hidden") faults.push("hidden");
    }
    if (el.matches("main, [data-word], [data-enter], [style*='--gb-delay']") && getComputedStyle(el).transform !== "none") faults.push(`moved ${getComputedStyle(el).transform}`);
    return faults.length ? [`${el.tagName.toLowerCase()} "${(el.textContent ?? "").trim().slice(0, 30)}": ${faults.join(", ")}`] : [];
  });

const check = (page: Page, selector = READABLE) => page.evaluate(unreadable, selector);

/** Watch every painted frame from the very start, so a fade or a delayed appearance cannot slip between two checks. */
async function watchFrames(page: Page) {
  await page.addInitScript(`
    const unreadable = ${unreadable.toString()};
    window.__faults = new Set();
    window.__frames = 0;
    const frame = () => {
      if (document.querySelector("main")) { window.__frames++; for (const f of unreadable(${JSON.stringify(READABLE)})) window.__faults.add(f); }
      requestAnimationFrame(frame);
    };
    requestAnimationFrame(frame);
  `);
}
const seen = (page: Page) => page.evaluate(() => { const w = window as unknown as { __faults: Set<string>; __frames: number }; return { faults: [...w.__faults], frames: w.__frames }; });

function errorsOf(page: Page) {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => m.type() === "error" && !/Failed to load resource/.test(m.text()) && errors.push(m.text()));
  return errors;
}

async function scrollThrough(page: Page) {
  for (const h of await page.locator("main h1, main h2, main h3, main p").all()) await h.scrollIntoViewIfNeeded();
}

const heroWords = (page: Page) => page.locator("main h1 [data-word]").filter({ hasText: /\S/ });

test.describe("reduced motion", () => {
  for (const scheme of ["light", "dark"] as const) {
    for (const route of ["/", "/discover"]) {
      test(`${route} is crisp from the first frame, with no hydration errors (${scheme})`, async ({ page }) => {
        const errors = errorsOf(page);
        await page.emulateMedia({ reducedMotion: "reduce", colorScheme: scheme });
        await watchFrames(page);
        await page.goto(`${BASE}${route}`, { waitUntil: "domcontentloaded" });
        expect(await check(page)).toEqual([]); // no waiting at all
        await page.waitForLoadState("networkidle");
        await expect(page.locator("html")).toHaveAttribute("data-theme", scheme);
        await page.waitForTimeout(2500); // long enough for any late entrance or hydration to show itself
        expect(await check(page)).toEqual([]);
        const watched = await seen(page);
        expect(watched.frames).toBeGreaterThan(10);
        expect(watched.faults).toEqual([]);
        await scrollThrough(page);
        expect(await check(page)).toEqual([]);
        expect(await page.evaluate(() => document.getAnimations().filter((a) => (a as CSSAnimation).animationName?.startsWith("gb-")).length)).toBe(0);
        expect(errors).toEqual([]);
      });
    }
  }

  test("all seven previously blurred heading pieces are fully visible", async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.goto(BASE, { waitUntil: "domcontentloaded" });
    const painted = await page.locator("main h1 [data-word]").evaluateAll((els) =>
      els.map((el) => { const s = getComputedStyle(el); return { text: el.textContent, opacity: s.opacity, filter: s.filter, transform: s.transform, animation: s.animationName, width: el.getBoundingClientRect().width }; }),
    );
    expect(painted).toHaveLength(7);
    expect(painted.map((p) => p.text).filter((t) => t?.trim())).toEqual(SEVEN);
    for (const p of painted) expect(p).toMatchObject({ opacity: "1", filter: "none", transform: "none", animation: "none" });
    for (const word of await heroWords(page).all()) await expect(word).toBeInViewport();
  });

  test("Discover shows replies, questions and ideas without fading them in", async ({ page }) => {
    const errors = errorsOf(page);
    await page.emulateMedia({ reducedMotion: "reduce" });
    await watchFrames(page);
    await page.goto(`${BASE}/discover`);
    await page.waitForSelector("text=Who is the gift for?");
    await say(page, "A birthday gift for my girlfriend who likes painting, budget ₹3,000");
    await expect(page.getByTestId("idea-card")).toHaveCount(6);
    expect(await check(page)).toEqual([]);
    expect(await page.locator("main [data-enter]").count()).toBeGreaterThan(0);
    await page.waitForTimeout(1000);
    expect((await seen(page)).faults).toEqual([]);
    expect(errors).toEqual([]);
  });

  test("the pull cord still switches the theme, without swinging", async ({ page }) => {
    const errors = errorsOf(page);
    await page.emulateMedia({ reducedMotion: "reduce", colorScheme: "light" });
    await page.goto(BASE);
    await page.waitForLoadState("networkidle");
    const cord = page.getByTestId("theme-cord");
    await expect(cord).toHaveAttribute("aria-pressed", "false");
    await cord.click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    expect(await page.getByTestId("theme-chain").evaluate((el) => el.getAnimations().length)).toBe(0);
    expect(await check(page)).toEqual([]);
    await cord.press("Enter");
    await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
    await page.getByTestId("theme-menu-button").click();
    await page.getByTestId("theme-option-dark").click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    expect(await check(page)).toEqual([]);
    expect(errors).toEqual([]);
  });
});

test.describe("normal motion", () => {
  test.use({ contextOptions: { reducedMotion: "no-preference" } });

  test("the homepage still animates in and settles fully visible", async ({ page }) => {
    const errors = errorsOf(page);
    await page.goto(BASE, { waitUntil: "domcontentloaded" });
    await expect(page.locator("main h1 [data-word]").first()).toHaveCSS("animation-name", "gb-word-in");
    expect((await check(page, "main h1 [data-word]")).length).toBeGreaterThan(0); // the entrance is really happening
    await expect.poll(() => check(page, "main h1 [data-word], main > * h1 ~ * [data-word]"), { timeout: 10_000 }).toEqual([]);
    // sections below the screen wait for the scroll, then arrive
    const waiting = page.locator('[data-rise="waiting"]');
    await expect.poll(() => waiting.count()).toBeGreaterThan(0);
    await scrollThrough(page);
    await expect(waiting).toHaveCount(0);
    await expect.poll(() => check(page), { timeout: 10_000 }).toEqual([]);
    expect(errors).toEqual([]);
  });

  test("switching the preference while the page is open never leaves anything unfinished", async ({ page }) => {
    const errors = errorsOf(page);
    await page.goto(BASE);
    await expect.poll(() => page.locator('[data-rise="waiting"]').count()).toBeGreaterThan(0);
    // mid-entrance and with sections still waiting below: reduce shows everything at once
    await page.reload({ waitUntil: "domcontentloaded" });
    await page.emulateMedia({ reducedMotion: "reduce" });
    expect(await check(page)).toEqual([]);
    await page.waitForLoadState("networkidle");
    await expect(page.locator('[data-rise="waiting"]')).toHaveCount(0);
    expect(await check(page)).toEqual([]);
    // and back again: whatever replays ends fully visible
    await page.emulateMedia({ reducedMotion: "no-preference" });
    await scrollThrough(page);
    await expect.poll(() => check(page), { timeout: 10_000 }).toEqual([]);
    await page.emulateMedia({ reducedMotion: "reduce" });
    expect(await check(page)).toEqual([]);
    expect(errors).toEqual([]);
  });
});

async function withoutScript(browser: Browser, reducedMotion: "reduce" | "no-preference") {
  const context = await browser.newContext({ javaScriptEnabled: false, reducedMotion });
  return { context, page: await context.newPage() };
}

test.describe("server rendering", () => {
  for (const route of ["/", "/discover"]) {
    test(`${route}: the server sends no hidden styles, and the browser keeps its markup`, async ({ page, request }) => {
      const html = await (await request.get(`${BASE}${route}`)).text();
      expect(html).not.toMatch(/style="[^"]*(opacity:\s*0(?![.\d])|blur\()/);
      const served = [...html.matchAll(/data-word="" class="[^"]*" style="([^"]*)"/g)].map((m) => m[1]);
      expect(served.length).toBeGreaterThan(0);
      for (const reducedMotion of ["reduce", "no-preference"] as const) {
        await page.emulateMedia({ reducedMotion });
        await page.goto(`${BASE}${route}`);
        await page.waitForLoadState("networkidle");
        const live = await page.locator("main [data-word]").evaluateAll((els) => els.map((el) => el.getAttribute("style") ?? ""));
        expect(live.map((s) => s.replace(/[\s;]/g, ""))).toEqual(served.map((s) => s.replace(/[\s;]/g, "")));
      }
    });

    for (const reducedMotion of ["reduce", "no-preference"] as const) {
      test(`${route}: readable without JavaScript (${reducedMotion})`, async ({ browser }) => {
        const { context, page } = await withoutScript(browser, reducedMotion);
        await page.goto(`${BASE}${route}`);
        if (reducedMotion === "reduce") expect(await check(page)).toEqual([]);
        else await expect.poll(() => check(page), { timeout: 10_000 }).toEqual([]);
        await expect(page.locator("main h1")).toBeVisible();
        await context.close();
      });
    }
  }
});
