/**
 * The isolated stacks the end-to-end tests run against. Each is a Python API plus a Next.js production server on its own
 * ports, started by playwright.config.ts, so the tests never touch the real API's counters or the real Gemini account:
 * AI is switched off (GIFTBRO_LLM=0), a development mock retailer provides TEST data, and the API key and session secret are
 * throw-away test values.
 *
 * The limits differ per stack so each rate-limit tier can be tested quickly and without tests disturbing one another
 * (every request from this machine shares one IP bucket, so the IP-limit test needs its own stack).
 */
export const E2E_API_KEY = "e2e-api-key-0123456789abcdef";
export const E2E_SESSION_SECRET = "e2e-session-secret-0123456789abcdef-giftbro-test";

import os from "node:os";
import path from "node:path";

type Stack = { name: string; api: number; web: number; limits: Record<string, string>; app?: string };

/** Throw-away token for the test-only clock route of the "session" stack (tests/support/e2e_clock_api.py). Not a secret of any real system. */
export const E2E_CLOCK_TOKEN = "e2e-clock-token-0123456789abcdef";

/** Throw-away accounts database for the accounts stack (outside the project; recreated by playwright.config.ts for every run). */
export const E2E_ACCOUNTS_DB = path.join(os.tmpdir(), "giftbro-e2e-accounts.db");
export const SMTP_SINK_PORT = 2525;
export const E2E_SHARED_DB = path.join(os.tmpdir(), "giftbro-e2e-accounts-shared.db");

// Every stack gets its own throw-away accounts database in the temp folder, so a test run never creates files in the project folder
// (the "accounts" and "shared" stacks override these with their own named files).
const E2E_DEFAULT_DB = path.join(os.tmpdir(), "giftbro-e2e-accounts-default.db");
const GENEROUS = {
  GIFTBRO_ACCOUNTS_DB: E2E_DEFAULT_DB,
  GIFTBRO_LEGACY_DB: path.join(os.tmpdir(), "giftbro-e2e-no-legacy.db"),
  GIFTBRO_LIMIT_IP_PER_MIN: "5000",
  GIFTBRO_LIMIT_SESSION_PER_MIN: "5000",
  GIFTBRO_LIMIT_SESSION_NEW_CONVERSATIONS: "5000",
  GIFTBRO_LIMIT_NEW_SESSIONS_PER_MIN: "5000",
};

export const STACKS: Record<"normal" | "session" | "ip" | "newsession" | "accounts" | "shared" | "noretailer", Stack> = {
  // everything generous: used by the dialog and happy-path tests
  normal: { name: "normal", api: 8101, web: 3101, limits: { ...GENEROUS } },
  // no retailer at all (the development mock is off): how a local install behaves without retailer credentials
  noretailer: { name: "noretailer", api: 8107, web: 3107, limits: { ...GENEROUS, GIFTBRO_DEV_MOCK_PROVIDER: "0" } },
  // 6 requests a minute per session; 3 new conversations per 10-minute window. Windows expire by moving the TEST clock forward, never by waiting.
  session: {
    name: "session",
    api: 8102,
    web: 3102,
    app: "tests.support.e2e_clock_api:app",
    limits: { ...GENEROUS, GIFTBRO_LIMIT_SESSION_PER_MIN: "6", GIFTBRO_LIMIT_SESSION_NEW_CONVERSATIONS: "3", GIFTBRO_LIMIT_SESSION_NEW_CONVERSATIONS_WINDOW_SECONDS: "600",
      GIFTBRO_E2E_CLOCK: "1", GIFTBRO_E2E_CLOCK_TOKEN: E2E_CLOCK_TOKEN },
  },
  // 10 requests a minute per IP, whatever the session. Every request reaches the API from loopback, which the API treats as a SHARED
  // address (per-address limits are deferred there), so this stack forces them on to prove the mechanism works.
  ip: { name: "ip", api: 8103, web: 3103, limits: { ...GENEROUS, GIFTBRO_LIMIT_IP_PER_MIN: "10", GIFTBRO_ENFORCE_SHARED_IP_LIMITS: "1" } },
  // 4 brand-new sessions a minute per IP
  // (the per-address cap needs a real client address; every request here arrives from loopback, so the stack forces it on)
  newsession: { name: "newsession", api: 8104, web: 3104, limits: { ...GENEROUS, GIFTBRO_LIMIT_NEW_SESSIONS_PER_MIN: "4", GIFTBRO_ENFORCE_SHARED_IP_LIMITS: "1" } },
  // accounts: its own throw-away accounts database; sign-ups and sign-in failures are limited only by the account rules under test
  // (loopback is a shared address, so the per-address lockout scopes are forced on here to keep testing them; see the "shared" stack for the default)
  accounts: { name: "accounts", api: 8105, web: 3105, limits: { ...GENEROUS, GIFTBRO_ENFORCE_SHARED_IP_LIMITS: "1", GIFTBRO_ACCOUNTS_DB: E2E_ACCOUNTS_DB,
      // e-mail goes to the in-test SMTP sink on loopback (see e2e/smtp-sink.ts); no real mail service is ever contacted
      GIFTBRO_SMTP_HOST: "127.0.0.1", GIFTBRO_SMTP_PORT: String(SMTP_SINK_PORT), GIFTBRO_SMTP_SECURITY: "none", GIFTBRO_SMTP_FROM: "GiftBro <no-reply@giftbro.test>",
      GIFTBRO_PUBLIC_URL: "http://127.0.0.1:3105", GIFTBRO_RESET_PER_EMAIL_PER_HOUR: "50", GIFTBRO_RESET_PER_HOUR_PER_IP: "500", GIFTBRO_REGISTER_PER_HOUR: "1000", GIFTBRO_LEGACY_DB: path.join(os.tmpdir(), "giftbro-e2e-no-legacy.db") } },
  // the DEFAULT behaviour: loopback is a shared address, so no per-address limit may lock other visitors out; real (default) account limits
  shared: { name: "shared", api: 8106, web: 3106, limits: { ...GENEROUS, GIFTBRO_ACCOUNTS_DB: E2E_SHARED_DB, GIFTBRO_LEGACY_DB: path.join(os.tmpdir(), "giftbro-e2e-no-legacy.db") } },
};

export const webUrl = (s: keyof typeof STACKS) => `http://127.0.0.1:${STACKS[s].web}`;
