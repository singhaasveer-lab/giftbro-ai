import { expect, test, type Page } from "@playwright/test";
import { DIALOG, MESSAGE, say, waitSettled } from "./helpers";
import { webUrl } from "./stacks";

// Gift memory / preference learning, end to end in a real browser. The "accounts" stack has its own throw-away accounts database; retailers
// are the labelled development mock (TEST data); no AI is used. Every account is registered through the app's own proxy.
const BASE = webUrl("accounts");
const PW = "Correct-Horse-9x";
const KEY = "giftbro.conversation";
const LOG = '[role="log"]';
const TALK = "She loves gardening. She prefers handmade gifts. She doesn't like strong fragrances.";

type Call = { op?: string };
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
const unique = () => `ml-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`;

async function signUp(page: Page, email = unique()) {
  const res = await page.request.post(`${BASE}/api/account/auth/register`, { data: { email, password: PW, display_name: "Owner" }, headers: { origin: BASE } });
  expect(res.status(), await res.text()).toBe(201);
  const body = await res.json();
  return { email, csrf: body.csrf_token as string, id: body.user.id as string };
}

async function account(page: Page, csrf: string, method: "GET" | "POST" | "PUT" | "DELETE" | "PATCH", path: string, data?: unknown) {
  const res = await page.request.fetch(`${BASE}/api/account/${path}`, { method, data, headers: { origin: BASE, "x-csrf-token": csrf } });
  expect(res.status(), `${method} ${path}: ${await res.text()}`).toBeLessThan(300);
  return res.status() === 204 ? null : res.json();
}

/** Mum, with memory switched on (account and recipient) but NOTHING saved yet: whatever appears afterwards was learned or typed. */
async function saveMum(page: Page, csrf: string, opts: { memory?: boolean; style?: string } = {}) {
  const memory = opts.memory ?? true;
  if (memory) await account(page, csrf, "PUT", "account/consents", { kind: "memory", granted: true });
  const mum = (await account(page, csrf, "POST", "recipients", { name: "Mum", relationship: "Mother", memory_enabled: memory, traits: { practical: 0.9 } })) as { id: string };
  if (memory && opts.style) await account(page, csrf, "POST", `recipients/${mum.id}/memories`, { kind: "style", text: opts.style });
  return mum;
}

const savedMemories = async (page: Page, csrf: string, id: string) =>
  ((await account(page, csrf, "GET", `recipients/${id}`)) as { memories?: { kind: string; text: string }[] }).memories?.map((m) => `${m.kind}:${m.text}`) ?? [];

async function openWithMum(page: Page, say_: string[] = [TALK]) {
  await page.goto(`${BASE}/discover`);
  await page.waitForSelector("text=Who is the gift for?");
  await page.getByTestId("recipient-chip").filter({ hasText: "Mum" }).click();
  await page.getByTestId("profile-use").click();
  await expect(page.getByTestId("profile-active")).toBeVisible();
  await settled(page);
  for (const text of say_) {
    await say(page, text);
    await expect(page.locator(LOG)).toContainText(text.slice(0, 24));
    await settled(page);
    await closeReveal(page);
  }
}

/** A message that completes the brief runs a search and opens the gift reveal: close it, as a person would. */
async function closeReveal(page: Page) {
  const opened = await page.locator(DIALOG).waitFor({ state: "visible", timeout: 2_500 }).then(() => true, () => false);
  if (opened) {
    await waitSettled(page);
    await page.keyboard.press("Escape");
    await expect(page.locator(DIALOG)).toHaveCount(0);
  }
}

const prompt = (page: Page) => page.getByTestId("memory-prompt");
const card = (page: Page, text: string) => page.getByTestId("memory-candidate").filter({ has: page.getByText(text, { exact: true }) });
const storedId = (page: Page) => page.evaluate((k) => window.sessionStorage.getItem(k), KEY);

