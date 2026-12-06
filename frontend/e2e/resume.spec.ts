import { expect, test, type Page } from "@playwright/test";
import { DIALOG, MESSAGE, pageRankCount, say, waitSettled } from "./helpers";
import { webUrl } from "./stacks";

const BASE = webUrl("normal");
const KEY = "giftbro.conversation";
const ID = /^[A-Za-z0-9_-]{43}$/;
const LOG = '[role="log"]';
const SECTION = '[data-testid="ideas-section"]';
const CARD = '[data-testid="idea-card"]';
const BRIEF = "Find a gift for my girlfriend, birthday, budget 3000, she likes painting and travelling";

// Real Discover flow against the isolated stack (development mock retailer = TEST data; no AI; no live retailer).
// A conversation lives in server memory. The browser remembers only its opaque id, in sessionStorage.

type Call = { op?: string; message?: string; action?: string };

/** Every POST the page makes to the discovery proxy, as the request body the server saw. */
function recordCalls(page: Page): Call[] {
  const calls: Call[] = [];
  page.on("request", (r) => {
    if (r.method() === "POST" && r.url().endsWith("/api/discover")) {
      try {
        calls.push(JSON.parse(r.postData() ?? "{}"));
      } catch {
        calls.push({});
      }
    }
  });
  return calls;
}
const count = (calls: Call[], op: string) => calls.filter((c) => c.op === op).length;

/** Start a real conversation to the point where there are products and ideas on the page, with the reveal dialog closed. */
async function converse(page: Page) {
  await page.goto(`${BASE}/discover`);
  await page.waitForSelector("text=Who is the gift for?");
  await say(page, BRIEF);
  await expect(page.locator(DIALOG)).toBeVisible({ timeout: 30_000 });
  await waitSettled(page);
  await page.keyboard.press("Escape");
  await expect(page.locator(DIALOG)).toHaveCount(0);
  await expect(page.locator(SECTION)).toBeVisible();
}

const storedId = (page: Page) => page.evaluate((k) => window.sessionStorage.getItem(k), KEY);
const ideaTitles = (page: Page) => page.locator(`${CARD} h3`).allInnerTexts();
const budget = (page: Page) => page.getByTestId("budget-label").first().innerText();
/** The assistant has finished its turn (the status line leaves the thinking/searching states). */
const settled = (page: Page) => expect(page.getByTestId("sculpture-status")).toHaveAttribute("data-state", /^(responding|idle|listening|error)$/, { timeout: 30_000 });
/** The page has finished drawing a resumed conversation. */
const restored = async (page: Page) => {
  await expect(page.locator(LOG)).toContainText("painting and travelling", { timeout: 30_000 });
  await expect(page.getByTestId("resuming")).toHaveCount(0);
};

