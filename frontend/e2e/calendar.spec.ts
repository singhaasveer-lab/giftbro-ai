import { expect, test, type Page } from "@playwright/test";
import { addDays, formatDate, parts, todayLocal } from "../lib/calendar";
import { MONTH_NAMES, api, closeReveal, makeMum, settled, signUp } from "./account-helpers";
import { webUrl } from "./stacks";

// The gift calendar end to end: occasions, explicit use of saved birthdays, in-app reminders, and the path from a reminder to a recorded gift.
// The "accounts" stack has its own throw-away accounts database; retailers are the labelled development mock; no AI or notification service.
const BASE = webUrl("accounts");
const today = () => todayLocal();
const birthdayIn = (n: number) => addDays(today(), n).slice(5);
const calendar = (page: Page) => page.goto(`${BASE}/dashboard?tab=calendar`);

test.describe("date rules in the browser", () => {
  test("recurrence, 29 February and month keyboard moves are date-only", async () => {
    const c = await import("../lib/calendar");
    expect(c.occurrenceIn(2027, 2, 29)).toBe("2027-02-28");
    expect(c.occurrenceIn(2028, 2, 29)).toBe("2028-02-29");
    expect(c.occurrences({ month: 2, day: 29, year: null, recurring: true }, "2027-01-01", "2028-12-31")).toEqual(["2027-02-28", "2028-02-29"]);
    expect(c.occurrences({ month: 5, day: 1, year: 2028, recurring: true }, "2026-01-01", "2028-12-31")).toEqual(["2028-05-01"]);
    expect(c.occurrences({ month: 5, day: 1, year: 2027, recurring: false }, "2026-01-01", "2029-12-31")).toEqual(["2027-05-01"]);
    expect(c.gridMove("2027-03-31", "PageUp")).toBe("2027-02-28");
    expect(c.gridMove("2027-12-31", "ArrowRight")).toBe("2028-01-01");
    expect(c.gridMove("2027-03-10", "Home")).toBe("2027-03-08"); // Monday
    expect(c.gridMove("2027-03-10", "End")).toBe("2027-03-14");
    expect(c.monthWeeks(2028, 2).flat().filter(Boolean)).toHaveLength(29);
  });

  test("a birthday does not move in a timezone far from UTC", async ({ browser }) => {
    for (const timezoneId of ["Pacific/Kiritimati", "Pacific/Pago_Pago", "Asia/Kolkata"]) {
      const ctx = await browser.newContext({ timezoneId });
      const page = await ctx.newPage();
      const { csrf } = await signUp(page);
      const local = await page.evaluate(() => {
        const d = new Date();
        return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
      });
      const date = addDays(local, 3);
      await api(page, csrf, "POST", "occasions", { title: "Zone test", date, recurring: false });
      await calendar(page);
      const card = page.getByTestId("next-7").getByTestId("occasion-card").filter({ hasText: "Zone test" });
      await expect(card.getByTestId("occasion-card-when")).toContainText(`${formatDate(date)} (in 3 days)`);
      await ctx.close();
    }
  });
});

