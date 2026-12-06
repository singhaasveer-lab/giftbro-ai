/** Mirrors discovery/schemas.py (TurnResult). Money is integer paise. */
export type Money = { amount_minor: number; currency: string };

export type Requirement = {
  relationship: string | null;
  occasion: string | null;
  age_min: number | null;
  age_max: number | null;
  interests: string[];
  personality: string[];
  budget_min: number | null;
  budget_max: number | null;
  preferred_categories: string[];
  excluded_categories: string[];
  excluded_brands: string[];
  excluded_products: string[];
  preferred_brands: string[];
  gift_style: string[];
  personalization: string | null;
  delivery_location: string | null;
  only_retailers: string[];
  novelty: "usual" | "unusual";
  price_preference: "any" | "affordable" | "premium";
  skipped: string[];
  /** Computed by the backend: every interest ever stated (history). */
  preferred_interests: string[];
  /** Computed by the backend: interests still in force after exclusions. Use this for display. */
  active_interests: string[];
  /** Computed by the backend, e.g. "Up to ₹2,000". */
  budget_label: string | null;
};

export type Offer = {
  provider: string;
  retailer: string;
  provider_item_id: string;
  url: string | null;
  title: string;
  variant: Record<string, string>;
  listed_price: Money | null;
  selling_price: Money | null;
  offer_price: Money | null;
  shipping: Money | null;
  estimated_total: Money | null;
  availability: string;
  seller: string | null;
  last_checked: string;
  stale: boolean;
  match: "exact" | "similar";
  is_mock: boolean;
};

export type PriceComparison = {
  comparable_offers: number;
  lowest: Offer | null;
  highest: Offer | null;
  spread: Money | null;
  potential_savings: Money | null;
  best_value: Offer | null;
  note: string;
};

export type Product = {
  id: string;
  title: string;
  brand: string | null;
  description: string | null;
  image_url: string | null;
  category: string | null;
  offers: Offer[];
  similar: Offer[];
  comparison: PriceComparison;
  queries: string[];
  is_mock: boolean;
};

export type Recommendation = {
  rank: number;
  product: Product;
  score: number;
  reasons: string[];
  within_budget: boolean | null;
  price_range: string | null;
  best_price_label: string | null;
};

export type ProviderStatus = {
  provider: string;
  display_name: string;
  state: "ok" | "not_configured" | "unavailable" | "error" | "skipped";
  message: string;
  result_count: number;
  checked_at: string | null;
  verified_live: boolean;
};

/**
 * What a signed-in person's SAVED recipient profile contributed to a conversation (and, before it is applied, what it WOULD contribute).
 * Only fields that already exist in the account system; nothing is invented. Held in memory by the page, never in browser storage.
 */
export type ProfileTrait = { name: string; source: "user" | "quiz" | "memory"; used_as: string | null };
export type ProfileExclusion = { saved_text: string; kind: "dislike" | "allergy"; excluded_as: string };
export type ProfileSummary = {
  recipient_id: string;
  label: string;
  relationship: string | null;
  traits: ProfileTrait[];
  interests: string[];
  exclusions: ProfileExclusion[];
  already_owns: string[];
  styles: string[];
  not_used: { text: string; reason: string }[];
  memory: { consent: boolean; recipient_enabled: boolean; used: boolean };
  memory_note: string;
  /** Things the profile added that the person has since removed from the brief. */
  dropped: string[];
  /** Saved preferences set aside because the current request asked for something different ("style: handmade"). */
  overridden: string[];
};

/**
 * Gift memory: preferences this conversation could teach GiftBro about the chosen recipient. Computed by the server on request, for the
 * owning account only; held in React state, never in browser storage. Nothing here is saved until the person approves each item.
 */
