import { expect, test, type Page } from "@playwright/test";
import { say } from "./helpers";
import { webUrl } from "./stacks";

// Discover with no retailer connected, exactly as a local install runs: the real API on the "noretailer" stack (no mock, no credentials, no AI).
// No connection-status section or "not connected" wording appears, the ideas and the three external SEARCH buttons work. The stores' pages are
// answered by a stub, so no external site is contacted.
const BASE = webUrl("noretailer");
const BRIEF = "A birthday gift for my girlfriend who likes painting, budget ₹3,000";
const NOTE = "These are gift ideas, not verified product listings. Prices and availability are determined by the stores you visit.";
const OUTDATED = [/Live product listings/i, /retailer providers/i, /not connected/i, /isn.t connected/i, /Retailers checked/i, /Prices and stock come from/i, /confirmed on the retailer/i];
const STORES = [
  { retailer: "Amazon India", label: "Search on Amazon India", host: "www.amazon.in", path: "/s", param: "k" },
  { retailer: "Flipkart", label: "Search on Flipkart", host: "www.flipkart.com", path: "/search", param: "q" },
  { retailer: "Google Shopping", label: "Search on Google Shopping", host: "www.google.com", path: "/search", param: "q" },
];

async function results(page: Page) {
  await page.goto(`${BASE}/discover`);
  await page.waitForSelector("text=Who is the gift for?");
  await say(page, BRIEF);
  await expect(page.getByTestId("store-search-links")).toBeVisible();
  await expect(page.getByTestId("idea-card").first()).toBeVisible();
}
const noOldWording = async (page: Page) => {
  const text = await page.locator("main").innerText();
  for (const old of OUTDATED) expect(text).not.toMatch(old);
};

for (const scheme of ["light", "dark"] as const) {
  test(`the new wording, six ideas and the search buttons, with no outdated message (${scheme})`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: scheme });
    await results(page);
    await expect(page.locator("html")).toHaveAttribute("data-theme", scheme);
    const log = page.getByRole("log", { name: "Conversation messages" });
    await expect(log).toContainText("I've put together 6 personalised gift ideas for you. Explore them using the store search links.");
    const note = page.getByRole("note").filter({ hasText: NOTE });
    await expect(note).toHaveText(NOTE);
    await expect(note).toBeVisible();
    // it sits below the ideas
    expect((await note.boundingBox())!.y).toBeGreaterThan((await page.getByTestId("idea-card").last().boundingBox())!.y);
    await expect(page.getByTestId("idea-card")).toHaveCount(6);
    for (const card of await page.getByTestId("idea-card").all()) await expect(card.locator("li").first()).not.toBeEmpty(); // its explanation
    await expect(page.getByTestId("providers-retailers")).toHaveCount(0);
    await expect(page.getByTestId("store-search-links").getByRole("link")).toHaveText(STORES.map((s) => s.label));
    await noOldWording(page);
    // the text is readable in this theme: the note's colour differs clearly from its background
    const [fg, bg] = await note.evaluate((e) => [getComputedStyle(e).color, getComputedStyle(e).backgroundColor]);
    expect(fg).not.toBe(bg);

    await page.reload(); // a resumed conversation shows the same wording
    await expect(note).toBeVisible();
    await noOldWording(page);
  });
}

test("dismissing an idea and refining keep working, with the new wording", async ({ page }) => {
  await results(page);
  const title = (await page.getByTestId("idea-card").first().getByRole("heading", { level: 3 }).innerText()).trim();
  await page.getByRole("button", { name: `Not for me: ${title}` }).click();
  await expect(page.getByRole("heading", { name: title, exact: true })).toHaveCount(0);
  await expect(page.getByTestId("idea-card")).toHaveCount(6);
  await say(page, "She also likes travelling");
  await expect(page.getByRole("log", { name: "Conversation messages" })).toContainText("I've updated your gift ideas");
  await expect(page.getByRole("note").filter({ hasText: NOTE })).toBeVisible();
  await noOldWording(page);
});

test("each search button opens its own search page in a new, isolated tab", async ({ page, context }) => {
  await context.route(/^https:\/\/www\.(amazon\.in|flipkart\.com|google\.com)\//, (r) => r.fulfill({ status: 200, contentType: "text/html", body: "<title>stub</title>" }));
  await results(page);
  const panel = page.getByTestId("store-search-links");
  const terms: string[] = [];
  for (const s of STORES) {
    const link = panel.getByRole("link", { name: s.label });
    await expect(link).toHaveAttribute("target", "_blank");
    await expect(link).toHaveAttribute("rel", /noopener/);
    await expect(link).toHaveAttribute("rel", /noreferrer/);
    const [tab] = await Promise.all([context.waitForEvent("page"), link.click()]);
    await tab.waitForLoadState();
    const url = new URL(tab.url());
    expect([url.hostname, url.pathname]).toEqual([s.host, s.path]);
    if (s.retailer === "Google Shopping") expect(url.searchParams.get("tbm")).toBe("shop");
    terms.push(url.searchParams.get(s.param) ?? "");
    expect(await tab.evaluate(() => window.opener)).toBeNull();
    await tab.close();
  }
  expect(terms[0]).toContain("painting");
  expect(new Set(terms).size).toBe(1); // the same terms for all three
  const card = page.getByTestId("idea-card").first();
  const title = (await card.getByRole("heading", { level: 3 }).innerText()).trim().toLowerCase();
  for (const s of STORES) {
    const href = await card.getByRole("link", { name: new RegExp(`on ${s.retailer} \\(opens in a new tab\\)`) }).getAttribute("href");
    expect(new URL(href!).searchParams.get(s.param)).toBe(title);
  }
});
