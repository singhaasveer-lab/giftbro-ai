"""Validated data contracts for conversational discovery."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal, Optional

from pydantic import BaseModel, Field, computed_field, field_validator, model_validator

CURRENCY = "INR"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Money(BaseModel):
    """Integer minor units (paise) so totals and comparisons are exact."""

    amount_minor: int = Field(ge=0)
    currency: str = CURRENCY

    @property
    def rupees(self) -> float:
        return self.amount_minor / 100

    def display(self) -> str:
        r = self.amount_minor / 100
        return f"₹{r:,.0f}" if r == int(r) else f"₹{r:,.2f}"


# --------------------------------------------------------------------------- requirement

class Requirement(BaseModel):
    """What the user wants. Every field is optional; unknown is None/empty, never guessed."""

    relationship: Optional[str] = Field(default=None, max_length=60)
    occasion: Optional[str] = Field(default=None, max_length=60)
    age_min: Optional[int] = Field(default=None, ge=0, le=120)
    age_max: Optional[int] = Field(default=None, ge=0, le=120)
    interests: list[str] = Field(default_factory=list, max_length=12)
    personality: list[str] = Field(default_factory=list, max_length=8)
    budget_min: Optional[int] = Field(default=None, ge=0, le=10_000_000)  # whole rupees
    budget_max: Optional[int] = Field(default=None, ge=0, le=10_000_000)
    preferred_categories: list[str] = Field(default_factory=list, max_length=10)
    excluded_categories: list[str] = Field(default_factory=list, max_length=15)
    excluded_brands: list[str] = Field(default_factory=list, max_length=10)
    excluded_products: list[str] = Field(default_factory=list, max_length=30)  # titles the user ruled out
    preferred_brands: list[str] = Field(default_factory=list, max_length=10)
    gift_style: list[str] = Field(default_factory=list, max_length=8)
    personalization: Optional[str] = Field(default=None, max_length=80)
    delivery_location: Optional[str] = Field(default=None, max_length=80)
    only_retailers: list[str] = Field(default_factory=list, max_length=8)
    novelty: Literal["usual", "unusual"] = "usual"
    price_preference: Literal["any", "affordable", "premium"] = "any"
    skipped: list[str] = Field(default_factory=list)

    @field_validator(
        "interests", "personality", "preferred_categories", "excluded_categories",
        "preferred_brands", "gift_style", "only_retailers", "excluded_brands", "excluded_products", mode="before",
    )
    @classmethod
    def _clean_list(cls, v):
        out, seen = [], set()
        for item in v or []:
            t = " ".join(str(item).split())[:60]
            if t and t.lower() not in seen:
                seen.add(t.lower())
                out.append(t)
        return out

    @model_validator(mode="after")
    def _budget_consistent(self):
        if self.budget_min is not None and self.budget_max is not None and self.budget_min > self.budget_max:
            raise ValueError("budget_min must not exceed budget_max")
        return self

    # `interests` stores every interest the user has stated (their preference history).
    # An active exclusion always wins: the EFFECTIVE interests used for searching and ranking are below.
    @computed_field
    @property
    def preferred_interests(self) -> list[str]:
        return list(self.interests)

    @computed_field
    @property
    def active_interests(self) -> list[str]:
        from .filters import term_excluded
        return [i for i in self.interests if not term_excluded(i, self.excluded_categories)]

    @computed_field
    @property
    def budget_label(self) -> Optional[str]:
        lo, hi = self.budget_min, self.budget_max
        if lo and hi:
            return f"₹{lo:,} to ₹{hi:,}"
        if hi is not None:
            return f"Up to ₹{hi:,}"
        if lo:
            return f"From ₹{lo:,}"
        return None


# --------------------------------------------------------------------------- retailer data

class RawListing(BaseModel):
    """One item exactly as a provider reported it (parsed, not yet normalised)."""

    provider: str
    provider_item_id: str
    title: str
    url: Optional[str] = None  # provider-supplied only
    image_url: Optional[str] = None
    brand: Optional[str] = None
    description: Optional[str] = None
    category: Optional[str] = None
    identifiers: dict[str, str] = Field(default_factory=dict)  # gtin / mpn / model / asin / fsn
    variant: dict[str, str] = Field(default_factory=dict)  # color / size / storage
    listed_price: Optional[Money] = None  # MRP / list price
    selling_price: Optional[Money] = None  # current listed selling price
    offer_price: Optional[Money] = None  # price after extra offers (offer-dependent)
    shipping: Optional[Money] = None
    availability: Literal["in_stock", "out_of_stock", "unknown"] = "unknown"
    seller: Optional[str] = None
    retailer_name: Optional[str] = None  # display name of the retailer, set by the provider
    fetched_at: datetime = Field(default_factory=utcnow)
    is_mock: bool = False


class Offer(BaseModel):
    """A retailer offer for one product."""

    provider: str
    retailer: str
    provider_item_id: str
    url: Optional[str]
    title: str
    variant: dict[str, str] = Field(default_factory=dict)
    listed_price: Optional[Money]
    selling_price: Optional[Money]
    offer_price: Optional[Money]
    shipping: Optional[Money]
    estimated_total: Optional[Money]  # only when shipping is known
    availability: str
    seller: Optional[str]
    last_checked: datetime
    stale: bool = False
    match: Literal["exact", "similar"] = "exact"
    is_mock: bool = False


class PriceComparison(BaseModel):
    comparable_offers: int  # exact offers that carry a price
    lowest: Optional[Offer] = None
    highest: Optional[Offer] = None
    spread: Optional[Money] = None  # highest - lowest (exact offers only)
    potential_savings: Optional[Money] = None
    best_value: Optional[Offer] = None
    note: str = ""


class Product(BaseModel):
    id: str
    title: str
    brand: Optional[str]
    description: Optional[str]
    image_url: Optional[str]
    category: Optional[str]
    identifiers: dict[str, str] = Field(default_factory=dict)
    variant: dict[str, str] = Field(default_factory=dict)
    offers: list[Offer]  # exact matches
    similar: list[Offer] = Field(default_factory=list)
    comparison: PriceComparison
    queries: list[str] = Field(default_factory=list)
    is_mock: bool = False


class ScoreBreakdown(BaseModel):
    suitability: float
    occasion: float
    budget: float
    personalization: float
    uniqueness: float
    practicality: float
    value: float


class Recommendation(BaseModel):
    rank: int
    product: Product
    score: float
    breakdown: ScoreBreakdown
    reasons: list[str]  # grounded in product data and the requirement
    within_budget: Optional[bool]
    price_range: Optional[str]
    best_price_label: Optional[str]


# --------------------------------------------------------------------------- conversation

class ProviderStatus(BaseModel):
    provider: str
    display_name: str
    state: Literal["ok", "not_configured", "unavailable", "error", "skipped"]
    message: str = ""
    result_count: int = 0
    checked_at: Optional[datetime] = None
    verified_live: bool = False  # True only if tested against the real API


class SearchLink(BaseModel):
    retailer: str
    label: str
    url: str
    kind: Literal["search"] = "search"  # never a product listing


class RepeatNote(BaseModel):
    """A note that an idea resembles a gift the person recorded for this recipient. Informational only: the idea is never removed."""

    status: Literal["considering", "planned", "purchased", "given"]
    gift_title: str
    event_date: Optional[str] = None
    message: str
    ignored: bool = False  # the person said "that's fine" for this conversation


class Idea(BaseModel):
    """A gift IDEA generated from the brief. It is deliberately not a Product: no price, stock, rating, retailer
    listing or product link. The only links are retailer SEARCH pages for the idea's title."""

    id: str  # stable hash of the title, so a dismissed idea stays dismissed
    title: str
    reasons: list[str] = Field(default_factory=list)  # each one names something the user actually said or chose
    search_links: list[SearchLink] = Field(default_factory=list)
    kind: Literal["idea"] = "idea"
    repeat: Optional[RepeatNote] = None  # set only for a signed-in person's recipient conversation, from their own gift history


