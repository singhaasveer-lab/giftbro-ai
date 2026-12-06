import { expect, test, type Page } from "@playwright/test";
import { DIALOG, openReveal, pageRankCount, waitSettled } from "./helpers";
import { webUrl } from "./stacks";

const BASE = webUrl("normal");
const SECTION = '[data-testid="ideas-section"]';
const CARD = '[data-testid="idea-card"]';
const SEARCH_PAGE = /^https:\/\/(www\.amazon\.in\/s\?k=|www\.flipkart\.com\/search\?q=|www\.google\.com\/search\?tbm=shop&q=)/;

/** The assistant has finished its turn (the status line leaves the thinking/searching states). */
const settled = (page: Page) => expect(page.getByTestId("sculpture-status")).toHaveAttribute("data-state", /^(responding|idle|listening|error)$/, { timeout: 30_000 });

// Real Discover flow against the isolated stack (development mock retailer = TEST data; no AI, no live retailer).
// Gift IDEAS are generated suggestions. They must be visibly and structurally apart from real products.
async function openIdeas(page: Page) {
  await openReveal(page, BASE); // a girlfriend who likes painting and travelling, budget ₹3,000
  await waitSettled(page);
  await page.keyboard.press("Escape");
  await expect(page.locator(DIALOG)).toHaveCount(0);
  await expect(page.locator(SECTION)).toBeVisible();
}

test.describe("gift ideas (generated suggestions, kept apart from products)", () => {
  test("ideas appear in their own labelled section after the products, and say plainly that they are not products", async ({ page }) => {
    await openIdeas(page);
    const section = page.locator(SECTION);
    await expect(section.getByRole("heading", { level: 2 })).toHaveText("More ideas to explore"); // products exist above
    await expect(page.getByTestId("ideas-label")).toHaveText("Ideas, not product listings");
    await expect(section).toContainText("They are not products: no price, stock or retailer data is attached");
    expect(await page.locator(CARD).count()).toBeGreaterThanOrEqual(4);
    // the section comes after the real recommendations
    const order = await page.evaluate(() => {
      const recs = [...document.querySelectorAll("h2")].find((h) => h.textContent === "Recommendations");
      const ideas = document.querySelector('[data-testid="ideas-section"]');
      return !!recs && !!ideas && !!(recs.compareDocumentPosition(ideas) & Node.DOCUMENT_POSITION_FOLLOWING);
    });
    expect(order).toBe(true);
  });

  test("an idea never looks like a product: no price, rank badge, image, stock or Visit button", async ({ page }) => {
    await openIdeas(page);
    const section = page.locator(SECTION);
    // The section's own intro says "no price ... is attached", so inspect the cards themselves.
    const text = (await page.locator(CARD).allInnerTexts()).join("\n");
    expect(text).not.toMatch(/₹|price|in stock|rating|visit |compare prices|link unavailable/i);
    await expect(section.locator("img")).toHaveCount(0);
    expect(await section.evaluate((el) => [...el.querySelectorAll("span")].filter((s) => /^#\d$/.test((s.textContent ?? "").trim())).length)).toBe(0);
    for (const card of await page.locator(CARD).all()) {
      await expect(card.getByText("Idea", { exact: true })).toBeVisible(); // each card carries the IDEA tag
      expect((await card.getByRole("heading", { level: 3 }).innerText()).length).toBeGreaterThan(2);
      expect(await card.locator("li").count()).toBeGreaterThanOrEqual(1); // at least one reason tied to what the user said
    }
    // the product cards and their rank badges are untouched by the ideas section
    expect(await pageRankCount(page)).toBeGreaterThanOrEqual(3);
  });

  test("every link is a retailer SEARCH page that opens safely in a new tab", async ({ page }) => {
    await openIdeas(page);
    const links = page.locator(`${CARD} a`);
    expect(await links.count()).toBeGreaterThanOrEqual(8);
    for (const a of await links.all()) {
      expect(await a.getAttribute("href")).toMatch(SEARCH_PAGE);
      expect(await a.getAttribute("target")).toBe("_blank");
      expect(await a.getAttribute("rel")).toMatch(/noopener/);
      expect(await a.getAttribute("rel")).toMatch(/noreferrer/);
      expect(await a.getAttribute("aria-label")).toMatch(/^Search .+ on .+ \(opens in a new tab\)$/);
    }
  });

  test("Not for me replaces the idea, keeps the products, says so in the chat, and moves focus to the section heading", async ({ page }) => {
    await openIdeas(page);
    const titles = async () => page.locator(`${CARD} h3`).allInnerTexts();
    const before = await titles();
    const products = await pageRankCount(page);
    const victim = before[0];
    await page.getByRole("button", { name: `Not for me: ${victim}` }).click();
    await expect(page.locator('[role="log"]')).toContainText(`Dropped “${victim}”. I won't suggest it again in this conversation.`);
    await expect.poll(async () => (await titles()).includes(victim)).toBe(false);
    const after = await titles();
    expect(after.length).toBe(before.length); // replaced, not just removed
    expect(await pageRankCount(page)).toBe(products); // the real products did not change
    await expect(page.locator("#ideas-heading")).toBeFocused();
    // and it stays gone when the user asks for different options
    await page.getByRole("button", { name: "Find alternatives" }).first().click();
    await expect(page.locator('[role="log"]')).toContainText("Show me alternatives");
    await settled(page);
    expect(await titles()).not.toContain(victim);
  });

  test("a retailer filter is respected: with only a store we cannot link to, ideas show no links to other stores and say so", async ({ page }) => {
    await page.goto(`${BASE}/discover`);
    await page.waitForSelector("text=Who is the gift for?");
    await page.fill('input[aria-label="Your message"]', "birthday gift for my friend, budget 2000, she likes painting, only on myntra");
    await page.press('input[aria-label="Your message"]', "Enter");
    await expect(page.locator(SECTION)).toBeVisible({ timeout: 30_000 });
    await expect(page.getByTestId("sculpture-status")).toHaveAttribute("data-state", /^(responding|idle|listening|error)$/, { timeout: 30_000 });
    expect(await page.locator(CARD).count()).toBeGreaterThanOrEqual(3);
    await expect(page.locator(`${CARD} a`)).toHaveCount(0); // no link to Amazon, Flipkart or Google, which the user did not choose
    const notes = page.getByTestId("idea-no-links");
    expect(await notes.count()).toBe(await page.locator(CARD).count());
    await expect(notes.first()).toContainText("myntra");
    await expect(notes.first()).toContainText("Search there for");
  });

  test("refining the brief reshapes the ideas, and an exclusion is respected", async ({ page }) => {
    await openIdeas(page);
    await page.fill('input[aria-label="Your message"]', "nothing in jewellery, something more romantic");
    await page.press('input[aria-label="Your message"]', "Enter");
    await expect(page.locator('[role="log"]')).toContainText("nothing in jewellery, something more romantic"); // the turn has started
    await settled(page);
    await expect(page.locator(SECTION)).toContainText("romantic");
    const titles = (await page.locator(`${CARD} h3`).allInnerTexts()).join(" | ").toLowerCase();
    expect(titles).not.toMatch(/bracelet|pendant|necklace|jewel/);
  });
});
