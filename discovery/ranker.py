"""Gift-suitability ranking. Subjective scoring only: hard constraints were already enforced in filters.py.

The score is computed from retailer data and the user's requirement; it is NOT a model's self-assigned
compatibility number. Price is one input (value, budget fit) and never the sort key by itself.
"""
from __future__ import annotations

import re
from typing import Optional

from .matcher import jaccard
from .normalizer import tokenize
from .schemas import Money, Product, Recommendation, Requirement, ScoreBreakdown
from .search_planner import EXPANSIONS

UNIQUE_WORDS = {"handmade", "handcrafted", "artisan", "diy", "kit", "custom", "personalised", "personalized",
                "engraved", "vintage", "scratch", "macrame", "terrarium", "origami", "calligraphy", "keepsake"}
PERSONAL_WORDS = {"personalised", "personalized", "custom", "customised", "customized", "engraved", "monogram",
                  "handmade", "handcrafted", "photo"}
PRACTICAL_WORDS = {"organiser", "organizer", "holder", "bottle", "stand", "case", "tool", "tools", "mat", "bag",
                   "wallet", "kit", "set", "light", "dripper", "planter", "frame"}
OCCASION_WORDS = {
    "birthday": {"birthday", "celebration", "party", "gift"}, "anniversary": {"anniversary", "couple", "romantic", "keepsake"},
    "housewarming": {"home", "decor", "plant", "planter", "candle", "kitchen"}, "wedding": {"wedding", "couple", "keepsake"},
    "thank you": {"thank", "card", "hamper"}, "valentine's day": {"romantic", "love", "heart", "couple"},
    "diwali": {"diya", "festive", "lantern", "sweets", "decor"},
}
WEIGHTS = {"suitability": 0.30, "occasion": 0.08, "budget": 0.14, "personalization": 0.10,
           "uniqueness": 0.14, "practicality": 0.10, "value": 0.14}


def _text(p: Product) -> str:
    return " ".join(filter(None, [p.title, p.brand, p.category, (p.description or "")[:300]])).lower()


def interest_matches(p: Product, req: Requirement) -> list[tuple[str, str]]:
    """[(interest, evidence)] for every interest this product genuinely relates to."""
    text, toks = _text(p), set(tokenize(_text(p)))
    out = []
    for interest in req.active_interests:
        key = re.sub(r"[^a-z0-9 ]", "", interest.lower()).strip()
        base = key.split()[0] if key else ""
        phrases = EXPANSIONS.get(key) or next((v for k, v in EXPANSIONS.items() if k in key or key in k), [])
        stem = base[:5] if len(base) >= 5 else base
        if stem and (stem in text):
            out.append((interest, f"the title or details mention '{base}'"))
            continue
        if any(q.lower() in [x.lower() for x in phrases] for q in p.queries):
            out.append((interest, "it was found by searching a related term for this interest"))
            continue
        if any(set(tokenize(ph)) <= toks for ph in phrases):
            out.append((interest, "it matches a product type linked to this interest"))
    return out


