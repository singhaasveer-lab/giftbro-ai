"use client";

import { clearSaved } from "./wishlist";

/** Browser client for /api/account/*. The login session is an HttpOnly cookie this code cannot read; the CSRF token is held in memory only. */

export type AccountUser = { id: string; email: string; role: "user" | "admin"; display_name: string | null; created_at: string; locale: string | null };
export type Consent = { kind: "memory" | "image_analysis" | "reminders" | "analytics"; granted: boolean; granted_at: string | null; withdrawn_at: string | null; text_version: string };
export type Memory = { id: string; kind: string; text: string; created_at: string; updated_at: string };
export type Recipient = {
  id: string;
  name: string;
  relationship: string | null;
  birthday_month_day: string | null;
  age_band: string | null;
  memory_enabled: boolean;
  traits: Record<string, number>;
  memories?: Memory[];
};
export type Preferences = { default_budget_min?: number; default_budget_max?: number; gift_style?: string[]; excluded_categories?: string[]; excluded_brands?: string[]; preferred_retailers?: string[] };
export type DashboardData = {
  user: AccountUser;
  counts: { recipients: number; memories_enabled_recipients: number };
  recipients: { id: string; name: string; relationship: string | null; birthday_month_day: string | null; age_band: string | null; memory_enabled: boolean; trait_count: number }[];
  preferences: Preferences;
  consents: Consent[];
  occasions: unknown[];
  wishlists: unknown[];
  recent_conversations: unknown[];
  legacy: { claim_available: boolean; owns_legacy_data: boolean };
};

// ---- gifting: gift history, wishlist, bundles. No retailer data exists anywhere in these types, by design.
export type GiftStatus = "considering" | "planned" | "purchased" | "given";
export const GIFT_STATUSES: [GiftStatus, string][] = [["considering", "Considering"], ["planned", "Planned"], ["purchased", "Purchased"], ["given", "Given"]];
export type Gift = {
  id: string; recipient_id: string; title: string; category: string | null; status: GiftStatus; occasion: string | null; event_date: string | null; note: string | null;
  amount_minor: number | null; amount_label: string | null; image_url: string | null; wishlist_item_id: string | null; created_at: string; updated_at: string;
};
export type GiftInput = Partial<Omit<Gift, "id" | "recipient_id" | "amount_label" | "created_at" | "updated_at">>;
export type WishType = "idea" | "manual" | "concept" | "bundle";
export type Priority = "low" | "medium" | "high";
export type WishItem = {
  id: string; item_type: WishType; type_label: string; title: string; description: string | null; category: string | null; occasion: string | null; priority: Priority;
  note: string | null; status: "saved" | "purchased"; recipient_id: string | null; source_label: string | null; payload: Record<string, unknown> | null; created_at: string; updated_at: string;
};
export type WishInput = { item_type: WishType; title: string; description?: string; category?: string; occasion?: string; priority?: Priority; note?: string; recipient_id?: string | null; source_label?: string; payload?: Record<string, unknown> };
export type BundleItem = {
  kind: "idea" | "wishlist" | "custom" | "studio"; title: string; category: string | null; why: string[];
  allocation_minor: number; own_price_minor: number | null; confirmed_minor: number | null; wishlist_item_id: string | null; repeat_note?: string | null;
  /** What GiftBro wrote as the title, so a privacy clean-up can leave a title you changed alone. */
  generated_title?: string;
};
export type BundleTotals = {
  budget_minor: number; total_minor: number; suggested_total_minor: number; own_prices_total_minor: number; confirmed_total_minor: number; basis: string[];
  within_budget: boolean; over_by_minor: number; remaining_minor: number; note: string;
};
export type SavedBundle = { id: string; recipient_id: string | null; name: string; occasion: string | null; budget_minor: number; size: number; item_count: number; items?: BundleItem[]; totals?: BundleTotals; created_at: string; updated_at: string };
export type BundleInput = { name: string; budget_minor: number; occasion?: string | null; recipient_id?: string | null; items: BundleItem[] };

// ---- gift calendar. Dates are date-only strings (YYYY-MM-DD); "today" is the person's own calendar date.
export type OccasionKind = "birthday" | "anniversary" | "festival" | "milestone" | "custom";
export const OCCASION_KINDS: [OccasionKind, string][] = [["birthday", "Birthday"], ["anniversary", "Anniversary"], ["festival", "Festival"], ["milestone", "Personal milestone"], ["custom", "Custom"]];
export const REMINDER_DAYS = [30, 14, 7, 3, 1] as const;
export type Occasion = {
  id: string; title: string; kind: OccasionKind; source: "manual" | "recipient_birthday"; recipient_id: string | null; recipient_name: string | null;
  month: number | null; day: number | null; year: number | null; recurring: boolean; needs_date: boolean; note: string | null; remind_days: number[]; active: boolean;
  next_date: string | null; days_left: number | null; next_handled: boolean; snoozed_until: string | null; handled_dates: string[];
};
export type OccasionInput = { source?: "manual" | "recipient_birthday"; title?: string; kind?: OccasionKind; recipient_id?: string | null; date?: string; recurring?: boolean; note?: string | null; remind_days?: number[]; active?: boolean };
export type Reminder = { occasion_id: string; occurrence_date: string; days_left: number; stage: number; title: string; kind: OccasionKind; recipient_id: string | null; recipient_name: string | null; from_saved_birthday: boolean };
export type ReminderAction = { action: "handled" | "unhandled" | "dismiss" | "snooze"; occurrence_date: string; days?: number };