test.describe("occasions", () => {
  test("empty state, validation with focus, create, edit, filter, views, past and delete", async ({ page }) => {
    const { csrf } = await signUp(page);
    const m = await makeMum(page, csrf);
    await calendar(page);
    await expect(page.getByTestId("calendar-empty")).toContainText("Nothing is added for you");
    await expect(page.getByTestId("birthday-offers")).toHaveCount(0);

    await page.getByTestId("occasion-add").click();
    await page.getByTestId("occasion-save").click();
    const title = page.getByTestId("occasion-title");
    await expect(title).toBeFocused();
    await expect(title).toHaveAttribute("aria-invalid", "true");
    await expect(page.getByRole("alert").filter({ hasText: "Give the occasion a name" })).toBeVisible();
    await title.fill("Wedding anniversary");
    await page.getByTestId("occasion-save").click();
    await expect(page.getByTestId("occasion-date")).toBeFocused();
    await page.getByTestId("occasion-kind").selectOption("anniversary");
    await page.getByTestId("occasion-recipient").selectOption(m.id);
    await page.getByTestId("occasion-date").fill(addDays(today(), 3));
    for (const n of [7, 1]) await expect(page.getByTestId(`remind-${n}`)).not.toBeChecked(); // nothing is chosen for the person
    await page.getByTestId("remind-7").check();
    await page.getByTestId("remind-1").check();
    await page.getByTestId("occasion-save").click();
    await expect(page.getByTestId("calendar-status")).toHaveText("Occasion added.");
    const first = page.getByTestId("next-7").getByTestId("occasion-card");
    await expect(first).toContainText("Wedding anniversary");
    await expect(first).toContainText("in 3 days");
    await expect(first).toContainText("for Mum");
    await expect(first).toContainText("Reminders: 7, 1 days before");

    await api(page, csrf, "POST", "occasions", { title: "Diwali", kind: "festival", date: addDays(today(), 20), recurring: false });
    await api(page, csrf, "POST", "occasions", { title: "Old milestone", kind: "milestone", date: addDays(today(), -500), recurring: false });
    await api(page, csrf, "POST", "occasions", { title: "Leap party", date: "2024-02-29", recurring: true });
    await page.reload();
    await expect(page.getByTestId("next-30")).toContainText("Diwali");
    await page.getByTestId("calendar-filter-kind").selectOption("festival");
    await expect(page.getByTestId("calendar-count")).toHaveText("1 of 4 occasions shown");
    await expect(page.getByTestId("next-7").getByTestId("occasion-card")).toHaveCount(0);
    await page.getByTestId("calendar-filter-kind").selectOption("");
    await page.getByTestId("calendar-filter-recipient").selectOption(m.id);
    await expect(page.getByTestId("calendar-count")).toHaveText("1 of 4 occasions shown");
    await page.getByTestId("calendar-filter-recipient").selectOption("");

    await page.getByTestId("cal-tab-timeline").click();
    await expect(page.getByTestId("calendar-timeline")).toContainText("Leap party");
    await page.getByTestId("cal-tab-past").click();
    await expect(page.getByTestId("past-list")).toContainText("Old milestone");

    await page.getByTestId("cal-tab-upcoming").click();
    await page.getByRole("button", { name: "Edit Wedding anniversary" }).click();
    await page.getByTestId("occasion-title").fill("Anniversary dinner");
    await page.getByTestId("occasion-active").uncheck();
    await page.getByTestId("occasion-save").click();
    await expect(page.getByTestId("occasion-card").filter({ hasText: "Anniversary dinner" })).toContainText("Paused");

    await page.getByRole("button", { name: "Delete Diwali" }).click();
    await expect(page.getByRole("group", { name: "Delete Diwali" }).getByRole("button", { name: "No" })).toBeFocused();
    await page.getByRole("button", { name: "Yes, delete Diwali" }).click();
    await expect(page.getByTestId("calendar-status")).toHaveText("Deleted “Diwali”.");
    await expect(page.getByRole("heading", { name: "Gift calendar" })).toBeFocused();
    await expect(page.getByTestId("occasion-card").filter({ hasText: "Diwali" })).toHaveCount(0);
  });

  test("the month view shows occasions in words and moves with the keyboard", async ({ page }) => {
    const { csrf } = await signUp(page);
    await api(page, csrf, "POST", "occasions", { title: "Today thing", date: today(), recurring: false });
    await calendar(page);
    await page.getByTestId("cal-tab-month").click();
    const grid = page.getByTestId("month-grid");
    const day = (d: string) => grid.locator(`[data-date="${d}"]`);
    await expect(day(today())).toHaveAttribute("aria-current", "date");
    await expect(day(today())).toHaveAccessibleName(new RegExp(`${formatDate(today())}, today, 1 occasion: Today thing`));
    await expect(grid.locator('button[tabindex="0"]')).toHaveCount(1); // one tab stop
    await day(today()).focus();
    await page.keyboard.press("ArrowRight");
    await expect(day(addDays(today(), 1))).toBeFocused();
    await expect(page.getByTestId("month-selected")).toContainText("no occasions");
    await page.keyboard.press("ArrowDown");
    await expect(day(addDays(today(), 8))).toBeFocused();
    await page.keyboard.press("ArrowUp");
    await page.keyboard.press("ArrowLeft");
    await expect(page.getByTestId("month-selected")).toContainText("Today thing");
    const before = await page.getByTestId("month-title").innerText();
    await page.keyboard.press("PageDown");
    await expect(page.getByTestId("month-title")).not.toHaveText(before);
    await expect(grid.locator("button:focus")).toHaveCount(1);
    await page.keyboard.press("PageUp");
    await expect(page.getByTestId("month-title")).toHaveText(`${MONTH_NAMES[parts(today()).m - 1]} ${parts(today()).y}`);
  });

  test("another account and signed-out callers get nothing", async ({ page, browser }) => {
    const a = await signUp(page);
    const o = (await api(page, a.csrf, "POST", "occasions", { title: "Private day", date: addDays(today(), 2) })) as { id: string };
    const ctx = await browser.newContext();
    const other = await ctx.newPage();
    const b = await signUp(other);
    for (const [method, path, data] of [["GET", `occasions/${o.id}`, undefined], ["PATCH", `occasions/${o.id}`, { title: "x" }], ["DELETE", `occasions/${o.id}`, undefined], ["POST", `occasions/${o.id}/reminder`, { action: "handled", occurrence_date: addDays(today(), 2) }]] as const) {
      const res = await other.request.fetch(`${BASE}/api/account/${path}`, { method, data, headers: { origin: BASE, "x-csrf-token": b.csrf } });
      expect(res.status(), `${method} ${path}`).toBe(404);
    }
    await other.goto(`${BASE}/discover?plan=${o.id}`);
    await settled(other);
    await expect(other.getByTestId("plan-offer")).toHaveCount(0);
    await expect(other.locator("body")).not.toContainText("Private day");
    const anon = await browser.newContext();
    for (const path of ["occasions", "reminders", `occasions/${o.id}`]) expect((await anon.request.get(`${BASE}/api/account/${path}`)).status()).toBe(401);
    const noToken = await page.request.post(`${BASE}/api/account/occasions`, { data: { title: "x", date: today() }, headers: { origin: BASE } });
    expect(noToken.status()).toBe(403);
    await ctx.close();
    await anon.close();
  });
});