def score_product(p: Product, req: Requirement, brand_counts: dict[str, int], n: int,
                  profile=None) -> tuple[float, ScoreBreakdown, list[str], Optional[bool]]:
    """`profile` (a discovery.profile.ProfileContext, optional) only changes how a reason is WORDED: an interest or style that really
    came from the person's saved profile says so, and one recorded by a quiz or inferred from notes is never called "saved"."""
    text, toks = _text(p), set(tokenize(_text(p)))
    reasons: list[str] = []

    # suitability
    matches = interest_matches(p, req)
    if req.active_interests:
        suit = len(matches) / len(req.active_interests)
        for interest, why in matches[:2]:
            if profile is not None and profile.has_interest(interest):
                reasons.append(f"Relates to {profile.label}'s saved interest in {interest} ({why}).")
            else:
                reasons.append(f"Relates to their interest in {interest} ({why}).")
    else:
        suit = 0.5
    style_hits = [s for s in req.gift_style if s.lower() in text or s.lower() in " ".join(p.queries).lower()]
    if style_hits:
        suit = min(1.0, suit + 0.15 * len(style_hits))
        from_profile = [s for s in style_hits if profile is not None and profile.style_reason(s)]
        for s in from_profile:
            reasons.append(f"{profile.style_reason(s)}.")
        others = [s for s in style_hits if s not in from_profile]
        if others:
            reasons.append(f"Fits the requested style: {', '.join(others)}.")
    if req.preferred_brands and p.brand and p.brand.lower() in [b.lower() for b in req.preferred_brands]:
        suit = min(1.0, suit + 0.2)
        reasons.append(f"From a preferred brand ({p.brand}).")

    # occasion
    words = OCCASION_WORDS.get((req.occasion or "").lower())
    if words:
        occ = 1.0 if words & toks else 0.35
        if words & toks:
            reasons.append(f"Suits a {req.occasion} gift.")
    else:
        occ = 0.5

    # budget (price is read from the best comparable offer, falling back to any listed price)
    prices = [o.selling_price.amount_minor / 100 for o in p.offers if o.selling_price]
    price = min(prices) if prices else None
    within = None
    if price is None:
        bud = 0.3
    elif req.budget_max:
        within = price <= req.budget_max and (req.budget_min is None or price >= req.budget_min)
        ratio = price / req.budget_max
        if not within:
            bud = 0.0
        elif req.price_preference == "affordable":
            bud = 1.0 - 0.6 * ratio
        elif req.price_preference == "premium":
            bud = 0.4 + 0.6 * ratio
        else:
            bud = 0.55 + 0.45 * min(1.0, ratio * 1.2) if ratio < 0.2 else 0.85 + 0.15 * (1 - abs(0.7 - ratio))
        if within:
            reasons.append(f"Listed at {Money(amount_minor=int(price * 100)).display()}, within your "
                           f"₹{req.budget_max:,} budget.")
    else:
        bud = 0.6

    # personalization / uniqueness / practicality
    pers = 1.0 if PERSONAL_WORDS & toks else 0.3
    if req.personalization and PERSONAL_WORDS & toks:
        reasons.append("Offers personalisation.")
    uniq_hits = UNIQUE_WORDS & toks
    brand_rarity = 1.0 / max(1, brand_counts.get((p.brand or "").lower(), 1)) if p.brand else 0.5
    uniq = min(1.0, 0.35 + 0.25 * len(uniq_hits) + 0.3 * brand_rarity)
    if req.novelty == "unusual" and uniq_hits:
        reasons.append("A less common choice " + f"({', '.join(sorted(uniq_hits)[:2])}).")
    prac = 0.45 + 0.15 * len(PRACTICAL_WORDS & toks)
    prac = min(1.0, prac + (0.2 if "practical" in [s.lower() for s in req.gift_style] else 0))

    # value: verified discount versus listed price, plus multi-retailer availability
    val = 0.4
    best = p.comparison.lowest or (p.offers[0] if p.offers else None)
    if best and best.listed_price and best.selling_price and best.listed_price.amount_minor > best.selling_price.amount_minor:
        disc = 1 - best.selling_price.amount_minor / best.listed_price.amount_minor
        val = min(1.0, 0.4 + disc)
        reasons.append(f"Listed {round(disc * 100)}% below its list price.")
    if p.comparison.comparable_offers >= 2 and p.comparison.potential_savings:
        val = min(1.0, val + 0.15)

    w = dict(WEIGHTS)
    if req.novelty == "unusual":
        w["uniqueness"] += 0.12
        w["practicality"] -= 0.06
        w["value"] -= 0.06
    total = sum(w.values())
    bd = ScoreBreakdown(suitability=round(suit, 3), occasion=round(occ, 3), budget=round(bud, 3),
                        personalization=round(pers, 3), uniqueness=round(uniq, 3),
                        practicality=round(min(prac, 1.0), 3), value=round(val, 3))
    score = (w["suitability"] * suit + w["occasion"] * occ + w["budget"] * bud + w["personalization"] * pers
             + w["uniqueness"] * uniq + w["practicality"] * min(prac, 1.0) + w["value"] * val) / total
    return round(score * 100, 1), bd, reasons, within


def _sim(a: Product, b: Product) -> float:
    s = jaccard(tokenize(a.title), tokenize(b.title))
    if a.brand and a.brand == b.brand:
        s += 0.25
    if a.category and a.category == b.category:
        s += 0.2
    return min(1.0, s)


def rank(products: list[Product], req: Requirement, top_n: int = 8, min_n: int = 5,
         diversity: float = 0.35, exclude_ids: Optional[set] = None, profile=None) -> list[Recommendation]:
    exclude_ids = exclude_ids or set()
    pool = [p for p in products if p.id not in exclude_ids]
    if not pool:
        return []
    brand_counts: dict[str, int] = {}
    for p in pool:
        if p.brand:
            brand_counts[p.brand.lower()] = brand_counts.get(p.brand.lower(), 0) + 1
    scored = []
    for p in pool:
        sc, bd, reasons, within = score_product(p, req, brand_counts, len(pool), profile)
        scored.append((sc, p, bd, reasons, within))
    scored.sort(key=lambda t: t[0], reverse=True)

    # greedy diversity selection (maximal marginal relevance): avoids returning near-duplicates
    chosen: list[tuple] = []
    remaining = scored[:]
    while remaining and len(chosen) < top_n:
        best, best_val = None, -1e9
        for item in remaining:
            penalty = max((_sim(item[1], c[1]) for c in chosen), default=0.0)
            val = item[0] - diversity * 100 * penalty
            if val > best_val:
                best, best_val = item, val
        chosen.append(best)
        remaining.remove(best)

    chosen.sort(key=lambda t: t[0], reverse=True)  # diversity picks the set; display best-first
    recs = []
    for i, (sc, p, bd, reasons, within) in enumerate(chosen, start=1):
        prices = [o.selling_price.amount_minor for o in p.offers if o.selling_price]
        rng = None
        if len(prices) >= 2 and max(prices) != min(prices):
            rng = f"{Money(amount_minor=min(prices)).display()} - {Money(amount_minor=max(prices)).display()}"
        elif prices:
            rng = Money(amount_minor=prices[0]).display()
        label = None
        if p.comparison.comparable_offers >= 2 and p.comparison.potential_savings and p.comparison.lowest:
            label = f"Lowest price: {p.comparison.lowest.retailer}"
        recs.append(Recommendation(rank=i, product=p, score=sc, breakdown=bd, reasons=reasons or
                                   ["Matched your search; no specific preference signals applied."],
                                   within_budget=within, price_range=rng, best_price_label=label))
    return recs
