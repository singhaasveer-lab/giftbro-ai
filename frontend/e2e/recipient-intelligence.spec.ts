import { expect, test, type Page } from "@playwright/test";
import { DIALOG, MESSAGE, say, waitSettled } from "./helpers";
import { webUrl } from "./stacks";

// Recipient intelligence, end to end in a real browser: a signed-in person picks a saved recipient, reviews what will be used, and the
// conversation uses it. The "accounts" stack has its own throw-away accounts database; retailers are the labelled development mock
// (TEST data); no AI is used. Every account here is registered through the app's own proxy, exactly as a visitor would.
const BASE = webUrl("accounts");
const PW = "Correct-Horse-9x";
const KEY = "giftbro.conversation";
const LOG = '[role="log"]';
const SCENT_WORDS = /scent|perfume|parfum|fragrance|aroma|incense|candle/i;

type Call = { op?: string; recipient_id?: string; conversation_id?: string };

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
const settled = (page: Page) => expect(page.getByTestId("sculpture-status")).toHaveAttribute("data-state", /^(responding|idle|listening|error)$/, { timeout: 30_000 });
const unique = () => `ri-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`;

async function signUp(page: Page, email = unique()) {
  const res = await page.request.post(`${BASE}/api/account/auth/register`, { data: { email, password: PW, display_name: "Owner" }, headers: { origin: BASE } });
  expect(res.status(), await res.text()).toBe(201);
  const body = await res.json();
  return { email, csrf: body.csrf_token as string, id: body.user.id as string };
}

async function account(page: Page, csrf: string, method: "POST" | "PUT" | "DELETE", path: string, data?: unknown) {
  const res = await page.request.fetch(`${BASE}/api/account/${path}`, { method, data, headers: { origin: BASE, "x-csrf-token": csrf } });
  expect(res.status(), `${method} ${path}: ${await res.text()}`).toBeLessThan(300);
  return res.status() === 204 ? null : res.json();
}

/** Mum: memory is ON for the account and for her; she likes gardening and reading, dislikes strong fragrances, and is practical. */
async function saveMum(page: Page, csrf: string, extra: { memory?: boolean } = {}) {
  const memory = extra.memory ?? true;
  if (memory) await account(page, csrf, "PUT", "account/consents", { kind: "memory", granted: true });
  const mum = await account(page, csrf, "POST", "recipients", { name: "Mum", relationship: "Mother", memory_enabled: memory, traits: { practical: 0.9 } });
  if (memory) {
    await account(page, csrf, "POST", `recipients/${mum.id}/memories`, { kind: "likes", text: "gardening, reading" });
    await account(page, csrf, "POST", `recipients/${mum.id}/memories`, { kind: "dislikes", text: "Strong fragrances" });
    await account(page, csrf, "POST", `recipients/${mum.id}/memories`, { kind: "note", text: "PRIVATE-NOTE-do-not-use passport 12345" });
  }
  return mum as { id: string };
}

async function openDiscover(page: Page) {
  await page.goto(`${BASE}/discover`);
  await page.waitForSelector("text=Who is the gift for?");
}

const chip = (page: Page, name: string) => page.getByTestId("recipient-chip").filter({ hasText: name });
const brief = (page: Page) => page.getByTestId("search-brief").first();
const storedId = (page: Page) => page.evaluate((k) => window.sessionStorage.getItem(k), KEY);

/** Choose a saved recipient, read the preview, and use it. */
async function useProfile(page: Page, name: string) {
  await chip(page, name).click();
  await expect(page.getByTestId("profile-preview")).toBeVisible();
  await page.getByTestId("profile-use").click();
  await expect(page.getByTestId("profile-active")).toBeVisible();
  await settled(page);
}

