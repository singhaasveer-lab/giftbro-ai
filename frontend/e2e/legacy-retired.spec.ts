import { expect, test } from "@playwright/test";
import { E2E_API_KEY, STACKS, webUrl } from "./stacks";

// The earlier catalogue demo saved recipient details with no account and no consent. It is retired at every layer.
const BASE = webUrl("noretailer");
const API = `http://127.0.0.1:${STACKS.noretailer.api}`;
const person = { recipient: "Private Name", age: 30, relationship: "Friend", occasion: "Birthday", interests: "art", personality: [], budget: 1000 };

test("the old page leads to discovery and offers no form", async ({ page, request }) => {
  const direct = await request.get(`${BASE}/discover/legacy`, { maxRedirects: 0 });
  expect([307, 308]).toContain(direct.status());
  expect(direct.headers()["location"]).toBe("/discover");
  const sent: string[] = [];
  page.on("request", (r) => r.url().includes("/api/recommend") && sent.push(r.url()));
  await page.goto(`${BASE}/discover/legacy`);
  await expect(page).toHaveURL(`${BASE}/discover`);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/Find the right gift/);
  expect(sent).toEqual([]);
});

test("the website route and the API refuse to take recipient details", async ({ request }) => {
  for (const method of ["GET", "POST", "PUT", "PATCH", "DELETE"]) {
    const r = await request.fetch(`${BASE}/api/recommend`, { method, data: person, headers: { origin: BASE } });
    expect(r.status(), method).toBe(410);
    expect(await r.text()).not.toContain("Private Name");
  }
  const direct = await request.post(`${API}/recommend`, { data: person, headers: { "x-api-key": E2E_API_KEY } });
  expect(direct.status()).toBe(410);
  expect((await request.post(`${API}/recommend`, { data: person })).status()).toBe(401);
});

test("nothing on the site links to the old page", async ({ page }) => {
  for (const path of ["/", "/discover", "/bundler", "/studio", "/dashboard"]) {
    await page.goto(`${BASE}${path}`);
    await expect(page.locator('a[href*="discover/legacy"]')).toHaveCount(0);
  }
});
