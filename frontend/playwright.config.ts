import { defineConfig } from "@playwright/test";
import path from "node:path";
import fs from "node:fs";
import { E2E_ACCOUNTS_DB, E2E_API_KEY, E2E_SESSION_SECRET, E2E_SHARED_DB, STACKS } from "./e2e/stacks";

/**
 * End-to-end tests. Setup (once): `npm install`, `npx playwright install chromium`, install the Python requirements in the
 * project's virtual environment, then `npm run build`. Run: `npm run test:e2e`.
 *
 * The four isolated stacks below are started automatically (Python API on 8101-8106, Next.js on 3101-3106). Set E2E_PYTHON to
 * use a different Python interpreter. Nothing here uses real credentials, real retailers, or the live Gemini API.
 */
const root = path.resolve(__dirname, "..");
const python = process.env.E2E_PYTHON ?? (process.platform === "win32" ? path.join(root, "venv", "Scripts", "python.exe") : path.join(root, "venv", "bin", "python"));

// Fresh accounts database for every run. Only the main process does this: test workers load this file too and must not touch it.
if (!process.env.TEST_WORKER_INDEX) for (const f of [E2E_ACCOUNTS_DB, `${E2E_ACCOUNTS_DB}-journal`, E2E_SHARED_DB, `${E2E_SHARED_DB}-journal`, E2E_ACCOUNTS_DB.replace("accounts.db", "accounts-default.db")]) fs.rmSync(f, { force: true });

const servers = Object.values(STACKS).flatMap((s) => [
  {
    command: `"${python}" -m uvicorn ${s.app ?? "api:app"} --host 127.0.0.1 --port ${s.api}`, // `app` is set only for the test-clock stack
    cwd: root,
    url: `http://127.0.0.1:${s.api}/health`,
    reuseExistingServer: false,
    timeout: 120_000,
    env: {
      GIFTBRO_API_KEYS: E2E_API_KEY,
      GIFTBRO_SESSION_SECRET: E2E_SESSION_SECRET,
      GIFTBRO_ENV: "development",
      GIFTBRO_DEV_MOCK_PROVIDER: "1", // development mock retailer: TEST data, never real products
      GIFTBRO_LLM: "0", // no AI calls, no cost
      ...s.limits,
    } as Record<string, string>,
  },
  {
    command: `npx next start -p ${s.web} -H 127.0.0.1`,
    cwd: __dirname,
    url: `http://127.0.0.1:${s.web}/api/discover`,
    reuseExistingServer: false,
    timeout: 120_000,
    env: {
      GIFTBRO_API_URL: `http://127.0.0.1:${s.api}`,
      GIFTBRO_API_KEY: E2E_API_KEY,
      GIFTBRO_SESSION_SECRET: E2E_SESSION_SECRET,
      GIFTBRO_DEMO_FIXTURES: "1", // enables the labelled demo page
    } as Record<string, string>,
  },
]);

export default defineConfig({
  testDir: "./e2e",
  timeout: 120_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: { headless: true, trace: "retain-on-failure" },
  webServer: servers,
});
