import { expect, test } from "@playwright/test";
import { addDays, todayLocal } from "../lib/calendar";
import { audit, reflow } from "./a11y-audit";
import { api, makeMum, signUp } from "./account-helpers";
import { webUrl } from "./stacks";

// Data governance in the browser: reviewing and confirming a recipient deletion, memory withdrawal reaching saved items, and what the privacy page
// says about backups. The "accounts" stack has a throw-away database.
const BASE = webUrl("accounts");

test.describe("deleting a recipient", () => {
  test("shows counts by type, needs an explicit tick, can be cancelled, and removes only that person's records", async ({ page }) => {
    const { csrf } = await signUp(page);
    const mum = await makeMum(page, csrf);
    const dad = (await api(page, csrf, "POST", "recipients", { name: "Dad", relationship: "Father" })) as { id: string };
    for (const [rid, who] of [[mum.id, "Mum"], [dad.id, "Dad"]] as const) {
      await api(page, csrf, "POST", "gifts", { recipient_id: rid, title: `${who} gift` });
      await api(page, csrf, "POST", "wishlist", { item_type: "manual", title: `${who} idea`, recipient_id: rid });
      await api(page, csrf, "POST", "bundles", { name: `${who} set`, budget_minor: 100000, recipient_id: rid, items: [{ title: "x", allocation_minor: 100000 }] });
      await api(page, csrf, "POST", "occasions", { title: `${who} day`, recipient_id: rid, date: addDays(todayLocal(), 40) });
    }
    await page.goto(`${BASE}/dashboard?tab=recipients`);
    const trigger = page.getByRole("button", { name: "Delete Mum" });
    await trigger.click();
    const dialog = page.getByRole("dialog", { name: "Delete Mum" });
    const counts = dialog.getByTestId("delete-counts");
    for (const [key, text] of [["profile", "1 Recipient profile"], ["traits", "1 Profile trait"], ["memories", "1 Saved memory"], ["gift_history", "1 Gift history entry"],
      ["occasions", "1 Calendar occasion"], ["wishlist_items", "1 Wishlist item"], ["bundles", "1 Gift bundle"]]) await expect(counts.getByTestId(`delete-count-${key}`)).toContainText(text);
    await expect(dialog).toContainText("These 7 records will be permanently deleted");
    await expect(dialog.getByTestId("delete-backups")).toContainText("up to 30 days");
    const confirm = dialog.getByTestId("delete-recipient-confirm");
    await expect(confirm).toBeDisabled();
    const problems = [...(await audit(page)), ...(await reflow(page, "delete dialog"))];
    expect(problems).toEqual([]);

    await dialog.getByRole("button", { name: "Keep Mum" }).click();
    await expect(dialog).toHaveCount(0);
    await expect(trigger).toBeFocused();
    expect(((await api(page, csrf, "GET", "gifts")) as { gifts: unknown[] }).gifts).toHaveLength(2); // nothing happened

    // records added while the list is open: the person is shown the new numbers and must agree again
    await trigger.click();
    await expect(counts).toBeVisible();
    await dialog.getByTestId("delete-recipient-agree").check();
    await api(page, csrf, "POST", "wishlist", { item_type: "manual", title: "Late idea", recipient_id: mum.id });
    await confirm.click();
    await expect(dialog.getByRole("alert")).toContainText("changed");
    await expect(counts.getByTestId("delete-count-wishlist_items")).toContainText("2 Wishlist items");
    await expect(dialog.getByTestId("delete-recipient-agree")).not.toBeChecked();
    await expect(confirm).toBeDisabled();
    await dialog.getByTestId("delete-recipient-agree").check();
    await confirm.press("Enter");
    await expect(page.getByTestId("recipients-status")).toHaveText("Deleted Mum and 8 linked records.");
    await expect(page.getByRole("heading", { name: "Recipients" })).toBeFocused();
    await expect(page.getByTestId("recipient-list")).not.toContainText("Mum");
    const left = (await (await page.request.get(`${BASE}/api/account/account/export`)).json()) as Record<string, { title?: string; name?: string }[]>;
    expect([left.recipients, left.gift_history, left.wishlist, left.bundles, left.occasions].map((l) => l.map((x) => x.title ?? x.name))).toEqual([["Dad"], ["Dad gift"], ["Dad idea"], ["Dad set"], ["Dad day"]]);
    expect(JSON.stringify(left)).not.toContain(mum.id);
  });
});

test.describe("memory withdrawal and backups", () => {
  test("switching memory off removes copied explanations from saved items and keeps the items and the person's words", async ({ page }) => {
    const { csrf } = await signUp(page);
    const m = await makeMum(page, csrf);
    await api(page, csrf, "POST", "wishlist", { item_type: "idea", title: "Gardening tool set", recipient_id: m.id, note: "my own note on gardening", payload: { reasons: ["Matches Mum's saved interest in gardening", "Suits the occasion: birthday"] } });
    await page.goto(`${BASE}/dashboard?tab=wishlist`);
    const card = page.getByTestId("wish-card");
    await expect(card).toContainText("saved interest in gardening");
    await page.getByTestId("tab-privacy").click();
    await expect(page.getByTestId("consent-memory").locator("xpath=..")).toContainText("explanations in your wishlist items, concepts and bundles that repeat them are removed");
    await page.getByTestId("consent-memory").uncheck();
    await expect(page.getByTestId("privacy-ok")).toContainText("off");
    await page.getByTestId("tab-wishlist").click();
    await expect(card).toContainText("Gardening tool set");
    await expect(card).toContainText("my own note on gardening");
    await expect(card).toContainText("Suits the occasion: birthday");
    await expect(card).not.toContainText("saved interest");
  });

  test("the privacy page states the retention period and claims encryption only for what was checked", async ({ page }) => {
    await signUp(page);
    await page.goto(`${BASE}/dashboard?tab=privacy`);
    await page.getByTestId("storage-explainer").locator("summary").click();
    const text = page.getByTestId("storage-backups");
    await expect(text).toContainText("Deleted information may remain in backup copies");
    await expect(text).toContainText("at most 30 days");
    await expect(text).toContainText("No backup copies exist right now. GiftBro writes a backup only if it can encrypt and check it.");
    await expect(text).not.toContainText("were checked and are encrypted");
    await expect(page.getByTestId("consent-draft")).toContainText("still needs human review");
    // when the state cannot be established, nothing is claimed
    await page.route("**/api/account/account/data-retention", (r) => r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ retention_days: 30, encryption: "unverified" }) }));
    await page.reload();
    await page.getByTestId("tab-privacy").click();
    await page.getByTestId("storage-explainer").locator("summary").click();
    await expect(page.getByTestId("storage-backups")).toContainText("could not verify that every backup copy");
  });
});