export type DeletionPreview = {
  recipient_id: string; name: string; total: number; backup_retention_days: number;
  counts: { profile: number; traits: number; memories: number; gift_history: number; occasions: number; wishlist_items: number; bundles: number };
};
/** What was checked about the backups that exist right now. "verified" is only ever sent when every one decrypted successfully. */
export type DataRetention = { retention_days: number; encryption: "none" | "verified" | "unverified" };

export class AccountApiError extends Error {
  constructor(public status: number, public code: string, message: string, public retryAfter?: number) {
    super(message);
  }
}

let csrf = "";
export const setCsrf = (t: string) => {
  csrf = t || "";
};
/** The CSRF token for state-changing calls made on the person's behalf elsewhere (gift discovery). Held in memory only. */
export const getCsrf = () => csrf;
/** Announced when the server says the session has ended (expired, signed out elsewhere, password reset), so the page can offer sign-in. */
export const SIGNED_OUT_EVENT = "giftbro:signed-out";

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["content-type"] = "application/json";
  if (method !== "GET" && csrf) headers["x-csrf-token"] = csrf;
  let res: Response;
  try {
    res = await fetch(`/api/account/${path}`, { method, headers, body: body === undefined ? undefined : JSON.stringify(body), credentials: "same-origin", cache: "no-store" });
  } catch {
    throw new AccountApiError(0, "network", "Could not reach the server. Check your connection and try again.");
  }
  if (res.status === 204) return undefined as T;
  let json: { detail?: string; code?: string; retry_after?: number } | null = null;
  try {
    json = await res.json();
  } catch {}
  if (!res.ok) {
    if (res.status === 401 && json?.code === "unauthenticated" && path !== "auth/me") {
      if (csrf) clearSaved(); // this page was signed in; an anonymous visitor's own list is left alone
      setCsrf("");
      window.dispatchEvent(new Event(SIGNED_OUT_EVENT));
    }
    const ra = Number(res.headers.get("retry-after") ?? json?.retry_after);
    throw new AccountApiError(res.status, json?.code ?? "error", json?.detail ?? "Something went wrong. Please try again.", Number.isFinite(ra) ? ra : undefined);
  }
  return json as T;
}

type AuthOut = { user: AccountUser; csrf_token: string };
const adopt = (o: AuthOut) => {
  setCsrf(o.csrf_token);
  return o;
};

