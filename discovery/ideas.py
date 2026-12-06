"""Gift IDEAS: clearly labelled suggestions generated from the brief. They are NOT products.

Why this exists. Real products can only come from a retailer provider (see product_discovery.py). Until one is connected, and
whenever a search finds nothing, the user still deserves a useful answer. An idea is a thing worth looking for ("Yoga mat",
"Personalised photo frame"), chosen because of something the user actually said, with one-click search links to retailers'
own search pages.

Honesty rules, all enforced by tests:
  * An idea has no price, stock, rating, brand or product link. It is a different type (`Idea`) from `Product`, and the two
    are returned in different fields, so they can never be mixed up.
  * Every title comes from the built-in lexicon below. User text is only ever used for matching, never copied into a title
    or a link, so it cannot inject anything into an idea.
  * The user's hard constraints apply: excluded categories (with synonyms), excluded brands and ruled-out products never appear.
  * Every reason names something the user said or chose (an interest, a style, the occasion, the relationship).

Deterministic: no network, no model call, no randomness. The same brief always gives the same ideas, in the same order.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Iterable, Optional

from .filters import term_excluded
from .providers import search_links
from .replies import possessive
from .schemas import Idea, Requirement
from .search_planner import EXPANSIONS, _norm

MAX_IDEAS = 6
MAX_PER_GROUP = 2  # first pass: at most this many ideas from one interest/style, so the list is varied

# ------------------------------------------------------------------------------------------------ lexicon
# Phrases are things a shopper would search for. They are generic on purpose: no brands, no claims.

# More interests than the search planner expands. Merged with search_planner.EXPANSIONS (not duplicated).
EXTRA_INTEREST: dict[str, list[str]] = {
    "jewellery": ["jewellery box", "charm bracelet", "birthstone pendant"],
    "perfume": ["perfume gift set", "attar gift set"],
    "fashion": ["silk scarf", "leather wallet", "tote bag"],
    "home decor": ["table lamp", "wall art print", "cushion cover set"],
    "decor": ["table lamp", "wall art print", "decorative vase"],
    "kitchen": ["spice box", "cast iron pan", "knife set"],
    "wellness": ["aromatherapy diffuser", "herbal tea sampler", "massage roller"],
    "meditation": ["meditation cushion", "singing bowl", "mindfulness journal"],
    "hiking": ["trekking backpack", "insulated bottle", "headlamp"],
    "camping": ["camping lantern", "compact hammock", "insulated bottle"],
    "outdoors": ["trekking backpack", "insulated bottle", "headlamp"],
    "cycling": ["cycling water bottle", "bike phone mount", "bike light set"],
    "running": ["running armband", "sports water bottle", "reflective running vest"],
    "swimming": ["swim goggles", "quick dry towel", "waterproof pouch"],
    "football": ["football", "football jersey", "goalkeeper gloves"],
    "badminton": ["badminton racket set", "shuttlecock tube", "sports grip tape"],
    "anime": ["anime poster set", "manga box set", "enamel pin set"],
    "comics": ["graphic novel", "comic book storage box"],
    "board games": ["board game", "card game", "puzzle game"],
    "puzzles": ["jigsaw puzzle", "wooden puzzle", "brain teaser set"],
    "knitting": ["knitting kit", "yarn set", "crochet hook set"],
    "crochet": ["crochet kit", "yarn set", "crochet hook set"],
    "pottery": ["pottery kit", "air dry clay set"],
    "calligraphy": ["calligraphy pen set", "brush pen set", "practice pad"],
    "poetry": ["poetry collection", "leather journal", "fountain pen"],
    "singing": ["karaoke microphone", "vocal warm up journal"],
    "guitar": ["guitar picks set", "guitar strap", "capo"],
    "piano": ["piano music book", "keyboard stand"],
    "sweets": ["gourmet sweet box", "dry fruit gift box"],
    "chocolate": ["artisan chocolate box", "hot chocolate set"],
    "cars": ["car organiser", "phone holder for car", "car care kit"],
    "kids": ["building blocks set", "activity book", "art kit for kids"],
    "baby": ["baby keepsake frame", "soft toy set", "muslin swaddle set"],
    "dogs": ["dog accessories", "pet photo frame", "dog treats jar"],
    "cats": ["cat toys", "pet photo frame", "cat scratching post"],
    "diy": ["diy kit", "craft supplies box", "mini toolkit"],
    "stationery": ["stationery set", "leather journal", "fountain pen"],
    "journaling": ["leather journal", "sticker set", "gel pen set"],
    "spirituality": ["incense holder", "prayer beads", "brass diya set"],
    "makeup": ["makeup organiser", "brush set", "vanity mirror"],
    "watches": ["watch winder box", "watch strap set"],
    "bags": ["tote bag", "sling bag", "laptop bag"],
    "sneakers": ["sneaker cleaning kit", "shoe storage box"],
    "trekking": ["trekking backpack", "headlamp", "insulated bottle"],
    "wine": ["wine glass set", "bottle stopper set"],
}

# Requested style -> ideas. Keys match requirements.STYLE_CUES values and the personality chips.
STYLE_IDEAS: dict[str, list[str]] = {
    "romantic": ["couple keepsake frame", "scented candle set", "personalised love letter box"],
    "sentimental": ["photo album", "memory jar", "personalised photo frame"],
    "handmade": ["handcrafted decor", "macrame wall hanging", "handmade gift hamper"],
    "personalised": ["personalised photo frame", "engraved keychain", "custom name mug"],
    "practical": ["desk organiser", "insulated bottle", "multi charger"],
    "funny": ["quirky desk toy", "funny mug", "joke book"],
    "quirky": ["quirky desk toy", "novelty socks set", "mini cactus planter"],
    "creative": ["diy kit", "sketchbook", "calligraphy pen set"],
    "minimalist": ["minimalist wallet", "ceramic planter", "linen cushion cover"],
    "eco-friendly": ["bamboo toothbrush set", "reusable bottle", "organic tea sampler"],
    "premium": ["leather journal", "luxury gift hamper", "crystal glass set"],
    "classy": ["leather journal", "fountain pen", "crystal glass set"],
    "traditional": ["brass diya set", "silk stole", "dry fruit gift box"],
    "trendy": ["tote bag", "enamel pin set", "wireless earbuds"],
    "unusual": ["terrarium kit", "star map print", "constellation lamp"],
    "adventurous": ["trekking backpack", "action camera mount", "travel journal"],
}

OCCASION_IDEAS: dict[str, list[str]] = {
    "birthday": ["personalised photo frame", "gift hamper", "scented candle set"],
    "anniversary": ["couple keepsake frame", "scratch off world map", "photo album"],
    "wedding": ["couple keepsake frame", "decorative vase", "wine glass set"],
    "housewarming": ["indoor plant kit", "table lamp", "wall art print"],
    "graduation": ["leather journal", "fountain pen", "desk organiser"],
    "farewell": ["memory jar", "leather journal", "photo album"],
    "valentine's day": ["couple keepsake frame", "scented candle set", "charm bracelet"],
    "diwali": ["brass diya set", "dry fruit gift box", "gourmet sweet box"],
    "raksha bandhan": ["rakhi gift hamper", "dry fruit gift box", "personalised keychain"],
    "christmas": ["gift hamper", "scented candle set", "hot chocolate set"],
    "thank you": ["herbal tea sampler", "indoor plant kit", "gift hamper"],
    "promotion": ["leather journal", "desk organiser", "fountain pen"],
    "retirement": ["photo album", "indoor plant kit", "leather journal"],
    "baby shower": ["baby keepsake frame", "soft toy set", "muslin swaddle set"],
    "engagement": ["couple keepsake frame", "wine glass set", "photo album"],
    "mother's day": ["indoor plant kit", "photo album", "herbal tea sampler"],
    "father's day": ["leather wallet", "desk organiser", "coffee mug"],
    "eid": ["dry fruit gift box", "attar gift set", "gourmet sweet box"],
    "holi": ["herbal gulal set", "gourmet sweet box", "gift hamper"],
    "just because": ["herbal tea sampler", "indoor plant kit", "scented candle set"],
    "new job": ["desk organiser", "leather journal", "insulated bottle"],
    "get well": ["herbal tea sampler", "book light", "cosy throw blanket"],
}

RELATIONSHIP_IDEAS: dict[str, list[str]] = {
    "girlfriend": ["personalised photo frame", "charm bracelet"],
    "boyfriend": ["leather wallet", "personalised photo frame"],
    "wife": ["personalised photo frame", "scented candle set"],
    "husband": ["leather wallet", "coffee mug"],
    "partner": ["couple keepsake frame", "photo album"],
    "mother": ["indoor plant kit", "herbal tea sampler"],
    "father": ["leather wallet", "desk organiser"],
    "parents": ["photo album", "indoor plant kit"],
    "sister": ["tote bag", "personalised keychain"],
    "brother": ["desk organiser", "insulated bottle"],
    "friend": ["gift hamper", "board game"],
    "best friend": ["friendship photo frame", "board game"],
    "colleague": ["desk organiser", "coffee mug"],
    "boss": ["leather journal", "fountain pen"],
    "mentor": ["leather journal", "fountain pen"],
    "teacher": ["personalised pen set", "desk plant"],
    "grandmother": ["photo album", "herbal tea sampler"],
    "grandfather": ["photo album", "reading glasses case"],
    "daughter": ["sketchbook", "jewellery box"],
    "son": ["building blocks set", "sports water bottle"],
    "uncle": ["coffee mug", "leather wallet"],
    "aunt": ["indoor plant kit", "herbal tea sampler"],
    "cousin": ["board game", "tote bag"],
    "neighbour": ["indoor plant kit", "gourmet sweet box"],
    "classmate": ["stationery set", "sketchbook"],
}

# Shown only while the brief is still too thin to say anything more specific.
GENERIC_IDEAS = ["gift hamper", "personalised photo frame", "indoor plant kit", "leather journal", "herbal tea sampler"]

# Ideas that usually cost more than a small budget allows. This is a COARSE filter, never displayed and never a price claim:
# it only hides these ideas when the user's stated maximum is below PREMIUM_FLOOR (or they asked for "affordable").
PREMIUM_IDEAS = frozenset({"projector", "fitness tracker band", "gaming headset", "wireless earbuds", "bluetooth speaker",
                           "action camera mount", "luxury gift hamper", "crystal glass set"})
PREMIUM_FLOOR = 1500  # rupees

# ------------------------------------------------------------------------------------------------ build
_W_INTEREST, _W_STYLE, _W_PERSONALITY, _W_OCCASION, _W_RELATIONSHIP = 3.0, 2.0, 1.5, 1.0, 1.0


@dataclass
class _Candidate:
    title: str
    score: float = 0.0
    reasons: list[str] = field(default_factory=list)
    group: str = ""  # the strongest source ("interest:painting"), used to keep the list varied
    best: float = 0.0


def idea_id(title: str) -> str:
    return hashlib.sha256(title.strip().lower().encode()).hexdigest()[:12]


def _nice(phrase: str) -> str:
    return phrase[:1].upper() + phrase[1:]


def _interest_phrases(key: str) -> list[str]:
    exact = list(EXPANSIONS.get(key, [])) + EXTRA_INTEREST.get(key, [])
    if exact:
        return list(dict.fromkeys(exact))
    if len(key) < 4:
        return []
    out: list[str] = []
    for table in (EXPANSIONS, EXTRA_INTEREST):
        for k, v in table.items():
            if len(k) >= 4 and (k in key or key in k):
                out += v
    return list(dict.fromkeys(out))


def _wanted_styles(req: Requirement, profile=None) -> list[tuple[str, str, float]]:
    """(style key, reason, weight) for every style the user asked for or described, in a stable order. A style that came from the
    person's saved profile is worded by who recorded it (see discovery.profile); everything else keeps the conversational wording."""
    out: list[tuple[str, str, float]] = []
    seen: set[str] = set()

    def add(key: str, reason: str, weight: float) -> None:
        if key in STYLE_IDEAS and key not in seen:
            seen.add(key)
            out.append((key, reason, weight))

    for s in req.gift_style:
        add(s.lower(), (profile.style_reason(s) if profile is not None else None) or f"Fits the {s.lower()} style you asked for", _W_STYLE)
    if req.novelty == "unusual":
        add("unusual", "An unusual pick, as you asked", _W_STYLE)
    if req.personalization:
        add("personalised", "Can be personalised, as you asked", _W_STYLE)
    if req.price_preference == "premium":
        add("premium", "Leans premium, as you asked", _W_STYLE)
    for p in req.personality:
        add(p.lower(), (profile.trait_reason(p) if profile is not None else None) or f"Suits the {p.lower()} personality you described", _W_PERSONALITY)
    return out