# --------------------------------------------------------------------------- saved recipient profile (recipient intelligence)
# These describe what a signed-in person's SAVED profile contributed to a conversation, for the owner to review. They hold only
# fields that already exist in the account system (name, relationship, traits, consented memory) and never invent one.

class ProfileTrait(BaseModel):
    name: str  # one of the account system's fixed traits, e.g. "practical"
    source: Literal["user", "quiz", "memory"]  # who recorded it: "user" = saved by the person; the others are NOT described as saved by them
    used_as: Optional[str] = None  # the gift style it was turned into for ranking, when there is one


class ProfileExclusion(BaseModel):
    saved_text: str  # exactly what was saved, e.g. "Strong fragrances"
    kind: Literal["dislike", "allergy"]
    excluded_as: str  # the exclusion it became, e.g. "scents"


class ProfileNotUsed(BaseModel):
    text: str
    reason: str


class ProfileMemoryStatus(BaseModel):
    consent: bool  # the account-level memory consent
    recipient_enabled: bool  # this recipient's own memory switch
    used: bool  # True only when BOTH are on


class ProfileSummary(BaseModel):
    """What the selected profile contributed. The same object is the preview before it is applied and the summary after."""

    recipient_id: str
    label: str
    relationship: Optional[str] = None
    traits: list[ProfileTrait] = Field(default_factory=list)
    interests: list[str] = Field(default_factory=list)  # from saved "likes" memories
    exclusions: list[ProfileExclusion] = Field(default_factory=list)  # from saved "dislikes" and "allergy" memories
    already_owns: list[str] = Field(default_factory=list)  # from saved "owns" memories: not suggested again
    styles: list[str] = Field(default_factory=list)  # gift styles that ranking uses, from saved traits and "style" memories
    not_used: list[ProfileNotUsed] = Field(default_factory=list)
    memory: ProfileMemoryStatus
    memory_note: str = ""
    dropped: list[str] = Field(default_factory=list)  # things the profile added that the person has since taken out of the brief
    overridden: list[str] = Field(default_factory=list)  # saved preferences set aside because the current request asked for otherwise


