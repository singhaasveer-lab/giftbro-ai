import { expect, type Locator, type Page } from "@playwright/test";

export const DIALOG = '[data-testid="gift-reveal"]';
export const MESSAGE = 'input[aria-label="Your message"]';

export async function say(page: Page, text: string) {
  await page.fill(MESSAGE, text);
  await page.press(MESSAGE, "Enter");
}

/** Walk the real /discover conversation (mock retailer = TEST data) until the Gift Reveal dialog opens. */
export async function openReveal(page: Page, base: string) {
  await page.goto(`${base}/discover`);
  await page.waitForSelector("text=Who is the gift for?");
  await say(page, "Find a gift for my girlfriend");
  await page.waitForSelector("text=What's the occasion?");
  await page.click('button:has-text("Skip this question")');
  await page.waitForSelector("text=What's your budget?");
  await page.waitForSelector('button:has-text("Skip this question"):not([disabled])');
  await say(page, "Budget is ₹3,000");
  await page.waitForSelector("text=What do they enjoy?");
  await say(page, "She likes painting and travelling");
  await expect(page.locator(DIALOG)).toBeVisible({ timeout: 30_000 });
}

export async function waitSettled(page: Page) {
  await page.waitForFunction(() => document.querySelector('[data-testid="gift-reveal"]')?.getAttribute("data-settled") === "true", null, { timeout: 30_000 });
}

/** How many rank badges (#1, #2 ...) the page shows OUTSIDE the dialog, i.e. the recommendation cards themselves. */
export const pageRankCount = (page: Page) =>
  page.evaluate(() => [...document.querySelectorAll("span")].filter((s) => /^#[1-9]$/.test((s.textContent ?? "").trim()) && !s.closest('[data-testid="gift-reveal"]')).length);

/** What assistive technology can see: the browser's accessibility tree (inert subtrees are ignored). */
export async function accessibleNodes(page: Page): Promise<{ role: string; name: string }[]> {
  const cdp = await page.context().newCDPSession(page);
  const { nodes } = (await cdp.send("Accessibility.getFullAXTree")) as { nodes: { ignored?: boolean; role?: { value: string }; name?: { value: string } }[] };
  await cdp.detach();
  return nodes.filter((n) => !n.ignored).map((n) => ({ role: n.role?.value ?? "", name: n.name?.value ?? "" }));
}

/** Every element currently marked inert. */
export const inertCount = (page: Page) => page.evaluate(() => document.querySelectorAll("[inert]").length);

export function setCookieHeaders(res: { headersArray(): { name: string; value: string }[] }): string[] {
  return res.headersArray().filter((h) => h.name.toLowerCase() === "set-cookie").map((h) => h.value);
}

/** Text of a locator once it has stopped changing (assistant replies stream in character by character). */
export async function stableText(locator: Locator): Promise<string> {
  let last = await locator.innerText();
  let same = 0;
  for (let i = 0; i < 40 && same < 3; i++) {
    await new Promise((r) => setTimeout(r, 300));
    const now = await locator.innerText();
    same = now === last ? same + 1 : 0;
    last = now;
  }
  return last;
}
