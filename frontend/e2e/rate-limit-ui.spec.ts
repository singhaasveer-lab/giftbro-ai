import { expect, test, type Page, type Route } from "@playwright/test";
import { formatResetTime, formatWait } from "../lib/rate-limit";
import { DIALOG, MESSAGE, say, stableText } from "./helpers";
import { webUrl } from "./stacks";

const BASE = webUrl("normal");
const MSG_429 = "You're making requests a little too quickly. Please wait before trying again.";
const MSG_503 = "GiftBro's assistant is temporarily unavailable. Please try again later.";
const MSG_DAILY = "You've reached your daily GiftBro AI limit. Your allowance will reset at the displayed time.";
const MSG_DAILY_NO_TIME = "You've reached your daily GiftBro AI limit. Please try again later.";

/** Refuse the next `count` POSTs to /api/discover with the API's real error contract, then let requests through. */
async function refuse(page: Page, count: number, status: 429 | 503, code: string, retryAfter: number, detail: string, extra: Record<string, unknown> = {}) {
  const posts: string[] = [];
  let left = count;
  page.on("request", (r) => r.method() === "POST" && r.url().endsWith("/api/discover") && posts.push(r.postData() ?? ""));
  await page.route("**/api/discover", (route: Route) => {
    if (route.request().method() === "POST" && left > 0) {
      left--;
      return route.fulfill({ status, contentType: "application/json", headers: { "retry-after": String(retryAfter) }, body: JSON.stringify({ detail, code, retry_after: retryAfter, ...extra }) });
    }
    return route.continue();
  });
  return posts;
}

const notice = (page: Page) => page.getByTestId("rate-limit-notice");
const retryButton = (page: Page) => page.getByTestId("rate-limit-retry");
const remaining = async (page: Page) => Number(await notice(page).getAttribute("data-remaining"));

/**
 * The page's clock is Playwright's controllable one (installed before the page loads; it exists only inside the test browser). It runs
 * normally while the page loads. `freeze` stops it, after which the countdown moves only when the test says so.
 */
async function freeze(page: Page): Promise<number> {
  await expect(notice(page)).toBeVisible();
  await page.clock.pauseAt((await page.evaluate(() => Date.now())) + 500);
  return remaining(page);
}
/** Finish a frozen countdown and let the page run normally again. */
async function expire(page: Page) {
  await page.clock.runFor((await remaining(page)) * 1000);
  await expect(retryButton(page)).toBeVisible();
  await page.clock.resume();
}
test.beforeEach(async ({ page }) => {
  await page.clock.install();
});