export type MemoryKind = "likes" | "dislikes" | "style" | "owns";
export type MemoryCandidate = { id: string; kind: MemoryKind; text: string; source: "said" | "answered"; evidence: string; needs_edit: boolean };
export type MemoryReview = {
  available: boolean;
  reason?: string;
  label: string;
  memory: { consent: boolean; recipient_enabled: boolean; enabled: boolean };
  note: string;
  dismissed: boolean;
  already_saved: { kind: string; text: string }[];
  /** What this conversation asks for THIS time. Shown, never saved. */
  temporary: string[];
  candidates: MemoryCandidate[];
  conflicts: { text: string; kind: string; saved_kind: string }[];
  skipped_sensitive: number;
};

export type SearchLink = { retailer: string; label: string; url: string; kind: "search" };
/** A generated gift IDEA. Deliberately not a Product: no price, stock, brand or product link, only retailer search pages. */
export type RepeatNote = { status: "considering" | "planned" | "purchased" | "given"; gift_title: string; event_date: string | null; message: string; ignored: boolean };
export type Idea = { id: string; title: string; reasons: string[]; search_links: SearchLink[]; kind: "idea"; repeat?: RepeatNote | null };
export type Question = { field: string; text: string; chips: string[]; skippable: boolean };
export type SearchBrief = { summary: string; queries: string[]; constraints: string[]; llm_used: boolean };

export type PlanSummary = { occasion_id: string; title: string; date: string | null; recipient_id: string | null; recipient_name: string | null };

export type TurnResult = {
  plan?: PlanSummary | null;
  conversation_id: string;
  reply: string;
  requirement: Requirement;
  changes: string[];
  question: Question | null;
  brief: SearchBrief | null;
  searched: boolean;
  providers: ProviderStatus[];
  /** REAL retailer products only. */
  recommendations: Recommendation[];
  /** Generated ideas, kept apart from `recommendations` on purpose. */
  ideas: Idea[];
  search_links: SearchLink[];
  notices: string[];
  integration_available: boolean;
  comparison: Product[] | null;
  /** Set only for a conversation built from the signed-in person's saved profile. */
  profile: ProfileSummary | null;
};

/** What the server returns to resume a conversation: the chat messages and the last turn exactly as it was last shown. */
export type ResumeResult = {
  conversation_id: string;
  messages: { role: "user" | "assistant"; text: string }[];
  /** The last turn (question, brief, products, ideas, providers, notices). Null for a conversation that was never spoken to. */
  turn: TurnResult | null;
};

export type DiscoverOp =
  | { op: "start"; message?: string }
  | { op: "resume"; conversation_id: string }
  | { op: "profile_preview"; recipient_id: string }
  | { op: "profile_apply"; conversation_id: string; recipient_id: string }
  | { op: "profile_remove"; conversation_id: string }
  | { op: "memory_candidates"; conversation_id: string }
  | { op: "memory_save"; conversation_id: string; kind: MemoryKind; text: string; candidate_id?: string }
  | { op: "memory_dismiss"; conversation_id: string; candidate_id?: string; dismiss_all?: boolean }
  | { op: "idea_save"; conversation_id: string; idea_id: string; recipient_id?: string; priority?: "low" | "medium" | "high"; note?: string }
  | { op: "repeat_ack"; conversation_id: string; idea_id: string }
  | { op: "plan_occasion"; conversation_id: string; occasion_id: string; use_profile: boolean; budget?: number; today?: string }
  | { op: "message"; conversation_id: string; message: string }
  | { op: "action"; conversation_id: string; action: "skip" | "search" | "alternatives" | "reset" | "compare" | "set_budget" | "dismiss_idea"; product_ids?: string[]; max?: number; idea_id?: string }
  | { op: "patch"; conversation_id: string; fields: Partial<Pick<Requirement, "excluded_categories" | "excluded_brands" | "interests" | "gift_style" | "only_retailers" | "novelty" | "price_preference" | "budget_max" | "budget_min" | "relationship" | "occasion">> };

export const rupees = (m: Money | null | undefined) =>
  m ? new Intl.NumberFormat("en-IN", { style: "currency", currency: m.currency || "INR", maximumFractionDigits: m.amount_minor % 100 === 0 ? 0 : 2 }).format(m.amount_minor / 100) : null;
