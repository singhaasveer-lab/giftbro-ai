import { expect, type Page } from "@playwright/test";
import { DIALOG, waitSettled } from "./helpers";
import { webUrl } from "./stacks";

// Shared by the calendar and accessibility specs: accounts are created through the app's own proxy on the isolated "accounts" stack.
const BASE = webUrl("accounts");
export const PW = "Correct-Horse-9x";
export const MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const unique = () => `cal-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`;

export async function signUp(page: Page, email = unique()) {
  const res = await page.request.post(`${BASE}/api/account/auth/register`, { data: { email, password: PW, display_name: "Owner" }, headers: { origin: BASE } });
  expect(res.status(), await res.text()).toBe(201);
  const body = await res.json();
  return { email, csrf: body.csrf_token as string };
}
export async function api(page: Page, csrf: string, method: "GET" | "POST" | "PUT" | "DELETE" | "PATCH", path: string, data?: unknown) {
  const res = await page.request.fetch(`${BASE}/api/account/${path}`, { method, data, headers: { origin: BASE, "x-csrf-token": csrf } });
  expect(res.status(), `${method} ${path}: ${await res.text()}`).toBeLessThan(300);
  return res.status() === 204 ? null : res.json();
}
export async function makeMum(page: Page, csrf: string, extra: Record<string, unknown> = {}) {
  await api(page, csrf, "PUT", "account/consents", { kind: "memory", granted: true });
  const r = (await api(page, csrf, "POST", "recipients", { name: "Mum", relationship: "Mother", memory_enabled: true, traits: { practical: 0.9 }, ...extra })) as { id: string };
  await api(page, csrf, "POST", `recipients/${r.id}/memories`, { kind: "likes", text: "gardening, reading" });
  return r;
}
export const settled = (page: Page) => expect(page.getByTestId("sculpture-status")).toHaveAttribute("data-state", /^(responding|idle|listening|error)$/, { timeout: 30_000 });
export async function closeReveal(page: Page) {
  const opened = await page.locator(DIALOG).waitFor({ state: "visible", timeout: 2_500 }).then(() => true, () => false);
  if (opened) {
    await waitSettled(page);
    await page.keyboard.press("Escape");
    await expect(page.locator(DIALOG)).toHaveCount(0);
  }
}