test.describe("resumable conversations", () => {
  test("a refresh resumes the same conversation: chat, brief, products and ideas return, nothing new is created, and refining carries on", async ({ page }) => {
    const calls = recordCalls(page);
    await converse(page);
    const before = { id: await storedId(page), budget: await budget(page), products: await pageRankCount(page), ideas: await ideaTitles(page) };
    expect(before.id).toMatch(ID);
    expect(before.products).toBeGreaterThanOrEqual(3);
    expect(count(calls, "start")).toBe(1);

    await page.reload();
    await restored(page);
    await expect(page.locator(SECTION)).toBeVisible();
    await expect(page.locator(DIALOG)).toHaveCount(0); // the gift reveal is not replayed for results that were already revealed
    expect(await storedId(page)).toBe(before.id); // the SAME conversation
    expect(await budget(page)).toBe(before.budget);
    expect(await pageRankCount(page)).toBe(before.products);
    expect(await ideaTitles(page)).toEqual(before.ideas);
    expect(count(calls, "start")).toBe(1); // reloading started nothing
    expect(count(calls, "resume")).toBe(1);
    await expect(page.getByRole("heading", { name: "Recommendations" })).toBeVisible();

    // refining continues the same conversation: the earlier brief is still in force
    await say(page, "nothing in jewellery");
    await expect(page.locator(LOG)).toContainText("nothing in jewellery");
    await settled(page);
    const brief = page.getByTestId("search-brief").first();
    await expect(brief).toContainText("girlfriend");
    await expect(brief).toContainText("painting");
    await expect(brief).toContainText("jewellery");
    expect(await storedId(page)).toBe(before.id);
    expect(count(calls, "start")).toBe(1);
    expect(calls.filter((c) => c.op === "message").length).toBe(2); // the brief, then this refinement: one conversation throughout
  });

  test("navigating away and back resumes it, by full navigation and by the site's own links", async ({ page }) => {
    const calls = recordCalls(page);
    await converse(page);
    const id = await storedId(page);
    await page.goto(`${BASE}/`);
    await page.goto(`${BASE}/discover`);
    await restored(page);
    expect(await storedId(page)).toBe(id);
    // client-side navigation unmounts and remounts the chat; it must resume again
    await page.getByRole("link", { name: "Home" }).first().click();
    await expect(page).toHaveURL(`${BASE}/`);
    await page.getByRole("link", { name: "Discover" }).first().click();
    await expect(page).toHaveURL(/\/discover$/);
    await restored(page);
    expect(await storedId(page)).toBe(id);
    expect(count(calls, "start")).toBe(1);
    expect(count(calls, "resume")).toBe(2);
  });

  test("the browser keeps only the opaque id: no message, recipient, interest, budget or result is stored anywhere", async ({ page }) => {
    await converse(page);
    await say(page, "also she loves kayaking-zx9");
    await expect(page.locator(LOG)).toContainText("kayaking-zx9");
    await settled(page);
    const storage = await page.evaluate(() => ({
      session: Object.entries(window.sessionStorage),
      local: Object.entries(window.localStorage),
    }));
    expect(storage.session.map(([k]) => k)).toEqual([KEY]);
    expect(storage.session[0][1]).toMatch(ID);
    expect(storage.local).toEqual([]); // not even the wishlist key: nothing was saved
    // The one stored value is a random opaque id (checked against the id format above), so only the key and local data can carry words.
    const readable = JSON.stringify({ keys: storage.session.map(([k]) => k), local: storage.local }).toLowerCase();
    for (const secret of ["painting", "travelling", "girlfriend", "birthday", "3000", "3,000", "kayaking", "jewellery", "₹", "recommend", "idea"]) {
      expect(readable, secret).not.toContain(secret);
    }
    // storage the page could use in other ways is empty too
    expect(await page.evaluate(async () => (await indexedDB.databases?.())?.length ?? 0)).toBe(0);
    expect(await page.evaluate(() => document.cookie)).toBe(""); // the anonymous session cookie is HttpOnly: script cannot read it
  });

  test("a conversation that has ended (expired or unknown) is dropped gracefully and a fresh one starts, once", async ({ page }) => {
    const calls = recordCalls(page);
    await page.goto(`${BASE}/discover`);
    await page.waitForSelector("text=Who is the gift for?");
    const first = await storedId(page);
    await page.evaluate((k) => window.sessionStorage.setItem(k, "z".repeat(43)), KEY); // a well-formed id the server has never issued
    await page.reload();
    await expect(page.locator(LOG)).toContainText("Your earlier conversation has ended");
    await expect(page.locator(LOG)).toContainText("Who is the gift for?");
    await expect(page.getByTestId("resume-error")).toHaveCount(0);
    const now = await storedId(page);
    expect(now).toMatch(ID);
    expect(now).not.toBe("z".repeat(43)); // the dead id is gone
    expect(now).not.toBe(first);
    expect(count(calls, "resume")).toBe(1);
    expect(count(calls, "start")).toBe(2); // the first visit, then exactly one fresh conversation (not two)
    await say(page, "a gift for my brother"); // and it works
    await expect(page.locator(LOG)).toContainText("a gift for my brother");
  });

  test("a stored value that is not a conversation id is ignored and removed, and is never sent to the server", async ({ page }) => {
    const calls = recordCalls(page);
    await page.goto(`${BASE}/discover`);
    await page.waitForSelector("text=Who is the gift for?");
    await page.evaluate((k) => window.sessionStorage.setItem(k, "<script>alert(1)</script>"), KEY);
    await page.reload();
    await page.waitForSelector("text=Who is the gift for?");
    expect(await storedId(page)).toMatch(ID);
    expect(count(calls, "resume")).toBe(0);
    expect(JSON.stringify(calls)).not.toContain("script");
  });

  test("a network failure keeps the conversation: nothing is lost or started, and Try again restores it", async ({ page }) => {
    const calls = recordCalls(page);
    await converse(page);
    const id = await storedId(page);
    let failing = true;
    await page.route("**/api/discover", (route) => ((route.request().postData() ?? "").includes('"op":"resume"') && failing ? route.abort("failed") : route.continue()));
    await page.reload();
    const alert = page.getByTestId("resume-error");
    await expect(alert).toBeVisible();
    await expect(alert).toContainText("hasn't been lost");
    expect(await storedId(page)).toBe(id); // the id is kept
    await expect(page.locator(MESSAGE)).toBeDisabled(); // nothing can be typed that would start a second conversation
    expect(count(calls, "start")).toBe(1);
    failing = false;
    await alert.getByRole("button", { name: "Try again" }).click();
    await restored(page);
    await expect(page.getByTestId("resume-error")).toHaveCount(0);
    await expect(page.locator(MESSAGE)).toBeEnabled();
    expect(await storedId(page)).toBe(id);
    expect(count(calls, "start")).toBe(1);
    expect(count(calls, "resume")).toBe(2);
  });

  test("after a failure the person can choose to start over instead", async ({ page }) => {
    const calls = recordCalls(page);
    await converse(page);
    const id = await storedId(page);
    await page.route("**/api/discover", (route) => ((route.request().postData() ?? "").includes('"op":"resume"') ? route.abort("failed") : route.continue()));
    await page.reload();
    await page.getByTestId("resume-error").getByRole("button", { name: "Start a new conversation" }).click();
    await expect(page.locator(LOG)).toContainText("Who is the gift for?");
    expect(await storedId(page)).not.toBe(id);
    expect(await storedId(page)).toMatch(ID);
    expect(count(calls, "start")).toBe(2);
  });

  test("while a conversation is being restored nothing can be sent, so no duplicate conversation can be created", async ({ page }) => {
    const calls = recordCalls(page);
    await converse(page);
    await page.route("**/api/discover", async (route) => {
      if ((route.request().postData() ?? "").includes('"op":"resume"')) await new Promise((r) => setTimeout(r, 2_000)); // a slow server
      await route.continue();
    });
    await page.reload();
    await expect(page.getByTestId("resuming")).toBeVisible();
    await expect(page.locator(MESSAGE)).toBeDisabled();
    await expect(page.getByRole("button", { name: "Start over" })).toBeDisabled();
    await restored(page);
    await expect(page.locator(MESSAGE)).toBeEnabled();
    expect(count(calls, "start")).toBe(1);
    expect(count(calls, "resume")).toBe(1);
  });

  test("another visitor (a different anonymous session) cannot see the conversation, even with its id", async ({ page, context }) => {
    const calls = recordCalls(page);
    await converse(page);
    const id = await storedId(page);
    await context.clearCookies(); // the signed anonymous session is gone: to the server this is a different visitor
    await page.reload();
    await expect(page.locator(LOG)).toContainText("Your earlier conversation has ended");
    await expect(page.locator(LOG)).not.toContainText("painting"); // none of the earlier conversation is shown
    expect(await page.locator(CARD).count()).toBe(0);
    expect(await storedId(page)).not.toBe(id);
    expect(count(calls, "start")).toBe(2);
    // and the proxy refuses the old id outright for this visitor
    const res = await page.request.post(`${BASE}/api/discover`, { data: { op: "resume", conversation_id: id }, headers: { origin: BASE } });
    expect(res.status()).toBe(404);
    expect(JSON.stringify(await res.json())).not.toContain("painting");
  });

  test("the proxy validates the id format before anything reaches the API", async ({ request }) => {
    for (const conversation_id of ["short", "x".repeat(65), "a.b".padEnd(43, "x"), "../../etc/passwd", "", 42]) {
      const res = await request.post(`${BASE}/api/discover`, { data: { op: "resume", conversation_id } });
      expect(res.status(), String(conversation_id)).toBe(400);
    }
    expect((await request.post(`${BASE}/api/discover`, { data: { op: "resume", conversation_id: "m".repeat(43) } })).status()).toBe(404);
  });

  test("dismissed ideas stay dismissed after a refresh and through further refinement", async ({ page }) => {
    await converse(page);
    const before = await ideaTitles(page);
    const victim = before[0];
    await page.getByRole("button", { name: `Not for me: ${victim}` }).click();
    await expect(page.locator(LOG)).toContainText(`Dropped “${victim}”`);
    await expect.poll(async () => (await ideaTitles(page)).includes(victim)).toBe(false);
    const after = await ideaTitles(page);
    await page.reload();
    await restored(page);
    await expect(page.locator(SECTION)).toBeVisible();
    expect(await ideaTitles(page)).toEqual(after);
    await say(page, "something more romantic");
    await expect(page.locator(LOG)).toContainText("something more romantic");
    await settled(page);
    expect(await ideaTitles(page)).not.toContain(victim);
  });

  test("a homepage search (?q=) always starts a new conversation, and refreshing afterwards resumes it", async ({ page }) => {
    const calls = recordCalls(page);
    await converse(page); // a conversation already exists in this tab
    const old = await storedId(page);
    await page.goto(`${BASE}/discover?q=${encodeURIComponent("A gift for my sister who likes chess")}`);
    await expect(page.locator(LOG)).toContainText("A gift for my sister who likes chess");
    await expect.poll(() => storedId(page)).not.toBe(old); // a NEW conversation
    expect(new URL(page.url()).search).toBe(""); // the query is dropped once the conversation exists
    expect(count(calls, "start")).toBe(2);
    const fresh = await storedId(page);
    await page.reload(); // no ?q= any more, so this resumes instead of starting a third
    await expect(page.locator(LOG)).toContainText("A gift for my sister who likes chess");
    expect(await storedId(page)).toBe(fresh);
    expect(count(calls, "start")).toBe(2);
    expect(count(calls, "resume")).toBe(1);
  });

  test("starting over inside a resumed conversation still works, in the same conversation", async ({ page }) => {
    const calls = recordCalls(page);
    await converse(page);
    const id = await storedId(page);
    await page.reload();
    await restored(page);
    await page.getByRole("button", { name: "Start over" }).click();
    await expect(page.locator(LOG)).toContainText("Fresh start");
    await expect(page.locator(LOG)).toContainText("Who is the gift for?");
    expect(await storedId(page)).toBe(id);
    expect(count(calls, "start")).toBe(1);
  });
});
