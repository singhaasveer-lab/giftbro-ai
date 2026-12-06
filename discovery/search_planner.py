"""Turn a Requirement into retailer search queries.

Queries are search TERMS, not products. The lexicon below only expands an interest into things a shopper
would type; every actual product still has to come from a retailer provider.
Gemini (llm.py) can produce richer queries; this deterministic planner is the always-available fallback
and also validates anything the model proposes.
"""
from __future__ import annotations

import re

from .schemas import Requirement, SearchBrief

# interest -> shopper search phrases (expansion only)
EXPANSIONS: dict[str, list[str]] = {
    "painting": ["watercolor paint set", "acrylic paint kit", "sketchbook", "canvas set"],
    "art": ["art supplies set", "sketchbook", "calligraphy pen set"],
    "drawing": ["sketching pencil set", "sketchbook", "colour pencils"],
    "reading": ["hardcover journal", "book light", "bookmark set", "book lover gift"],
    "books": ["book light", "bookmark set", "reading journal"],
    "travel": ["passport holder", "travel organiser", "scratch off world map", "packing cubes"],
    "travelling": ["passport holder", "travel organiser", "scratch off world map", "packing cubes"],
    "cooking": ["spice box", "apron", "pour over coffee set", "baking tools"],
    "baking": ["baking tools", "cookie cutters set", "apron"],
    "coffee": ["pour over coffee set", "coffee mug", "coffee grinder"],
    "tea": ["tea infuser set", "tea sampler", "ceramic teapot"],
    "fitness": ["yoga mat", "water bottle", "resistance bands", "fitness tracker band"],
    "yoga": ["yoga mat", "yoga block set", "meditation cushion"],
    "music": ["wireless earbuds", "bluetooth speaker", "vinyl record coaster"],
    "gaming": ["gaming mouse pad", "controller stand", "gaming headset"],
    "tech": ["wireless earbuds", "portable power bank", "smart desk accessory"],
    "technology": ["wireless earbuds", "portable power bank", "smart desk accessory"],
    "photography": ["photo frame", "camera strap", "photo album"],
    "plants": ["self watering planter", "indoor plant kit", "terrarium kit"],
    "gardening": ["gardening tool set", "indoor herb kit", "planter"],
    "pets": ["pet photo frame", "dog accessories", "cat toys"],
    "handmade": ["handmade gift", "macrame wall hanging", "handcrafted decor"],
    "cricket": ["cricket gear", "sports water bottle", "team jersey"],
    "chess": ["chess set", "board game", "travel chess"],
    "skincare": ["skincare gift set", "face roller", "bath set"],
    "yoga mats": ["yoga mat"],
    "dancing": ["dance accessories", "bluetooth speaker"],
    "movies": ["movie night kit", "popcorn maker", "projector"],
    "writing": ["fountain pen", "leather journal", "stationery set"],
}

RELATION_QUERIES = {
    "girlfriend": "gift for girlfriend", "boyfriend": "gift for boyfriend", "wife": "gift for wife",
    "husband": "gift for husband", "partner": "gift for partner", "mother": "gift for mother",
    "father": "gift for father", "sister": "gift for sister", "brother": "gift for brother",
    "friend": "gift for friend", "best friend": "gift for best friend", "colleague": "gift for colleague",
    "boss": "gift for boss", "mentor": "gift for mentor", "teacher": "gift for teacher",
}

STYLE_PHRASES = {
    "romantic": "romantic gift", "handmade": "handmade", "personalised": "personalised",
    "practical": "useful", "funny": "funny gift", "minimalist": "minimalist",
    "eco-friendly": "eco friendly", "sentimental": "keepsake",
}

UNUSUAL_SUFFIX = ["unique", "diy kit"]


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", s.lower()).strip()


def excluded_hit(text: str, excluded: list[str]) -> bool:
    low = text.lower()
    from .filters import expand_exclusions
    return any(re.search(rf"\b{re.escape(w)}", low) for w in expand_exclusions(excluded))


def valid_query(q: str) -> bool:
    return 3 <= len(q) <= 80 and not re.search(r"https?://|www\.|[<>{}]", q)