def suggest_ideas(req: Requirement, *, limit: int = MAX_IDEAS, exclude_ids: Iterable[str] = (), profile=None) -> list[Idea]:
    return [i for i, _ in suggest_grouped(req, limit=limit, exclude_ids=exclude_ids, profile=profile)]


def suggest_grouped(req: Requirement, *, limit: int = MAX_IDEAS, exclude_ids: Iterable[str] = (), profile=None) -> list[tuple[Idea, str]]:
    """Each idea with the strongest source that suggested it ("interest:painting", "occasion:birthday"), which the bundler uses as a
    category so a bundle is not three gifts of one kind. Up to `limit` ideas for this requirement, best first. `exclude_ids` are ideas already shown or dismissed. `profile` (a
    discovery.profile.ProfileContext) only changes how a reason is worded: what truly came from a saved profile says so."""
    skip = set(exclude_ids)
    cands: dict[str, _Candidate] = {}

    def offer(phrase: str, weight: float, reason: str, group: str) -> None:
        title = _nice(phrase)
        c = cands.setdefault(idea_id(title), _Candidate(title=title))
        c.score += weight
        if reason not in c.reasons:
            c.reasons.append(reason)
        if weight > c.best:
            c.best, c.group = weight, group

    his = possessive(req)
    for interest in req.active_interests[:4]:
        key = _norm(interest)
        saved = profile is not None and profile.has_interest(interest)
        why = f"Matches {profile.label}'s saved interest in {interest.lower()}" if saved else f"Matches {his} interest in {interest.lower()}"
        for phrase in _interest_phrases(key):
            offer(phrase, _W_INTEREST, why, f"interest:{key}")
    for key, reason, weight in _wanted_styles(req, profile):
        for phrase in STYLE_IDEAS[key]:
            offer(phrase, weight, reason, f"style:{key}")
    occasion = (req.occasion or "").lower()
    for phrase in OCCASION_IDEAS.get(occasion, []):
        offer(phrase, _W_OCCASION, f"Suits the occasion: {occasion}", f"occasion:{occasion}")
    relationship = (req.relationship or "").lower()
    for phrase in RELATIONSHIP_IDEAS.get(relationship, []):
        offer(phrase, _W_RELATIONSHIP, f"Chosen with your {relationship} in mind", f"relationship:{relationship}")
    if not cands:
        for phrase in GENERIC_IDEAS:
            offer(phrase, 0.5, "A general idea while the brief is still short", "generic")

    # --- hard constraints and budget sense
    cheap_only = (req.budget_max is not None and req.budget_max < PREMIUM_FLOOR) or req.price_preference == "affordable"
    bad_brands = [b.lower() for b in req.excluded_brands]
    bad_titles = [t.lower() for t in req.excluded_products if t]
    kept: list[tuple[str, _Candidate]] = []
    for iid, c in cands.items():
        low = c.title.lower()
        if iid in skip or term_excluded(c.title, req.excluded_categories):
            continue
        if any(b in low for b in bad_brands) or any(t in low for t in bad_titles):
            continue
        if low in PREMIUM_IDEAS:
            if cheap_only:
                continue
            if req.price_preference == "premium":
                c.score += 1.0
        kept.append((iid, c))

    # stable order: score high to low; ties keep the order they were offered (interests first)
    order = {iid: n for n, (iid, _) in enumerate(kept)}
    kept.sort(key=lambda kv: (-kv[1].score, order[kv[0]]))

    chosen: list[tuple[str, _Candidate]] = []
    per_group: dict[str, int] = {}
    for iid, c in kept:  # first pass keeps the list varied
        if len(chosen) >= limit:
            break
        if per_group.get(c.group, 0) < MAX_PER_GROUP:
            chosen.append((iid, c))
            per_group[c.group] = per_group.get(c.group, 0) + 1
    if len(chosen) < limit:  # second pass fills any remaining room
        have = {iid for iid, _ in chosen}
        chosen += [(iid, c) for iid, c in kept if iid not in have][: limit - len(chosen)]

    return [(Idea(id=iid, title=c.title, reasons=c.reasons[:3], search_links=_links_for(c.title, req)), c.group) for iid, c in chosen]


def _links_for(title: str, req: Requirement):
    """Search links for an idea. When the user limited the search to certain retailers, ONLY those retailers' links are offered.
    If none of them has a search page we can build (for example Myntra), the idea carries no links at all: the user chose that
    store, so we never point them at stores they did not choose. The UI then tells them to search that store themselves."""
    links = search_links(title.lower())
    if req.only_retailers:
        wanted = [r.lower() for r in req.only_retailers]
        return [l for l in links if any(w in l.retailer.lower() for w in wanted)]
    return links


def find_idea(ideas: list[Idea], idea_id_: Optional[str]) -> Optional[Idea]:
    return next((i for i in ideas if i.id == idea_id_), None)
