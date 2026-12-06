import { expect, test, type Page } from "@playwright/test";
import { audit, reflow } from "./a11y-audit";
import { say } from "./helpers";
import { webUrl } from "./stacks";

// What GiftBro says about itself, as a local install shows it (no retailer connected): the homepage, the footer and Discover describe gifting
// help, never connected retailers or checked prices, and never present ideas as verified products.
const BASE = webUrl("noretailer");
const OUTDATED = [
  /retailers? (that (are|is) )?connected/i, /connected (to this server|retailers?)/i, /searches the retailers/i, /looks at the retailers/i, /searching retailers/i,
  /every price shows/i, /where it came from/i, /when it was checked/i, /prices appear only/i, /compare what is real/i, /before any shop is searched/i, /affiliate/i, /retailer integrations?/i,
];
const DISCLAIMER = "Gift ideas are not verified product listings. Prices and availability are determined by the stores you visit.";
const noOutdated = async (page: Page, where: string) => {
  const text = (await page.locator("body").innerText()).replace(/\s+/g, " ");
  for (const old of OUTDATED) expect(text, `${where}: ${old}`).not.toMatch(old);
};

for (const scheme of ["light", "dark"] as const) {
  test(`homepage and footer describe the real product (${scheme})`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: scheme, reducedMotion: "reduce" });
    await page.goto(BASE);
    await expect(page.locator("html")).toHaveAttribute("data-theme", scheme);
    const main = page.locator("main");
    await expect(main).toContainText("It suggests personalised gift ideas, remembers the preferences you approve, and helps you organise and create something thoughtful.");
    await expect(page.getByRole("heading", { name: "Keep it thoughtful" })).toBeAttached();
    await expect(main).toContainText("Turn ideas into a bundle for your budget, or a personal gift concept and message in the Studio.");
    const footer = page.getByRole("contentinfo");
    await expect(footer).toContainText("remembers the preferences you approve, suggests personalised gift ideas");
    await expect(footer).toContainText(DISCLAIMER);
    await noOutdated(page, "home");
    for (const h of await page.getByRole("heading").all()) await h.scrollIntoViewIfNeeded(); // let every section arrive before measuring
    expect([...(await audit(page)), ...(await reflow(page, "home"))]).toEqual([]);
  });

  test(`the footer and wording are consistent on every main page (${scheme})`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: scheme });
    for (const path of ["/", "/discover", "/bundler", "/studio", "/dashboard"]) {
      await page.goto(`${BASE}${path}`);
      await expect(page.locator("h1").first()).toBeVisible();
      await expect(page.getByRole("contentinfo")).toContainText(DISCLAIMER);
      await noOutdated(page, path);
    }
    await page.goto(`${BASE}/discover`);
    await page.waitForSelector("text=Who is the gift for?");
    await say(page, "A birthday gift for my girlfriend who likes painting, budget ₹3,000");
    await expect(page.getByTestId("idea-card")).toHaveCount(6);
    await expect(page.getByTestId("store-search-links").getByRole("link")).toHaveText(["Search on Amazon India", "Search on Flipkart", "Search on Google Shopping"]);
    await expect(page.getByTestId("build-bundle-link").getByRole("link")).toHaveText(["Turn this brief into a gift bundle", "make something personal in the Studio"]);
    await expect(page.getByTestId("ideas-label")).toHaveText("Ideas, not product listings");
    await noOutdated(page, "discover results");
  });
}
