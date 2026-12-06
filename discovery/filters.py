"""HARD constraints. Applied before any subjective scoring; the ranker never overrides them."""
from __future__ import annotations

import re

from .normalizer import NormListing
from .schemas import Requirement

# An exclusion also removes close relatives, so "jewellery" removes necklaces and "perfume" removes fragrances.
SYNONYMS: dict[str, list[str]] = {
    "jewellery": ["jewellery", "jewelry", "necklace", "pendant", "ring", "earring", "earrings", "bracelet", "bangle",
                  "anklet", "choker", "brooch", "cufflink", "cufflinks"],
    "jewelry": ["jewellery", "jewelry", "necklace", "pendant", "ring", "earring", "earrings", "bracelet", "bangle"],
    "perfume": ["perfume", "fragrance", "parfum", "cologne", "deodorant", "attar", "eau de"],
    "fragrance": ["perfume", "fragrance", "parfum", "cologne"],
    "clothing": ["clothing", "shirt", "t-shirt", "tshirt", "dress", "kurta", "saree", "jeans", "hoodie", "jacket", "apparel"],
    "clothes": ["clothing", "shirt", "t-shirt", "tshirt", "dress", "kurta", "saree", "jeans", "hoodie", "apparel"],
    "electronics": ["electronics", "headphones", "earbuds", "speaker", "charger", "power bank", "smartwatch", "camera"],
    "candles": ["candle", "candles"],
    "mugs": ["mug", "mugs"],
    "chocolate": ["chocolate", "chocolates", "truffle"],
    "flowers": ["flower", "flowers", "bouquet"],
    "plants": ["plant", "plants", "planter", "terrarium"],
    "books": ["book", "books", "novel", "paperback", "hardcover"],
    "toys": ["toy", "toys", "plush", "doll"],
    "alcohol": ["alcohol", "wine", "whisky", "whiskey", "vodka", "beer", "rum", "gin"],
    # Added for saved recipient dislikes ("strong fragrances"): everything whose point is its smell. A NEW key: "perfume" and "fragrance"
    # above keep their narrower meaning when a person types them.
    "scents": ["scent", "scents", "scented", "aroma", "aromatherapy", "incense", "fragrance", "fragrances", "perfume", "parfum",
               "cologne", "attar", "deodorant", "eau de"],
}


def expand_exclusions(excluded: list[str]) -> list[str]:
    words: list[str] = []
    for e in excluded:
        e = e.lower().strip()
        words.append(e)
        words += SYNONYMS.get(e, [])
        if e.endswith("s") and len(e) > 3:
            words.append(e[:-1])
    return list(dict.fromkeys(words))


def term_excluded(text: str, excluded: list[str]) -> bool:
    """True when a word or phrase (an interest, a search query) falls under an active exclusion."""
    if not excluded or not text:
        return False
    low = text.lower()
    return any(re.search(rf"\b{re.escape(w)}", low) for w in expand_exclusions(excluded))


def violates_exclusion(l: NormListing, excluded: list[str]) -> bool:
    if not excluded:
        return False
    hay = " ".join(filter(None, [l.title, l.raw.category or "", l.raw.brand or ""])).lower()
    desc = (l.raw.description or "").lower()[:200]
    for w in expand_exclusions(excluded):
        if re.search(rf"\b{re.escape(w)}", hay) or (len(w) > 4 and re.search(rf"\b{re.escape(w)}", desc)):
            return True
    return False


def within_budget(l: NormListing, req: Requirement) -> bool | None:
    """True/False when the price is known, None when it is not (unknown price is never assumed to fit)."""
    p = l.raw.selling_price
    if p is None:
        return None
    r = p.amount_minor / 100
    if req.budget_max is not None and r > req.budget_max:
        return False
    if req.budget_min is not None and r < req.budget_min:
        return False
    return True


def retailer_allowed(l: NormListing, req: Requirement) -> bool:
    if not req.only_retailers:
        return True
    return l.raw.provider in [r.lower() for r in req.only_retailers]


def apply_hard_constraints(listings: list[NormListing], req: Requirement) -> tuple[list[NormListing], dict[str, int]]:
    """Return (kept, drop reasons). Priced items over/under budget, out-of-stock items, excluded categories
    and non-allowed retailers are removed. Items with unknown price are kept but cannot be called 'within budget'."""
    kept, dropped = [], {"budget": 0, "excluded": 0, "out_of_stock": 0, "retailer": 0}
    bad_brands = {b.lower() for b in req.excluded_brands}
    bad_titles = [t.lower() for t in req.excluded_products]
    for l in listings:
        if not retailer_allowed(l, req):
            dropped["retailer"] += 1
        elif violates_exclusion(l, req.excluded_categories):
            dropped["excluded"] += 1
        elif (l.brand and l.brand in bad_brands) or any(t and t in l.title.lower() for t in bad_titles):
            dropped["excluded"] += 1
        elif l.raw.availability == "out_of_stock":
            dropped["out_of_stock"] += 1
        elif within_budget(l, req) is False:
            dropped["budget"] += 1
        else:
            kept.append(l)
    return kept, dropped