export const account = {
  me: async () => adopt(await call<AuthOut>("GET", "auth/me")),
  register: async (email: string, password: string, display_name?: string) => adopt(await call<AuthOut>("POST", "auth/register", { email, password, ...(display_name ? { display_name } : {}) })),
  login: async (email: string, password: string) => adopt(await call<AuthOut>("POST", "auth/login", { email, password })),
  logout: async () => {
    try {
      await call<void>("POST", "auth/logout");
    } finally {
      setCsrf("");
      clearSaved();
    }
  },
  resetStatus: () => call<{ available: boolean }>("GET", "auth/password-reset/status"),
  requestReset: (email: string) => call<{ message: string }>("POST", "auth/password-reset/request", { email }),
  confirmReset: (token: string, new_password: string) => call<void>("POST", "auth/password-reset/confirm", { token, new_password }),
  changePassword: (current_password: string, new_password: string) => call<void>("POST", "auth/password", { current_password, new_password }),
  updateProfile: (p: { display_name?: string; locale?: string }) => call<AccountUser>("PATCH", "account/profile", p),
  dashboard: () => call<DashboardData>("GET", "dashboard"),
  consents: () => call<{ consents: Consent[] }>("GET", "account/consents"),
  setConsent: (kind: Consent["kind"], granted: boolean) => call<{ consents: Consent[] }>("PUT", "account/consents", { kind, granted }),
  preferences: () => call<{ preferences: Preferences }>("GET", "account/preferences"),
  savePreferences: (p: Preferences) => call<{ preferences: Preferences }>("PUT", "account/preferences", p),
  exportData: () => call<unknown>("GET", "account/export"),
  deleteAccount: async (password: string) => {
    await call<void>("DELETE", "account", { password });
    setCsrf("");
    clearSaved();
  },
  claimLegacy: (password: string) => call<{ history_rows: number; favorites_rows: number }>("POST", "auth/claim-legacy", { password, confirm: true }),
  recipients: () => call<{ recipients: Recipient[] }>("GET", "recipients"),
  recipient: (id: string) => call<Recipient>("GET", `recipients/${id}`),
  createRecipient: (r: Partial<Recipient> & { name: string }) => call<Recipient>("POST", "recipients", r),
  updateRecipient: (id: string, r: Partial<Recipient>) => call<Recipient>("PATCH", `recipients/${id}`, r),
  deletionPreview: (id: string) => call<DeletionPreview>("GET", `recipients/${id}/deletion-preview`),
  deleteRecipient: (id: string, expected_total: number) => call<void>("DELETE", `recipients/${id}`, { confirm: true, expected_total }),
  dataRetention: () => call<DataRetention>("GET", "account/data-retention"),
  addMemory: (id: string, kind: string, text: string) => call<Memory>("POST", `recipients/${id}/memories`, { kind, text }),
  updateMemory: (id: string, mid: string, p: { kind?: string; text?: string }) => call<Memory>("PATCH", `recipients/${id}/memories/${mid}`, p),
  deleteMemory: (id: string, mid: string) => call<void>("DELETE", `recipients/${id}/memories/${mid}`),
  clearMemories: (id: string) => call<{ deleted: number }>("DELETE", `recipients/${id}/memories`),
  gifts: () => call<{ gifts: Gift[] }>("GET", "gifts"),
  addGift: (recipient_id: string, g: GiftInput & { title: string }) => call<Gift>("POST", "gifts", { recipient_id, ...g }),
  updateGift: (id: string, g: GiftInput) => call<Gift>("PATCH", `gifts/${id}`, g),
  deleteGift: (id: string) => call<void>("DELETE", `gifts/${id}`),
  wishlist: () => call<{ items: WishItem[] }>("GET", "wishlist"),
  addWish: (w: WishInput) => call<WishItem>("POST", "wishlist", w),
  updateWish: (id: string, w: Partial<Pick<WishItem, "title" | "description" | "category" | "occasion" | "priority" | "note" | "recipient_id" | "status">>) => call<WishItem>("PATCH", `wishlist/${id}`, w),
  deleteWish: (id: string) => call<void>("DELETE", `wishlist/${id}`),
  wishToHistory: (id: string, b: { status: GiftStatus; recipient_id?: string | null; occasion?: string; event_date?: string; note?: string; amount_minor?: number | null }) => call<Gift>("POST", `wishlist/${id}/to-history`, b),
  bundles: () => call<{ bundles: SavedBundle[] }>("GET", "bundles"),
  bundle: (id: string) => call<SavedBundle>("GET", `bundles/${id}`),
  addBundle: (b: BundleInput) => call<SavedBundle>("POST", "bundles", b),
  updateBundle: (id: string, b: Partial<BundleInput>) => call<SavedBundle>("PATCH", `bundles/${id}`, b),
  duplicateBundle: (id: string, name?: string) => call<SavedBundle>("POST", `bundles/${id}/duplicate`, name ? { name } : {}),
  deleteBundle: (id: string) => call<void>("DELETE", `bundles/${id}`),
  occasions: (today: string) => call<{ today: string; occasions: Occasion[] }>("GET", `occasions?today=${today}`),
  occasion: (id: string, today: string) => call<Occasion>("GET", `occasions/${id}?today=${today}`),
  addOccasion: (o: OccasionInput, today: string) => call<Occasion>("POST", `occasions?today=${today}`, o),
  updateOccasion: (id: string, o: OccasionInput, today: string) => call<Occasion>("PATCH", `occasions/${id}?today=${today}`, o),
  deleteOccasion: (id: string) => call<void>("DELETE", `occasions/${id}`),
  reminders: (today: string) => call<{ enabled: boolean; today: string; reminders: Reminder[] }>("GET", `reminders?today=${today}`),
  reminderAction: (id: string, a: ReminderAction, today: string) => call<{ action: string; snoozed_until?: string }>("POST", `occasions/${id}/reminder?today=${today}`, a),
};

export const TRAITS = ["minimalist", "romantic", "adventurous", "creative", "luxury", "technology", "sentimental", "practical"] as const;
export const AGE_BANDS: [string, string][] = [["child", "Child"], ["teen", "Teen"], ["young_adult", "Young adult"], ["adult", "Adult"], ["middle_age", "Middle-aged"], ["senior", "Senior"]];
export const MEMORY_KINDS: [string, string][] = [["likes", "Likes"], ["dislikes", "Dislikes"], ["owns", "Already owns"], ["allergy", "Allergy"], ["style", "Style"], ["note", "Note"]];
export const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