# interest -> the word a shopper would use in a "... gifts" query
INTEREST_TERMS = {
    "travelling": "travel", "traveling": "travel", "reading": "book lover", "books": "book lover",
    "cooking": "cooking", "baking": "baking", "plants": "plant lover", "pets": "pet lover",
    "tech": "tech", "technology": "tech", "fitness": "fitness", "music": "music lover",
}
# requested style -> query prefix, in priority order
STYLE_PREFIX = [
    ("creative", "creative"), ("unusual", "unique"), ("quirky", "quirky"), ("romantic", "romantic"),
    ("handmade", "handmade"), ("personalised", "personalised"), ("sentimental", "keepsake"),
    ("practical", "useful"), ("funny", "funny"), ("minimalist", "minimalist"), ("eco-friendly", "eco friendly"),
    ("premium", "premium"), ("classy", "elegant"), ("traditional", "traditional"), ("trendy", "trendy"),
]


def style_prefixes(req: Requirement) -> list[str]:
    wanted = [s.lower() for s in req.gift_style]
    if req.novelty == "unusual":
        wanted.append("unusual")
    if req.personalization:
        wanted.append("personalised")
    if req.price_preference == "premium":
        wanted.append("premium")
    out = [prefix for key, prefix in STYLE_PREFIX if key in wanted]
    return list(dict.fromkeys(out))


def plan_queries(req: Requirement, *, variation: int = 0, avoid: list[str] | None = None,
                 max_queries: int = 6) -> list[str]:
    """Queries from the EFFECTIVE brief: active interests (exclusions already applied), current styles,
    recipient and occasion. Budget is not put into the query text; it is sent to each retailer as a
    price filter and enforced again as a hard constraint, which is more reliable than keywords.
    Nothing that falls under an active exclusion can be emitted."""
    avoid_set = {a.lower() for a in (avoid or [])}
    out: list[str] = []

    def add(q: str):
        q = " ".join(q.split())
        if valid_query(q) and q.lower() not in avoid_set and q.lower() not in [x.lower() for x in out] \
                and not excluded_hit(q, req.excluded_categories) \
                and not any(b.lower() in q.lower() for b in req.excluded_brands):
            out.append(q)

    rel = (req.relationship or "").lower()
    for_whom = f" for {rel}" if rel else ""
    styles = style_prefixes(req)
    interests = req.active_interests[:3]

    for idx, interest in enumerate(interests):
        key = _norm(interest)
        term = INTEREST_TERMS.get(key, key)
        prefix = styles[(idx + variation) % len(styles)] + " " if styles else ""
        add(f"{prefix}{term} gifts{for_whom}")
        phrases = EXPANSIONS.get(key) or next((v for k, v in EXPANSIONS.items() if k in key or key in k), None)
        if phrases:
            add(phrases[(idx + variation) % len(phrases)])
            if len(interests) == 1:
                add(phrases[(idx + variation + 1) % len(phrases)])
    if not interests:
        for prefix in styles[:2]:
            add(f"{prefix} {req.occasion} gifts{for_whom}" if req.occasion else f"{prefix} gifts{for_whom}")
    elif len(styles) > 1:
        add(f"{styles[(variation + 1) % len(styles)]} gifts{for_whom}")
    if rel:
        add(f"{req.occasion} gift for {rel}" if req.occasion else f"gift for {rel}")
    elif req.occasion:
        add(f"{req.occasion} gift")
    for b in req.preferred_brands[:2]:
        if out:
            add(f"{b} {out[0]}")
    if not out:
        add("gift ideas")
    return out[:max_queries]


def build_brief(req: Requirement, queries: list[str], llm_used: bool = False) -> SearchBrief:
    """The brief describes the EFFECTIVE requirement: the same object the planner, filters and ranker use."""
    who = req.relationship or "the recipient"
    summary = f"Looking for a gift for {who}"
    if req.occasion:
        summary += f" for {req.occasion}"
    active = req.active_interests
    if active:
        summary += f", who enjoys {', '.join(active)}"
    constraints = []
    if req.budget_label:
        constraints.append(f"Budget: {req.budget_label}")
    avoiding = req.excluded_categories + [f"brand {b}" for b in req.excluded_brands]
    if avoiding:
        constraints.append("Avoiding: " + ", ".join(avoiding))
    styles = list(req.gift_style) + (["unusual"] if req.novelty == "unusual" and "unusual" not in req.gift_style else [])
    if styles:
        constraints.append("Style: " + ", ".join(styles))
    if req.price_preference != "any":
        constraints.append(f"Price preference: {req.price_preference}")
    if req.only_retailers:
        constraints.append("Only: " + ", ".join(req.only_retailers))
    suppressed = [i for i in req.interests if i not in active]
    if suppressed:
        constraints.append("Not searched (excluded): " + ", ".join(suppressed))
    return SearchBrief(summary=summary + ".", queries=queries, constraints=constraints, llm_used=llm_used)