test.describe("recipient intelligence: saved profiles in the conversation", () => {
  test("anonymous visitors keep the ordinary experience: no saved-recipient interface, no profile calls", async ({ page }) => {
    const calls = recordCalls(page);
    await openDiscover(page);
    await expect(page.getByTestId("profile-panel")).toHaveCount(0);
    await say(page, "birthday gift for my sister under 2000, she likes painting");
    await expect(page.locator(LOG)).toContainText("birthday gift for my sister under 2000");
    await settled(page);
    expect(calls.filter((c) => (c.op ?? "").startsWith("profile_"))).toEqual([]);
    expect(await page.getByTestId("profile-panel").count()).toBe(0);
  });

  test("a signed-in person with no saved recipients sees nothing extra", async ({ page }) => {
    await signUp(page);
    await openDiscover(page);
    await expect(page.getByTestId("profile-panel")).toHaveCount(0);
  });

  test("choose a recipient, review exactly what will be used, then use it: nothing is applied until the person says so", async ({ page }) => {
    const { csrf } = await signUp(page);
    await saveMum(page, csrf);
    const calls = recordCalls(page);
    await openDiscover(page);
    await expect(page.getByTestId("profile-chooser")).toContainText("Gifting for someone you've saved?");
    await expect(page.getByTestId("profile-chooser")).toContainText("Nothing about a saved person is used until you choose them");

    await chip(page, "Mum").click();
    const preview = page.getByTestId("profile-preview");
    await expect(preview).toBeVisible();
    await expect(preview.getByRole("heading", { level: 2 })).toHaveText("Mum's saved profile");
    await expect(preview.getByRole("heading", { level: 2 })).toBeFocused(); // focus moves to the review, for keyboard and screen-reader users
    const details = page.getByTestId("profile-preview-details");
    await expect(details).toContainText("mother");
    await expect(details).toContainText("practical");
    await expect(details).toContainText("gardening");
    await expect(details).toContainText("reading");
    await expect(page.getByTestId("saved-exclusion")).toHaveText("Strong fragrances → scents");
    await expect(preview).toContainText("this gifting conversation only");
    await expect(preview).toContainText("not saved in your browser");
    await expect(preview).toContainText("occasion and budget are asked for fresh");
    // the preview is read-only: nothing was applied, and nothing private was shown
    expect(count(calls, "profile_preview")).toBe(1);
    expect(count(calls, "profile_apply")).toBe(0);
    await expect(brief(page)).toContainText("Your search brief will build up here");
    await expect(preview).not.toContainText("PRIVATE-NOTE");
    await expect(preview).not.toContainText("12345");

    await page.getByRole("button", { name: "Not this one" }).click();
    await expect(page.getByTestId("profile-preview")).toHaveCount(0);
    expect(count(calls, "profile_apply")).toBe(0);

    await useProfile(page, "Mum");
    expect(count(calls, "profile_apply")).toBe(1);
    await expect(page.getByTestId("profile-active").getByRole("heading", { level: 2 })).toBeFocused();
    await expect(page.locator(LOG)).toContainText("I'm using Mum's saved profile for this gifting conversation only");
    // the brief is pre-filled, but the occasion and budget are asked for, never assumed
    await expect(brief(page)).toContainText("mother");
    await expect(brief(page)).toContainText("gardening");
    await expect(brief(page)).toContainText("reading");
    await expect(brief(page)).toContainText("scents");
    await expect(page.getByTestId("saved-interests-note").first()).toContainText("Saved for Mum: gardening, reading");
    await expect(page.getByTestId("saved-exclusions-note").first()).toContainText("Saved dislike for Mum: scents");
    await expect(page.locator(LOG)).toContainText("What's the occasion?");
    await expect(page.getByTestId("budget-label")).toHaveCount(0);
  });

  test("saved dislikes filter real products AND generated ideas, and explanations call saved things saved", async ({ page }) => {
    const { csrf } = await signUp(page);
    await saveMum(page, csrf);
    await openDiscover(page);
    // 1) the SAME request without a profile does find fragrance products (so the next step proves something)
    await say(page, "birthday gift for my mother under 3000, she likes candles");
    await expect(page.locator(DIALOG)).toBeVisible({ timeout: 30_000 });
    await waitSettled(page);
    await page.keyboard.press("Escape");
    await expect(page.locator(DIALOG)).toHaveCount(0);
    await expect(page.getByRole("heading", { level: 3, name: SCENT_WORDS })).not.toHaveCount(0);
    // 2) now bring in Mum's saved profile: the brief is searched again and the saved dislike removes them
    await useProfile(page, "Mum");
    await expect(page.getByRole("heading", { level: 2, name: "Recommendations" })).toBeVisible();
    await expect(page.getByRole("heading", { level: 3, name: SCENT_WORDS })).toHaveCount(0); // real products
    expect(await page.locator('[data-testid="idea-card"] h3').allInnerTexts()).not.toEqual(expect.arrayContaining([expect.stringMatching(SCENT_WORDS)])); // generated ideas
    await expect(brief(page)).toContainText("Saved dislike for Mum: scents");
    // explanations: what truly came from the saved profile says so
    await expect(page.locator('[data-testid="ideas-section"]')).toContainText("Mum's saved interest in gardening");
    await expect(page.locator("main")).not.toContainText("PRIVATE-NOTE");
  });

  test("the brief stays editable: a removed saved chip is reported as removed, not claimed, and the current task is asked fresh", async ({ page }) => {
    const { csrf } = await signUp(page);
    await saveMum(page, csrf);
    await openDiscover(page);
    await useProfile(page, "Mum");
    await page.getByRole("button", { name: "Remove scents" }).first().click();
    await expect(page.getByTestId("profile-dropped")).toContainText("exclusion: scents");
    await expect(page.getByTestId("saved-exclusion")).toHaveText("Strong fragrances → scents"); // what was SAVED is still shown, flagged as removed
    await say(page, "birthday gift under 2000");
    await expect(page.locator(LOG)).toContainText("birthday gift under 2000");
    await settled(page);
    await expect(page.getByTestId("budget-label").first()).toContainText("2,000");
    await expect(brief(page)).toContainText("birthday");
  });

  test("remove the profile and carry on manually; what the person added themselves stays", async ({ page }) => {
    const { csrf } = await signUp(page);
    await saveMum(page, csrf);
    await openDiscover(page);
    await say(page, "a gift for my family, she likes chess");
    await expect(page.locator(LOG)).toContainText("she likes chess");
    await settled(page);
    await useProfile(page, "Mum");
    await expect(brief(page)).toContainText("gardening");
    await expect(brief(page)).toContainText("chess");
    await page.getByTestId("profile-remove").click();
    await expect(page.getByTestId("profile-chooser")).toBeVisible();
    await expect(page.locator(LOG)).toContainText("taken Mum's saved profile out of this conversation");
    await settled(page);
    await expect(brief(page)).not.toContainText("gardening");
    await expect(brief(page)).not.toContainText("scents");
    await expect(brief(page)).toContainText("chess");
    await say(page, "birthday gift under 1500"); // discovery carries on, manually
    await expect(page.locator(LOG)).toContainText("birthday gift under 1500");
    await settled(page);
    await expect(page.getByTestId("budget-label").first()).toContainText("1,500");
    await expect(page.getByTestId("profile-active")).toHaveCount(0);
  });

  test("switching to another recipient replaces the first one's preferences", async ({ page }) => {
    const { csrf } = await signUp(page);
    await saveMum(page, csrf);
    const dad = await account(page, csrf, "POST", "recipients", { name: "Dad", relationship: "Father", memory_enabled: true, traits: { minimalist: 0.8 } });
    await account(page, csrf, "POST", `recipients/${dad.id}/memories`, { kind: "likes", text: "cricket" });
    await openDiscover(page);
    await useProfile(page, "Mum");
    await expect(brief(page)).toContainText("gardening");
    await page.getByRole("button", { name: "Choose someone else" }).click();
    await chip(page, "Dad").click();
    await expect(page.getByTestId("profile-preview").getByRole("heading", { level: 2 })).toHaveText("Dad's saved profile");
    await page.getByTestId("profile-use").click();
    await expect(page.getByTestId("profile-active").getByRole("heading", { level: 2 })).toHaveText("Dad's saved profile");
    await settled(page);
    await expect(brief(page)).toContainText("cricket");
    await expect(brief(page)).toContainText("father");
    await expect(brief(page)).not.toContainText("gardening");
    await expect(brief(page)).not.toContainText("scents");
  });

  test("memory that is switched off is not used, and the preview says why", async ({ page }) => {
    const { csrf } = await signUp(page);
    await saveMum(page, csrf, { memory: false }); // no memory consent, no memories: only relationship and traits exist
    await openDiscover(page);
    await chip(page, "Mum").click();
    const note = page.getByTestId("profile-memory-note");
    await expect(note).toBeVisible();
    await expect(note).toContainText("memory is switched on");
    await expect(page.getByRole("link", { name: "Manage memory in your dashboard" })).toHaveAttribute("href", "/dashboard");
    await expect(page.getByTestId("saved-exclusion")).toHaveCount(0);
    await expect(page.getByTestId("profile-preview-details")).not.toContainText("gardening");
    await page.getByTestId("profile-use").click();
    await expect(page.getByTestId("profile-active")).toBeVisible();
    await settled(page);
    await expect(brief(page)).toContainText("mother");
    await expect(brief(page)).not.toContainText("gardening");
    await expect(brief(page)).not.toContainText("scents");
  });

  test("a refresh resumes a profile-based conversation with its profile, and the browser stores only the opaque id", async ({ page }) => {
    const { csrf, email } = await signUp(page);
    await saveMum(page, csrf);
    const calls = recordCalls(page);
    await openDiscover(page);
    await useProfile(page, "Mum");
    await say(page, "birthday gift under 3000");
    await expect(page.locator(DIALOG)).toBeVisible({ timeout: 30_000 });
    await waitSettled(page);
    await page.keyboard.press("Escape");
    await expect(page.locator(DIALOG)).toHaveCount(0);
    const id = await storedId(page);
    expect(id).toMatch(/^[A-Za-z0-9_-]{43}$/);

    await page.reload();
    await expect(page.getByTestId("profile-active")).toBeVisible({ timeout: 30_000 });
    await expect(page.getByTestId("profile-active").getByRole("heading", { level: 2 })).toHaveText("Mum's saved profile");
    await expect(brief(page)).toContainText("gardening");
    await expect(brief(page)).toContainText("scents");
    await expect(page.locator(DIALOG)).toHaveCount(0);
    expect(await storedId(page)).toBe(id);
    expect(count(calls, "start")).toBe(1);
    expect(count(calls, "resume")).toBe(1);
    // refining carries on in the same conversation, with the saved profile still in force
    await say(page, "make it more unusual");
    await expect(page.locator(LOG)).toContainText("make it more unusual");
    await settled(page);
    await expect(brief(page)).toContainText("scents");
    expect(count(calls, "start")).toBe(1);

    // nothing about the recipient is in any browser storage
    const stored = await page.evaluate(async () => ({
      session: Object.entries(window.sessionStorage),
      local: Object.entries(window.localStorage),
      idb: (await indexedDB.databases?.())?.length ?? 0,
      cookie: document.cookie,
    }));
    expect(stored.session.map(([k]) => k)).toEqual([KEY]);
    expect(stored.local).toEqual([]);
    expect(stored.idb).toBe(0);
    expect(stored.cookie).toBe(""); // the login and anonymous-session cookies are HttpOnly
    const readable = JSON.stringify({ keys: stored.session.map(([k]) => k), local: stored.local }).toLowerCase();
    for (const secret of ["mum", "gardening", "reading", "fragrance", "scents", "practical", "mother", email.toLowerCase(), "private-note"]) {
      expect(readable, secret).not.toContain(secret);
    }
  });

  test("signing out forgets the profile conversation: it cannot be resumed, even with its id", async ({ page }) => {
    const { csrf } = await signUp(page);
    await saveMum(page, csrf);
    await openDiscover(page);
    await useProfile(page, "Mum");
    const id = (await storedId(page)) as string;
    await account(page, csrf, "POST", "auth/logout");
    const gone = await page.request.post(`${BASE}/api/discover`, { data: { op: "resume", conversation_id: id }, headers: { origin: BASE } });
    expect(gone.status()).toBe(404);
    expect(JSON.stringify(await gone.json())).not.toContain("Mum");
    await page.reload();
    await expect(page.locator(LOG)).toContainText("Your earlier conversation has ended");
    await expect(page.locator(LOG)).not.toContainText("Mum");
    await expect(page.getByTestId("profile-panel")).toHaveCount(0); // signed out: the ordinary experience
    expect(await storedId(page)).not.toBe(id);
  });

  test("a different account in the same browser cannot reach the first account's profile conversation or its recipients", async ({ page }) => {
    const a = await signUp(page);
    const mum = await saveMum(page, a.csrf);
    await openDiscover(page);
    await useProfile(page, "Mum");
    const id = (await storedId(page)) as string;
    // a second account signs in on this same browser WITHOUT the first signing out (the first conversation is still alive in memory)
    const b = await signUp(page);
    const resume = await page.request.post(`${BASE}/api/discover`, { data: { op: "resume", conversation_id: id }, headers: { origin: BASE } });
    expect(resume.status()).toBe(404);
    expect(JSON.stringify(await resume.json())).not.toMatch(/Mum|gardening/);
    // B cannot preview or apply A's recipient either: not found, exactly like a recipient that does not exist
    const cid = (await (await page.request.post(`${BASE}/api/discover`, { data: { op: "start" }, headers: { origin: BASE } })).json()).conversation_id as string;
    const peek = await page.request.post(`${BASE}/api/discover`, { data: { op: "profile_preview", recipient_id: mum.id }, headers: { origin: BASE, "x-csrf-token": b.csrf } });
    const ghost = await page.request.post(`${BASE}/api/discover`, { data: { op: "profile_preview", recipient_id: "doesnotexist" }, headers: { origin: BASE, "x-csrf-token": b.csrf } });
    expect(peek.status()).toBe(404);
    expect(await peek.json()).toEqual(await ghost.json());
    const use = await page.request.post(`${BASE}/api/discover`, { data: { op: "profile_apply", conversation_id: cid, recipient_id: mum.id }, headers: { origin: BASE, "x-csrf-token": b.csrf } });
    expect(use.status()).toBe(404);
    expect(JSON.stringify(await use.json())).not.toContain("Mum");
    // in the page, B sees none of A's recipients
    await page.reload();
    await expect(page.locator(LOG)).toContainText("Your earlier conversation has ended");
    await expect(page.getByTestId("profile-panel")).toHaveCount(0);
  });

  test("the profile operations refuse a signed-out caller, a cross-site caller and a missing CSRF token", async ({ page, request }) => {
    const { csrf } = await signUp(page);
    const mum = await saveMum(page, csrf);
    await openDiscover(page);
    const cid = (await page.evaluate((k) => window.sessionStorage.getItem(k), KEY)) as string;
    const post = (ctx: typeof request, data: object, headers: Record<string, string>) => ctx.post(`${BASE}/api/discover`, { data, headers });
    // signed out (a brand-new request context has no cookies)
    const out = await post(request, { op: "profile_preview", recipient_id: mum.id }, { origin: BASE });
    expect(out.status()).toBe(401);
    expect((await out.json()).code).toBe("unauthenticated");
    // cross-site: the browser's cookies are sent, but the request does not come from this site
    const cross = await post(page.request as unknown as typeof request, { op: "profile_apply", conversation_id: cid, recipient_id: mum.id }, { origin: "https://evil.example", "x-csrf-token": csrf });
    expect(cross.status()).toBe(403);
    expect((await cross.json()).code).toBe("csrf_failed");
    // same site, signed in, but no CSRF token: the API refuses
    const noToken = await post(page.request as unknown as typeof request, { op: "profile_apply", conversation_id: cid, recipient_id: mum.id }, { origin: BASE });
    expect(noToken.status()).toBe(403);
    // an account id supplied by the client is ignored by the proxy (only recipient_id is forwarded) and the API refuses unknown fields
    const sneaky = await post(page.request as unknown as typeof request, { op: "profile_preview", recipient_id: mum.id, user_id: "someone-else" }, { origin: BASE });
    expect(sneaky.status()).toBe(200);
    expect(JSON.stringify(await sneaky.json())).not.toContain("someone-else");
    // malformed ids never reach the API
    for (const recipient_id of ["", "a b", "x".repeat(65), "../x"]) {
      expect((await post(page.request as unknown as typeof request, { op: "profile_preview", recipient_id }, { origin: BASE })).status(), recipient_id).toBe(422);
    }
  });

  test("on a phone: the saved-recipient flow fits the screen and stays usable", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    const { csrf } = await signUp(page);
    await saveMum(page, csrf);
    await openDiscover(page);
    await chip(page, "Mum").click();
    await expect(page.getByTestId("profile-preview")).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    for (const b of [page.getByTestId("profile-use"), page.getByRole("button", { name: "Not this one" })]) {
      const box = await b.boundingBox();
      expect(box?.height ?? 0).toBeGreaterThanOrEqual(36); // a comfortable touch target
    }
    await page.getByTestId("profile-use").click();
    await expect(page.getByTestId("profile-active")).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    await expect(page.locator(MESSAGE)).toBeEnabled();
  });
});
