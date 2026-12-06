import { expect, test } from "@playwright/test";
import { formatResetTime, formatWait, parseRetryAfter, plausibleResetAt } from "../lib/rate-limit";

// Pure logic (no browser): Retry-After parsing, the countdown text, and the daily-limit reset time in a visitor's local time zone.
const NOW = new Date("2026-11-20T10:00:00Z");
const RESET = "2026-11-21T00:00:00Z"; // the API resets at 00:00 UTC

test.describe("daily limit reset time", () => {
  test("is shown in the visitor's own time zone", () => {
    expect(formatResetTime(RESET, NOW, "en-US", "Asia/Kolkata")).toMatch(/5:30 AM.*GMT\+5:30/); // 00:00 UTC is 05:30 the next morning in India
    expect(formatResetTime(RESET, NOW, "en-US", "America/New_York")).toMatch(/7:00 PM EST/); // and 19:00 the evening before in New York
    expect(formatResetTime(RESET, NOW, "en-US", "UTC")).toMatch(/12:00 AM UTC/);
  });

  test("includes the weekday and date when the reset is not later today (local time)", () => {
    const india = formatResetTime(RESET, NOW, "en-US", "Asia/Kolkata")!;
    expect(india).toMatch(/Sat/);
    expect(india).toMatch(/Nov 21/);
    const ny = formatResetTime(RESET, NOW, "en-US", "America/New_York")!;
    expect(ny).not.toMatch(/Nov|Sat|Fri/); // 7 PM tonight in New York: same local day, so no date
  });

  test("never shows a misleading time: missing, invalid, past or far-future instants give nothing", () => {
    for (const bad of [undefined, null, "", "not a date", "2026-11-20T09:59:59Z", "2026-11-20T10:00:00Z", "2026-11-23T10:00:01Z", "0"]) {
      expect(formatResetTime(bad as string | undefined, NOW, "en-US", "UTC"), String(bad)).toBeNull();
    }
  });

  test("server side: an implausible reset instant is replaced by one derived from Retry-After", () => {
    const now = Date.parse("2026-11-20T10:00:00Z");
    expect(plausibleResetAt(RESET, 999, now)).toBe("2026-11-21T00:00:00.000Z");
    for (const bad of [undefined, "junk", "2026-11-20T09:00:00Z", "2030-01-01T00:00:00Z", 12345]) {
      expect(plausibleResetAt(bad, 600, now), String(bad)).toBe(new Date(now + 600_000).toISOString());
    }
  });
});

test.describe("retry helpers", () => {
  test("Retry-After accepts seconds or an HTTP date and is bounded", () => {
    expect(parseRetryAfter("42")).toBe(42);
    expect(parseRetryAfter(42)).toBe(42);
    expect(parseRetryAfter("Fri, 20 Nov 2026 10:00:30 GMT", Date.parse("2026-11-20T10:00:00Z"))).toBe(30);
    expect(parseRetryAfter("0")).toBe(1);
    expect(parseRetryAfter("-5")).toBe(1);
    expect(parseRetryAfter("999999")).toBe(3600);
    expect(parseRetryAfter("soon")).toBeUndefined();
    expect(parseRetryAfter(undefined)).toBeUndefined();
  });

  test("countdown wording", () => {
    expect(formatWait(1)).toBe("1 second");
    expect(formatWait(42)).toBe("42 seconds");
    expect(formatWait(60)).toBe("1 min");
    expect(formatWait(125)).toBe("2 min 5 s");
  });
});