test.describe("reminders", () => {
  test("off until turned on; snooze, dismiss and handled; withdrawal stops them", async ({ page }) => {
    const { csrf } = await signUp(page);
    for (const [title, days] of [["Snooze me", 5], ["Dismiss me", 6], ["Handle me", 2]] as const) await api(page, csrf, "POST", "occasions", { title, date: addDays(today(), days), remind_days: [7] });
    await page.goto(`${BASE}/dashboard`);
    await expect(page.getByTestId("reminders-off")).toContainText("Nothing is e-mailed or pushed");
    await expect(page.getByTestId("reminder")).toHaveCount(0);
    await page.getByTestId("reminders-enable").click();
    await expect(page.getByTestId("reminder")).toHaveCount(3);
    await expect(page.getByTestId("reminder").first()).toContainText("your 7-day reminder");

    const card = (t: string) => page.getByTestId("reminder").filter({ hasText: t });
    await card("Snooze me").getByTestId("reminder-snooze-days").selectOption("3");
    await card("Snooze me").getByTestId("reminder-snooze").click();
    await expect(page.getByTestId("reminder-status")).toHaveText(`Snoozed Snooze me until ${formatDate(addDays(today(), 3))}.`);
    await expect(page.getByRole("heading", { name: "Reminders" })).toBeFocused();
    await card("Dismiss me").getByTestId("reminder-dismiss").click();
    await expect(page.getByTestId("reminder-status")).toContainText("Dismissed this reminder");
    await card("Handle me").getByTestId("reminder-handled").click();
    await expect(page.getByTestId("reminders-none")).toBeVisible();
    await page.reload();
    await expect(page.getByTestId("reminders-none")).toBeVisible(); // remembered, not duplicated

    await calendar(page);
    await page.getByRole("button", { name: new RegExp("^Undo handled for Handle me") }).click();
    await expect(page.getByTestId("reminder")).toHaveCount(1);
    await page.getByTestId("tab-privacy").click();
    await expect(page.getByTestId("consent-reminders")).toBeChecked();
    await page.getByTestId("consent-reminders").uncheck();
    await expect(page.getByTestId("privacy-ok")).toContainText("off");
    await page.getByTestId("tab-calendar").click();
    await expect(page.getByTestId("reminders-off")).toBeVisible();
    await expect(page.getByTestId("occasion-card").first()).toBeVisible(); // occasions stay
  });
});