class Question(BaseModel):
    field: str
    text: str
    chips: list[str] = Field(default_factory=list)
    skippable: bool = True


class Message(BaseModel):
    role: Literal["user", "assistant"]
    text: str
    at: datetime = Field(default_factory=utcnow)


class SearchBrief(BaseModel):
    summary: str
    queries: list[str]
    constraints: list[str]
    llm_used: bool = False


class PlanSummary(BaseModel):
    """The calendar occasion this conversation is planning, for its owning account only."""

    occasion_id: str
    title: str
    date: Optional[str] = None  # the next date-only occurrence, YYYY-MM-DD
    recipient_id: Optional[str] = None
    recipient_name: Optional[str] = None


class TurnResult(BaseModel):
    plan: Optional[PlanSummary] = None
    conversation_id: str
    reply: str
    requirement: Requirement
    changes: list[str] = Field(default_factory=list)
    question: Optional[Question] = None
    brief: Optional[SearchBrief] = None
    searched: bool = False
    providers: list[ProviderStatus] = Field(default_factory=list)
    recommendations: list[Recommendation] = Field(default_factory=list)  # REAL retailer products only
    ideas: list[Idea] = Field(default_factory=list)  # generated ideas; never mixed into `recommendations`
    search_links: list[SearchLink] = Field(default_factory=list)
    notices: list[str] = Field(default_factory=list)
    integration_available: bool = False
    comparison: Optional[list[Product]] = None
    profile: Optional[ProfileSummary] = None  # set only for a conversation built from a signed-in person's saved profile