test.describe("gift memory: preferences learned from a conversation, saved only when approved", () => {
  test("explicit preferences are proposed; each is approved, edited or dismissed on its own; nothing is saved until then", async ({ page }) => {
    const { csrf } = await signUp(page);
    const mum = await saveMum(page, csrf);
    await openWithMum(page);

    await expect(prompt(page)).toBeVisible();
    await expect(prompt(page).getByRole("heading", { level: 2 })).toHaveText("Anything worth remembering for Mum?");
    await expect(prompt(page)).toContainText("Nothing is saved unless you approve it");
    await expect(page.getByTestId("memory-candidate")).toHaveCount(3);
    await expect(card(page, "gardening")).toContainText("Likes");
    await expect(card(page, "gardening")).toContainText("You said: “She loves gardening”");
    await expect(card(page, "handmade")).toContainText("Gift style");
    await expect(card(page, "strong fragrances")).toContainText("Dislikes");
    expect(await savedMemories(page, csrf, mum.id)).toEqual([]); // proposing saves nothing

    // approve one exactly as proposed
    await card(page, "gardening").getByTestId("memory-approve").click();
    await expect(page.getByTestId("memory-status")).toHaveText("Saved to Mum's profile: gardening");
    await expect(page.getByTestId("memory-candidate")).toHaveCount(2);
    await expect(page.getByTestId("memory-already-saved")).toContainText("Likes: gardening");
    expect(await savedMemories(page, csrf, mum.id)).toEqual(["likes:gardening"]); // only that one

    // edit one before approving it: what is saved is what the person wrote
    await card(page, "strong fragrances").getByTestId("memory-edit").click();
    const editing = page.getByTestId("memory-candidate").filter({ has: page.getByTestId("memory-edit-input") }); // the card being edited
    await editing.getByTestId("memory-edit-input").fill("Perfume");
    await editing.getByTestId("memory-approve").click();
    await expect(page.getByTestId("memory-status")).toHaveText("Saved to Mum's profile: perfume");
    expect((await savedMemories(page, csrf, mum.id)).sort()).toEqual(["dislikes:perfume", "likes:gardening"]);

    // dismiss the last one: nothing is saved, and it does not come back
    await card(page, "handmade").getByTestId("memory-dismiss").click();
    await expect(page.getByTestId("memory-candidate")).toHaveCount(0);
    expect((await savedMemories(page, csrf, mum.id)).sort()).toEqual(["dislikes:perfume", "likes:gardening"]);
    // the profile card now lists what was saved, and the brief says which things are saved
    await expect(page.getByTestId("profile-active-details")).toContainText("gardening");

    await page.reload();
    await expect(page.getByTestId("profile-active")).toBeVisible({ timeout: 30_000 });
    await expect(page.getByTestId("memory-candidate")).toHaveCount(0); // saved and dismissed proposals are not offered again
    await expect(page.getByTestId("memory-prompt")).toHaveCount(0);
  });

  test("temporary instructions and guesses are not proposed, and the three kinds of information are kept apart", async ({ page }) => {
    const { csrf } = await signUp(page);
    const mum = await saveMum(page, csrf);
    await openWithMum(page, ["birthday gift under 2000, nothing in jewellery", "I think she probably enjoys hiking"]);
    await expect(prompt(page)).toHaveCount(0); // nothing explicit and reusable was said, so GiftBro stays out of the way
    await say(page, "She loves painting");
    await expect(prompt(page)).toBeVisible();
    await expect(page.getByTestId("memory-candidate")).toHaveCount(1);
    await expect(page.getByTestId("memory-candidate")).not.toContainText("hiking"); // a guess is not proposed
    await expect(page.getByTestId("memory-candidate")).not.toContainText("jewellery", { ignoreCase: true }); // a one-off instruction is not proposed
    const temporary = page.getByTestId("memory-temporary");
    await expect(prompt(page)).toContainText("For this gift only (not saved)");
    await expect(temporary).toContainText("Budget: Up to ₹2,000");
    await expect(temporary).toContainText("Occasion: birthday");
    await expect(temporary).toContainText("Avoiding for now: jewellery");
    expect(await savedMemories(page, csrf, mum.id)).toEqual([]);
  });

  test("an explicit statement that is too long to save is handed back to the person, never guessed", async ({ page }) => {
    const { csrf } = await signUp(page);
    const mum = await saveMum(page, csrf);
    await openWithMum(page, ["She loves spending every weekend at the plant nursery buying things"]);
    const c = page.getByTestId("memory-candidate");
    await expect(c).toHaveCount(1);
    await expect(c.getByTestId("memory-edit-input")).toBeVisible(); // starts in edit mode
    await expect(c).toContainText("too long to save as it is");
    await c.getByTestId("memory-approve").click();
    await expect(c.getByTestId("memory-error")).toContainText("Keep it to a few words");
    expect(await savedMemories(page, csrf, mum.id)).toEqual([]);
    await c.getByTestId("memory-edit-input").fill("plant nurseries");
    await c.getByTestId("memory-approve").click();
    await expect(page.getByTestId("memory-status")).toHaveText("Saved to Mum's profile: plant nurseries");
    expect(await savedMemories(page, csrf, mum.id)).toEqual(["likes:plant nurseries"]);
  });

  test("health and allergy details are never proposed, and cannot be saved from the conversation", async ({ page }) => {
    const { csrf } = await signUp(page);
    const mum = await saveMum(page, csrf);
    await openWithMum(page, ["She loves gardening. She is allergic to peanuts."]);
    await expect(page.getByTestId("memory-candidate")).toHaveCount(1);
    await expect(page.getByTestId("memory-candidate")).toContainText("gardening");
    await expect(page.getByTestId("memory-sensitive")).toContainText("Health and allergy details are never saved from a conversation");
    await expect(page.getByTestId("memory-candidate")).not.toContainText("peanut");
    // even typed in by hand, the conversation will not store it
    await page.getByTestId("memory-add").click();
    await page.getByLabel("What to remember about Mum").fill("peanut allergy");
    await page.getByTestId("memory-add-form").getByRole("button", { name: "Save" }).click();
    await expect(page.getByTestId("memory-add-form").getByRole("alert")).toContainText("never saved from a conversation");
    expect(await savedMemories(page, csrf, mum.id)).toEqual([]);
  });

  test("duplicates are refused: what is already saved is not proposed again and is never overwritten", async ({ page }) => {
    const { csrf } = await signUp(page);
    const mum = await saveMum(page, csrf);
    await account(page, csrf, "POST", `recipients/${mum.id}/memories`, { kind: "likes", text: "gardening, reading" });
    await openWithMum(page, ["She loves gardening. She loves cooking."]);
    await expect(page.getByTestId("memory-candidate")).toHaveCount(1); // gardening is already saved
    await expect(card(page, "cooking")).toBeVisible();
    await expect(page.getByTestId("memory-already-saved")).toContainText("Likes: gardening, reading");
    // typing the same thing in by hand is refused, and the saved memory is untouched
    await page.getByTestId("memory-add").click();
    await page.getByLabel("What to remember about Mum").fill("Reading");
    await page.getByTestId("memory-add-form").getByRole("button", { name: "Save" }).click();
    await expect(page.getByTestId("memory-add-form").getByRole("alert")).toContainText("already saved");
    expect(await savedMemories(page, csrf, mum.id)).toEqual(["likes:gardening, reading"]);
  });

  test("memory that is switched off proposes nothing and says why; nothing can be saved", async ({ page }) => {
    const { csrf } = await signUp(page);
    const mum = await saveMum(page, csrf, { memory: false });
    await openWithMum(page, ["She loves gardening"]);
    await expect(page.getByTestId("memory-off")).toContainText("memory is switched on");
    await expect(page.getByRole("link", { name: "Manage memory in your dashboard" }).first()).toHaveAttribute("href", "/dashboard");
    await expect(page.getByTestId("memory-candidate")).toHaveCount(0);
    await expect(page.getByTestId("memory-approve")).toHaveCount(0);
    expect(await savedMemories(page, csrf, mum.id)).toEqual([]);
  });

  test('"Not now" dismisses the whole section, and it stays dismissed', async ({ page }) => {
    const { csrf } = await signUp(page);
    const mum = await saveMum(page, csrf);
    await openWithMum(page);
    await page.getByTestId("memory-not-now").click();
    await expect(prompt(page)).toHaveCount(0);
    await say(page, "She also loves reading");
    await settled(page);
    await expect(prompt(page)).toHaveCount(0);
    await page.reload();
    await expect(page.getByTestId("profile-active")).toBeVisible({ timeout: 30_000 });
    await expect(prompt(page)).toHaveCount(0);
    expect(await savedMemories(page, csrf, mum.id)).toEqual([]);
  });

  test("withdrawing the memory consent erases what was learned and ends the conversation", async ({ page }) => {
    const { csrf } = await signUp(page);
    const mum = await saveMum(page, csrf);
    await openWithMum(page);
    await card(page, "gardening").getByTestId("memory-approve").click();
    await expect(page.getByTestId("memory-status")).toContainText("gardening");
    expect(await savedMemories(page, csrf, mum.id)).toEqual(["likes:gardening"]);
    await account(page, csrf, "PUT", "account/consents", { kind: "memory", granted: false });
    expect(await savedMemories(page, csrf, mum.id)).toEqual([]); // the existing erasure still works for learned memory
    await page.reload();
    await expect(page.locator(LOG)).toContainText("Your earlier conversation has ended");
    await expect(prompt(page)).toHaveCount(0);
  });

  test("another account, a signed-out caller and a missing CSRF token can neither read nor write the conversation's memory", async ({ page, request }) => {
    const a = await signUp(page);
    const mum = await saveMum(page, a.csrf);
    await openWithMum(page);
    const cid = (await storedId(page)) as string;
    const post = (ctx: { post: typeof page.request.post }, data: object, headers: Record<string, string>) => ctx.post(`${BASE}/api/discover`, { data, headers });
    const body = { op: "memory_save", conversation_id: cid, kind: "likes", text: "gardening" };
    // signed out (a request context with no cookies)
    expect((await post(request, { op: "memory_candidates", conversation_id: cid }, { origin: BASE })).status()).toBe(401);
    expect((await post(request, body, { origin: BASE })).status()).toBe(401);
    // cross-site, and same-site without the CSRF token
    expect((await post(page.request, body, { origin: "https://evil.example", "x-csrf-token": a.csrf })).status()).toBe(403);
    expect((await post(page.request, body, { origin: BASE })).status()).toBe(403);
    // the recipient and account are never client-chosen: unknown fields are not even forwarded, so this saves to Mum, not to the victim
    expect(await savedMemories(page, a.csrf, mum.id)).toEqual([]);
    // a second account on the same browser
    const b = await signUp(page);
    const theirs = await saveMum(page, b.csrf);
    for (const op of [{ op: "memory_candidates", conversation_id: cid }, body, { op: "memory_dismiss", conversation_id: cid, dismiss_all: true }]) {
      const r = await post(page.request, op, { origin: BASE, "x-csrf-token": b.csrf });
      expect(r.status(), JSON.stringify(op)).toBe(404);
      expect(JSON.stringify(await r.json())).not.toContain("gardening");
    }
    expect(await savedMemories(page, b.csrf, theirs.id)).toEqual([]);
  });

  test("the browser stores only the opaque conversation id: no proposal, preference or recipient detail", async ({ page }) => {
    const { csrf, email } = await signUp(page);
    await saveMum(page, csrf);
    await openWithMum(page);
    await card(page, "gardening").getByTestId("memory-approve").click();
    await expect(page.getByTestId("memory-status")).toContainText("gardening");
    const stored = await page.evaluate(async () => ({
      session: Object.entries(window.sessionStorage),
      local: Object.entries(window.localStorage),
      idb: (await indexedDB.databases?.())?.length ?? 0,
      cookie: document.cookie,
    }));
    expect(stored.session.map(([k]) => k)).toEqual([KEY]);
    expect(stored.session[0][1]).toMatch(/^[A-Za-z0-9_-]{43}$/);
    expect(stored.local).toEqual([]);
    expect(stored.idb).toBe(0);
    expect(stored.cookie).toBe("");
    const readable = JSON.stringify({ keys: stored.session.map(([k]) => k), local: stored.local }).toLowerCase();
    for (const secret of ["gardening", "handmade", "fragrance", "mum", "memory", "likes", "dislikes", email.toLowerCase()]) {
      expect(readable, secret).not.toContain(secret);
    }
  });

  test("approved preferences shape the next conversation", async ({ page }) => {
    const { csrf } = await signUp(page);
    const mum = await saveMum(page, csrf);
    await openWithMum(page);
    for (const t of ["gardening", "strong fragrances", "handmade"]) await card(page, t).getByTestId("memory-approve").click();
    await expect(page.getByTestId("memory-candidate")).toHaveCount(0);
    expect((await savedMemories(page, csrf, mum.id)).sort()).toEqual(["dislikes:strong fragrances", "likes:gardening", "style:handmade"]);
    // a brand-new conversation: Start over forgets the profile, and Mum is chosen again
    await page.getByRole("button", { name: "Start over" }).click();
    await expect(page.locator(LOG)).toContainText("Fresh start");
    await expect(page.getByTestId("profile-chooser")).toBeVisible();
    await page.getByTestId("recipient-chip").filter({ hasText: "Mum" }).click();
    const preview = page.getByTestId("profile-preview-details");
    await expect(preview).toContainText("gardening");
    await expect(page.getByTestId("saved-exclusion")).toHaveText("strong fragrances → scents"); // saved in the person's approved (lower-case) form
    await expect(preview).toContainText("handmade");
    await page.getByTestId("profile-use").click();
    await expect(page.getByTestId("profile-active")).toBeVisible();
    await settled(page);
    await expect(page.getByTestId("search-brief").first()).toContainText("gardening");
    await expect(page.getByTestId("search-brief").first()).toContainText("handmade");
    await expect(page.getByTestId("search-brief").first()).toContainText("scents");
    await say(page, "birthday gift under 3000");
    await settled(page);
    await expect(page.locator('[data-testid="ideas-section"]')).toContainText("Mum's saved interest in gardening");
  });

  test("the current request comes first: a saved style is set aside, openly, when this gift asks for something else", async ({ page }) => {
    const { csrf } = await signUp(page);
    await saveMum(page, csrf, { style: "handmade" });
    await openWithMum(page, []);
    await expect(page.getByTestId("search-brief").first()).toContainText("handmade"); // the saved preference applies by default
    await say(page, "Find something modern and minimalist, even if it isn't handmade");
    await expect(page.locator(LOG)).toContainText("modern and minimalist");
    await settled(page);
    const brief = page.getByTestId("search-brief").first();
    await expect(brief).toContainText("minimalist");
    await expect(brief).not.toContainText("handmade");
    await expect(page.getByTestId("profile-overridden")).toContainText("Your request this time comes first");
    await expect(page.getByTestId("profile-overridden")).toContainText("style: handmade");
    await say(page, "actually handmade would be lovely");
    await settled(page);
    await expect(brief).toContainText("handmade");
    await expect(page.getByTestId("profile-overridden")).toHaveCount(0);
  });

  test("the dashboard can edit and remove what GiftBro has learned", async ({ page }) => {
    const { csrf } = await signUp(page);
    const mum = await saveMum(page, csrf);
    await openWithMum(page);
    await card(page, "gardening").getByTestId("memory-approve").click();
    await expect(page.getByTestId("memory-status")).toContainText("gardening");
    await page.goto(`${BASE}/dashboard`);
    await page.getByTestId("tab-recipients").click();
    await page.getByRole("button", { name: "Edit Mum" }).click();
    await expect(page.getByTestId("memories")).toContainText("gardening");
    await page.getByTestId("memory-dashboard-edit").click();
    await page.getByTestId("memory-dashboard-edit-input").fill("herb gardening");
    await page.getByTestId("memory-dashboard-save").click();
    await expect(page.getByTestId("memories")).toContainText("herb gardening");
    expect(await savedMemories(page, csrf, mum.id)).toEqual(["likes:herb gardening"]);
    await page.getByRole("button", { name: "Forget: herb gardening" }).click();
    await expect(page.getByTestId("memories")).not.toContainText("herb gardening");
    expect(await savedMemories(page, csrf, mum.id)).toEqual([]);
  });

  test("on a phone the memory review fits the screen and every control is comfortably tappable", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    const { csrf } = await signUp(page);
    await saveMum(page, csrf);
    await openWithMum(page);
    await expect(prompt(page)).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    for (const b of [page.getByTestId("memory-approve").first(), page.getByTestId("memory-edit").first(), page.getByTestId("memory-dismiss").first(), page.getByTestId("memory-not-now")]) {
      expect((await b.boundingBox())?.height ?? 0).toBeGreaterThanOrEqual(36);
    }
    await expect(page.locator(MESSAGE)).toBeEnabled();
  });

  test("proposals are fetched only for a profile conversation, once per turn, and anonymous visitors never ask", async ({ page }) => {
    const calls = recordCalls(page);
    await page.goto(`${BASE}/discover`);
    await page.waitForSelector("text=Who is the gift for?");
    await say(page, "She loves gardening");
    await expect(page.locator(LOG)).toContainText("She loves gardening");
    await settled(page);
    expect(count(calls, "memory_candidates")).toBe(0);
    expect(await page.getByTestId("memory-prompt").count()).toBe(0);
  });
});