test.describe("Discover page: HTTP 429", () => {
  test("a conversation started from the homepage waits, keeps the user's text, and retries exactly once on click", async ({ page }) => {
    const posts = await refuse(page, 1, 429, "rate_limited", 90, MSG_429);
    const q = "A birthday gift for my girlfriend";
    await page.goto(`${BASE}/discover?q=${encodeURIComponent(q)}`);
    await expect(notice(page)).toBeVisible();
    await expect(notice(page)).toContainText(MSG_429); // the approved wording, exactly
    const left = await freeze(page);
    expect(left).toBeGreaterThanOrEqual(80);
    expect(left).toBeLessThanOrEqual(90);
    await expect(page.getByTestId("rate-limit-countdown")).toHaveText(`You can try again in ${formatWait(left)}.`); // live countdown from Retry-After
    await page.clock.runFor(1000);
    await expect(page.getByTestId("rate-limit-countdown")).toHaveText(`You can try again in ${formatWait(left - 1)}.`);
    await expect(page.locator(MESSAGE)).toBeDisabled(); // duplicate submissions prevented
    await expect(page.locator(MESSAGE)).toHaveValue(q); // the user's words were not lost
    await expect(page.getByRole("button", { name: "Send" })).toBeDisabled();
    await expect(retryButton(page)).toHaveCount(0); // no Retry until the cooldown ends
    await page.clock.runFor((left - 2) * 1000);
    await expect(page.getByTestId("rate-limit-countdown")).toHaveText("You can try again in 1 second.");
    await expect(retryButton(page)).toHaveCount(0); // not a second early
    await page.clock.runFor(1000);
    await expect(retryButton(page)).toBeVisible();
    // never retried in the background: only the original (refused) request exists, however long the person waits
    await page.clock.runFor(10 * 60_000);
    expect(posts).toHaveLength(1);
    await page.clock.resume();
    await expect(retryButton(page)).toBeFocused(); // keyboard users land on it
    await retryButton(page).click();
    await expect(page.getByRole("log", { name: "Conversation messages" }).getByText(q)).toBeVisible({ timeout: 15_000 }); // the original request was sent
    await expect(notice(page)).toHaveCount(0);
    await expect(page.locator(MESSAGE)).toBeEnabled();
    expect(posts).toHaveLength(2); // exactly one retry
    expect(JSON.parse(posts[1])).toMatchObject({ op: "start", message: q }); // the SAME request was sent again
  });

  test("mid-conversation: the conversation and search brief survive, the message returns to the box, Retry resumes", async ({ page }) => {
    await page.goto(`${BASE}/discover`);
    await page.waitForSelector("text=Who is the gift for?");
    await say(page, "Find a gift for my girlfriend");
    await page.waitForSelector("text=What's the occasion?");
    const briefBefore = await stableText(page.locator('aside[aria-label="Search brief"] [data-testid="search-brief"]'));
    expect(briefBefore.length).toBeGreaterThan(10);
    const log = page.getByRole("log", { name: "Conversation messages" });
    const logBefore = await stableText(log);
    const posts = await refuse(page, 1, 429, "rate_limited", 3, MSG_429);
    await say(page, "It is her birthday");
    await expect(notice(page)).toBeVisible();
    expect(await page.locator('aside[aria-label="Search brief"] [data-testid="search-brief"]').innerText()).toBe(briefBefore); // brief intact
    expect(await log.innerText()).toBe(logBefore); // earlier conversation intact; the unsent message is not left behind in the chat
    await expect(page.locator(MESSAGE)).toHaveValue("It is her birthday"); // and it is back in the input
    await freeze(page);
    await expire(page);
    await retryButton(page).click();
    await expect(page.getByText("It is her birthday")).toBeVisible(); // now sent
    await expect(notice(page)).toHaveCount(0);
    expect(posts).toHaveLength(2);
    expect(JSON.parse(posts[1])).toMatchObject({ op: "message", message: "It is her birthday" });
  });

  test("a second 429 starts a new cooldown (no automatic retries, no loop)", async ({ page }) => {
    const posts = await refuse(page, 2, 429, "rate_limited", 3, MSG_429);
    await page.goto(`${BASE}/discover?q=${encodeURIComponent("A gift for my sister")}`);
    await freeze(page);
    await expire(page);
    await retryButton(page).click(); // refused again
    await expect(notice(page)).toBeVisible();
    await expect(retryButton(page)).toHaveCount(0); // a fresh countdown, not an instant Retry
    await expect(page.getByTestId("rate-limit-countdown")).toBeVisible();
    await freeze(page);
    await page.clock.runFor((await remaining(page)) * 1000);
    await expect(retryButton(page)).toBeVisible();
    await page.clock.runFor(5 * 60_000);
    expect(posts).toHaveLength(2); // still only what the user triggered
    await page.clock.resume();
    await retryButton(page).click();
    await expect(notice(page)).toHaveCount(0, { timeout: 15_000 });
    expect(posts).toHaveLength(3);
  });

  test("every control that could duplicate the request is disabled during the cooldown", async ({ page }) => {
    await page.goto(`${BASE}/discover`);
    await page.waitForSelector("text=Who is the gift for?");
    await say(page, "Find a gift for my girlfriend");
    await page.waitForSelector("text=What's the occasion?");
    await refuse(page, 1, 429, "rate_limited", 6, MSG_429);
    await say(page, "It is her birthday");
    await expect(notice(page)).toBeVisible();
    await expect(page.locator(MESSAGE)).toBeDisabled();
    await expect(page.getByRole("button", { name: "Send" })).toBeDisabled();
    await expect(page.getByRole("button", { name: "Skip this question" })).toBeDisabled();
    for (const chip of await page.locator('[aria-label="Suggested answers"] button').all()) await expect(chip).toBeDisabled();
    await expect(page.getByRole("button", { name: /Start over/ })).toBeDisabled();
  });

  test("screen readers: one alert, a stable polite live region, and the countdown text is not read every second", async ({ page }) => {
    await refuse(page, 1, 429, "rate_limited", 40, MSG_429);
    await page.goto(`${BASE}/discover?q=${encodeURIComponent("A gift for my brother")}`);
    await expect(notice(page)).toBeVisible();
    await expect(notice(page).getByRole("alert")).toHaveText(MSG_429);
    const live = page.getByTestId("rate-limit-live");
    await expect(live).toHaveAttribute("aria-live", "polite");
    await expect(page.getByTestId("rate-limit-countdown")).toHaveAttribute("aria-hidden", "true");
    const heard: string[] = [];
    for (let left = await freeze(page); left >= 0; left--) {
      await expect(notice(page)).toHaveAttribute("data-remaining", String(left));
      const text = (await live.textContent()) ?? "";
      if (heard.at(-1) !== text) heard.push(text);
      if (left > 0) await page.clock.runFor(1000);
    }
    // every second was stepped through, yet only these were announced (rounded down, never each second)
    const about = (s: number) => `Please wait about ${s} seconds before trying again.`;
    const above = [about(40), about(30)]; // which of these is first depends on how long the page took to load
    expect(heard.filter((h) => !above.includes(h))).toEqual([about(20), about(10), about(5), "You can try again now."]);
    expect(new Set(heard).size).toBe(heard.length); // nothing is announced twice
    expect(heard.length).toBeLessThanOrEqual(6);
  });

  test("a long pause (a computer that slept) ends the countdown correctly and still never retries by itself", async ({ page }) => {
    const posts = await refuse(page, 1, 429, "rate_limited", 600, MSG_429);
    await page.goto(`${BASE}/discover?q=${encodeURIComponent("A gift for my friend")}`);
    await freeze(page);
    await page.clock.fastForward("55:00"); // jumps ahead, firing each due timer at most once, as after waking from standby
    await expect(retryButton(page)).toBeVisible();
    await expect(page.getByTestId("rate-limit-countdown")).toHaveCount(0);
    await expect(page.getByTestId("rate-limit-live")).toHaveText("You can try again now.");
    expect(posts).toHaveLength(1);
    await page.clock.resume();
    await retryButton(page).click();
    await expect(notice(page)).toHaveCount(0, { timeout: 15_000 });
    expect(posts).toHaveLength(2);
  });

  test("HTTP 503: the approved message, no countdown, nothing lost, and the user may try again", async ({ page }) => {
    await page.goto(`${BASE}/discover`);
    await page.waitForSelector("text=Who is the gift for?");
    await say(page, "Find a gift for my girlfriend");
    await page.waitForSelector("text=What's the occasion?");
    const logBefore = await stableText(page.getByRole("log", { name: "Conversation messages" }));
    const posts = await refuse(page, 1, 503, "service_unavailable", 3600, MSG_503);
    await say(page, "It is her birthday");
    await expect(page.getByRole("alert").filter({ hasText: MSG_503 })).toBeVisible();
    await expect(notice(page)).toHaveCount(0); // 503 is not a cooldown
    await expect(page.locator(MESSAGE)).toBeEnabled();
    await expect(page.locator(MESSAGE)).toHaveValue("It is her birthday");
    expect(await page.getByRole("log", { name: "Conversation messages" }).innerText()).toBe(logBefore);
    await page.press(MESSAGE, "Enter"); // the user decides when to try again
    await expect(page.getByText("It is her birthday")).toBeVisible();
    expect(posts).toHaveLength(2);
  });

  test("daily AI allowance: the approved message, the reset time in the visitor's local time zone, nothing lost", async ({ browser }) => {
    const now = new Date("2026-05-01T09:00:00Z"); // a fixed instant: the same result on any day and in any run
    const reset = new Date("2026-05-01T14:00:00Z");
    const shown: Record<string, string> = {};
    for (const timezoneId of ["Asia/Kolkata", "America/New_York"]) {
      const ctx = await browser.newContext({ timezoneId, locale: "en-US" });
      const page = await ctx.newPage();
      await page.clock.install({ time: now });
      await refuse(page, 1, 429, "daily_limit", 18_000, MSG_DAILY, { reset_at: reset.toISOString() });
      await page.goto(`${BASE}/discover?q=${encodeURIComponent("A gift for my aunt")}`);
      const box = page.getByTestId("daily-limit-notice");
      await expect(box).toBeVisible();
      await expect(box.getByRole("alert")).toHaveText(MSG_DAILY);
      const expected = formatResetTime(reset.toISOString(), now, "en-US", timezoneId)!;
      await expect(page.getByTestId("daily-limit-reset")).toHaveText(`Resets at ${expected}`); // the browser's own time zone was used
      shown[timezoneId] = expected;
      await expect(notice(page)).toHaveCount(0); // no countdown for a daily allowance
      await expect(page.locator(MESSAGE)).toHaveValue("A gift for my aunt"); // the user's text is preserved
      await expect(page.locator(MESSAGE)).toBeEnabled();
      await ctx.close();
    }
    expect(shown["Asia/Kolkata"]).not.toBe(shown["America/New_York"]); // two time zones, two different (both correct) local times
    expect(shown["Asia/Kolkata"]).toMatch(/GMT\+5:30/);
  });

  test("daily AI allowance: if the reset time is not credible, no time is promised", async ({ page }) => {
    await refuse(page, 1, 429, "daily_limit", 18_000, MSG_DAILY, { reset_at: "2020-01-01T00:00:00Z" }); // in the past
    await page.goto(`${BASE}/discover?q=${encodeURIComponent("A gift for my uncle")}`);
    await expect(page.getByTestId("daily-limit-notice").getByRole("alert")).toHaveText(MSG_DAILY_NO_TIME);
    await expect(page.getByTestId("daily-limit-reset")).toHaveCount(0);
  });

  test("daily AI allowance mid-conversation: the conversation and search brief survive", async ({ page }) => {
    await page.goto(`${BASE}/discover`);
    await page.waitForSelector("text=Who is the gift for?");
    await say(page, "Find a gift for my girlfriend");
    await page.waitForSelector("text=What's the occasion?");
    const brief = await stableText(page.locator('aside[aria-label="Search brief"] [data-testid="search-brief"]'));
    const logBefore = await stableText(page.getByRole("log", { name: "Conversation messages" }));
    await refuse(page, 1, 429, "daily_limit", 18_000, MSG_DAILY, { reset_at: new Date(Date.now() + 3_600_000).toISOString() });
    await say(page, "It is her birthday");
    await expect(page.getByTestId("daily-limit-reset")).toBeVisible();
    expect(await page.locator('aside[aria-label="Search brief"] [data-testid="search-brief"]').innerText()).toBe(brief);
    expect(await page.getByRole("log", { name: "Conversation messages" }).innerText()).toBe(logBefore);
    await expect(page.locator(MESSAGE)).toHaveValue("It is her birthday");
  });

  test("global AI budget exhausted (HTTP 503) is a different message and not a rate limit", async ({ page }) => {
    await refuse(page, 1, 503, "service_unavailable", 40_000, MSG_503);
    await page.goto(`${BASE}/discover?q=${encodeURIComponent("A gift for my cousin")}`);
    await expect(page.getByRole("alert").filter({ hasText: MSG_503 })).toBeVisible();
    await expect(notice(page)).toHaveCount(0);
    await expect(page.getByTestId("daily-limit-notice")).toHaveCount(0);
    await expect(page.getByTestId("daily-limit-reset")).toHaveCount(0); // no reset time promised for a service-wide outage
  });

  test("a real 429 from the API shows the live countdown (session stack, no mocks)", async ({ page }) => {
    const base = webUrl("session");
    const statuses: number[] = [];
    page.on("response", (r) => r.request().method() === "POST" && r.url().endsWith("/api/discover") && statuses.push(r.status()));
    await page.goto(`${base}/discover`);
    await page.waitForSelector("text=Who is the gift for?");
    // 6 requests a minute per session: the start above used 1. A few answers reach the results (and the reveal dialog, closed here
    // with Escape), then refinements keep going until the API refuses.
    const turns = ["Find a gift for my girlfriend", "It is her birthday", "Budget is 2000 rupees", "More affordable", "Something more romantic", "Give me something unusual", "Find something premium"];
    let revealed = false;
    for (const text of turns) {
      // each turn waits for the API's own answer, never for a fixed time
      const answer = page.waitForResponse((r) => r.request().method() === "POST" && r.url().endsWith("/api/discover"));
      await page.fill(MESSAGE, text);
      await page.press(MESSAGE, "Enter");
      const res = await answer;
      if (!res.ok()) break;
      const body = (await res.json()) as { recommendations?: unknown[] };
      if (!revealed && body.recommendations?.length) {
        await expect(page.locator(DIALOG)).toBeVisible();
        await page.keyboard.press("Escape");
        await expect(page.locator(DIALOG)).toHaveCount(0);
        revealed = true;
      }
    }
    await expect(notice(page), `POST statuses seen: ${statuses.join(",")}`).toBeVisible({ timeout: 15_000 });
    await expect(notice(page)).toContainText(MSG_429);
    const shown = await page.getByTestId("rate-limit-countdown").textContent();
    expect(shown).toMatch(/You can try again in (\d+ min( \d+ s)?|\d+ seconds?)\./);
  });
});
