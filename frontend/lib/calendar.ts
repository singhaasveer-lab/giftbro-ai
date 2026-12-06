/**
 * Date-only arithmetic for the gift calendar. A date is the string YYYY-MM-DD. Every calculation uses UTC internally purely as a neutral
 * counter, so no timezone or daylight-saving change can move a birthday. The recurrence rules mirror the server's (accounts/occasions.py):
 * 29 February is marked on 28 February in years that are not leap years.
 */
export type Dated = { month: number | null; day: number | null; year: number | null; recurring: boolean };

const pad = (n: number) => String(n).padStart(2, "0");
export const iso = (y: number, m: number, d: number) => `${y}-${pad(m)}-${pad(d)}`;
export const parts = (s: string) => ({ y: Number(s.slice(0, 4)), m: Number(s.slice(5, 7)), d: Number(s.slice(8, 10)) });
const stamp = (s: string) => {
  const { y, m, d } = parts(s);
  return Date.UTC(y, m - 1, d);
};
const fromStamp = (t: number) => {
  const x = new Date(t);
  return iso(x.getUTCFullYear(), x.getUTCMonth() + 1, x.getUTCDate());
};

/** The person's own calendar date, from their device. */
export function todayLocal(now: Date = new Date()): string {
  return iso(now.getFullYear(), now.getMonth() + 1, now.getDate());
}
export const addDays = (s: string, n: number) => fromStamp(stamp(s) + n * 86_400_000);
export const daysBetween = (from: string, to: string) => Math.round((stamp(to) - stamp(from)) / 86_400_000);
export const isLeap = (y: number) => (y % 4 === 0 && y % 100 !== 0) || y % 400 === 0;
export const daysInMonth = (y: number, m: number) => new Date(Date.UTC(y, m, 0)).getUTCDate();
export const occurrenceIn = (y: number, month: number, day: number) => (month === 2 && day === 29 && !isLeap(y) ? iso(y, 2, 28) : iso(y, month, day));

/** Every occurrence of one occasion from `from` to `to`, both included. */
export function occurrences(o: Dated, from: string, to: string): string[] {
  if (o.month == null || o.day == null) return [];
  const first = o.year != null ? occurrenceIn(o.year, o.month, o.day) : null;
  if (!o.recurring) return first && first >= from && first <= to ? [first] : [];
  const out: string[] = [];
  for (let y = parts(from).y; y <= parts(to).y; y++) {
    const d = occurrenceIn(y, o.month, o.day);
    if (d >= from && d <= to && (!first || d >= first)) out.push(d);
  }
  return out;
}

export const formatDate = (s: string, opts: Intl.DateTimeFormatOptions = { day: "numeric", month: "long", year: "numeric" }) =>
  new Intl.DateTimeFormat("en-IN", { ...opts, timeZone: "UTC" }).format(new Date(stamp(s)));
export const monthTitle = (y: number, m: number) => formatDate(iso(y, m, 1), { month: "long", year: "numeric" });
export const inDays = (n: number) => (n === 0 ? "today" : n === 1 ? "tomorrow" : n > 0 ? `in ${n} days` : n === -1 ? "yesterday" : `${-n} days ago`);

/** The weeks of a month, Monday first; null for the blanks before and after. */
export function monthWeeks(y: number, m: number): (string | null)[][] {
  const lead = (new Date(Date.UTC(y, m - 1, 1)).getUTCDay() + 6) % 7;
  const cells: (string | null)[] = [...Array<null>(lead).fill(null), ...Array.from({ length: daysInMonth(y, m) }, (_, i) => iso(y, m, i + 1))];
  while (cells.length % 7) cells.push(null);
  return Array.from({ length: cells.length / 7 }, (_, i) => cells.slice(i * 7, i * 7 + 7));
}

/** Where the keyboard moves in the month grid, or null for keys the grid does not handle. */
export function gridMove(current: string, key: string): string | null {
  const { y, m, d } = parts(current);
  const weekday = (new Date(stamp(current)).getUTCDay() + 6) % 7;
  const byMonth = (delta: number) => {
    const t = new Date(Date.UTC(y, m - 1 + delta, 1));
    const ny = t.getUTCFullYear(), nm = t.getUTCMonth() + 1;
    return iso(ny, nm, Math.min(d, daysInMonth(ny, nm)));
  };
  switch (key) {
    case "ArrowLeft": return addDays(current, -1);
    case "ArrowRight": return addDays(current, 1);
    case "ArrowUp": return addDays(current, -7);
    case "ArrowDown": return addDays(current, 7);
    case "Home": return addDays(current, -weekday);
    case "End": return addDays(current, 6 - weekday);
    case "PageUp": return byMonth(-1);
    case "PageDown": return byMonth(1);
    default: return null;
  }
}