test.describe("one connected plan", () => {
  test("from a saved birthday to a recorded gift", async ({ page }) => {
    test.setTimeout(150_000);
    const { csrf } = await signUp(page);
    const m = await makeMum(page, csrf, { birthday_month_day: birthdayIn(5) });
    await api(page, csrf, "POST", `recipients/${m.id}/memories`, { kind: "dislikes", text: "Strong fragrances" });
    await api(page, csrf, "POST", "gifts", { recipient_id: m.id, title: "Silk scarf", status: "given", event_date: addDays(today(), -360) });

    // 1-2: the saved birthday is offered, never used on its own; reminder choices are offered
    await calendar(page);
    await expect(page.getByTestId("calendar-empty")).toBeVisible();
    await expect(page.getByTestId("birthday-offers")).toContainText("It is not in your calendar unless you add it");
    await page.getByTestId("use-birthday").click();
    await expect(page.getByTestId("occasion-linked")).toContainText("saved birthday");
    await expect(page.getByTestId("remind-7")).not.toBeChecked();
    await page.getByTestId("remind-7").check();
    await page.getByTestId("occasion-save").click();
    await expect(page.getByTestId("calendar-status")).toHaveText("Changes saved.");
    // 3: the in-app reminder
    await page.getByTestId("reminders-enable").click();
    const reminder = page.getByTestId("reminder");
    await expect(reminder).toContainText("Mum's birthday");
    await expect(reminder).toContainText("in 5 days");
    await expect(reminder).toContainText("from their saved birthday");
    // 4-5: open it: previous gifts and saved preferences
    await reminder.getByTestId("reminder-open").click();
    const detail = page.getByTestId("occasion-detail");
    await expect(detail.getByTestId("detail-history")).toContainText("Silk scarf");
    await expect(detail.getByTestId("detail-preferences")).toContainText("Strong fragrances");
    await expect(detail.getByTestId("detail-wishlist")).toContainText("Nothing saved yet");
    // 6: a birthday conversation: pre-filled, the person chooses, nothing searched
    await detail.getByTestId("detail-plan").click();
    await expect(page.getByTestId("plan-explains")).toContainText("never sent to an AI model");
    await expect(page.getByTestId("plan-active")).toHaveCount(0);
    await page.getByTestId("plan-budget").fill("50");
    await page.getByTestId("plan-with-profile").click();
    await expect(page.getByRole("alert").filter({ hasText: "at least ₹100" })).toBeVisible();
    await page.getByTestId("plan-budget").fill("3000");
    await page.getByTestId("plan-with-profile").click();
    await expect(page.getByTestId("plan-active")).toContainText("Mum's birthday");
    await expect(page.getByTestId("profile-active")).toBeVisible();
    await expect(page.locator('[role="log"]')).toContainText("Nothing has been searched yet");
    await settled(page);
    await expect(page.getByTestId("idea-card")).toHaveCount(0);
    await page.getByTestId("plan-search").click();
    await settled(page);
    await closeReveal(page);
    // 7: save an idea
    const idea = page.getByTestId("idea-card").first();
    await expect(idea).toBeVisible();
    const ideaTitle = (await idea.getByRole("heading", { level: 3 }).innerText()).trim();
    await idea.getByRole("button", { name: `Save ${ideaTitle} to your wishlist` }).click();
    await expect(page.getByTestId("idea-status")).toContainText("Saved to your wishlist");
    await page.reload();
    await expect(page.getByTestId("plan-active")).toContainText("Mum's birthday"); // the same conversation, still planning
    // 8: a bundle, filled in from the occasion
    await page.getByTestId("plan-active").getByRole("link", { name: "Build a bundle" }).click();
    await expect(page.getByTestId("bundler-planned")).toContainText("Mum's birthday");
    await expect(page.getByTestId("bundler-recipient")).toHaveValue(m.id);
    await expect(page.getByTestId("bundler-occasion")).toHaveValue("birthday");
    await expect(page.getByTestId("bundle-result")).toHaveCount(0); // nothing built by itself
    await page.getByTestId("bundler-build").click();
    await expect(page.getByTestId("bundle-result")).toContainText("A bundle for Mum");
    await page.getByTestId("bundle-save").click();
    await expect(page.getByTestId("bundler-status")).toContainText("Saved");
    // 9: a personalised presentation in the Studio
    const plan = (await api(page, csrf, "GET", "occasions")) as { occasions: { id: string }[] };
    await page.goto(`${BASE}/studio?plan=${plan.occasions[0].id}`);
    await expect(page.getByTestId("studio-planned")).toContainText("Mum's birthday");
    await expect(page.getByTestId("studio-recipient")).toHaveValue(m.id);
    await page.getByTestId("studio-theme").selectOption("wrapping");
    await page.getByTestId("studio-generate").click();
    await page.getByTestId("studio-save").click();
    await expect(page.getByTestId("studio-status")).toContainText("Saved to your wishlist");
    // 10: record the gift, then mark the occasion handled
    await page.goto(`${BASE}/dashboard?tab=calendar&occasion=${plan.occasions[0].id}`);
    await expect(page.getByTestId("detail-wishlist")).toContainText(ideaTitle);
    await page.getByTestId("detail-record").click();
    await expect(page.getByTestId("gift-occasion")).toHaveValue("birthday");
    await expect(page.getByTestId("gift-recipient")).toHaveValue(m.id);
    await page.getByTestId("gift-title").fill(ideaTitle);
    await page.getByTestId("gift-status").selectOption("purchased");
    await page.getByTestId("gift-save").click();
    await expect(page.getByTestId("gift-entry").filter({ hasText: ideaTitle })).toContainText("Purchased");
    await page.getByTestId("tab-calendar").click();
    await page.getByTestId("reminder").getByTestId("reminder-handled").click();
    await expect(page.getByTestId("reminders-none")).toBeVisible();
    const stored = await page.evaluate(() => JSON.stringify({ l: { ...localStorage }, s: { ...sessionStorage } }));
    for (const secret of ["Mum", "birthday", "Strong fragrances", ideaTitle]) expect(stored).not.toContain(secret);
  });
});
