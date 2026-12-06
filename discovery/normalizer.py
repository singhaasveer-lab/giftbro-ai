"""Normalise provider listings into comparable form. Pure functions, no network, no guessing."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from .schemas import RawListing

STOP = {
    "the", "a", "an", "and", "or", "for", "with", "of", "in", "to", "by", "set", "pack", "combo", "new",
    "free", "gift", "gifts", "premium", "original", "genuine", "best", "official", "mock", "from", "on",
}
COLORS = {
    "black", "white", "red", "blue", "green", "yellow", "pink", "purple", "orange", "grey", "gray", "brown",
    "silver", "gold", "beige", "navy", "maroon", "cream", "rose", "multicolor", "multicolour", "teal",
}
SIZE_TOKENS = {"xs", "s", "m", "l", "xl", "xxl", "xxxl", "small", "medium", "large"}
_UNIT = re.compile(r"\b(\d+(?:\.\d+)?)\s?(gb|tb|mb|ml|l|ltr|litre|g|gm|kg|mm|cm|inch|inches|in|w|mah|gsm|pcs|pieces)\b")
_PACK = re.compile(r"\bpack of (\d+)\b|\b(\d+)\s?(?:pcs|pieces|pack)\b")


def clean_title(title: str) -> str:
    t = re.sub(r"^\[mock\]\s*", "", title.strip(), flags=re.I)
    t = re.sub(r"\s+", " ", t)
    return t[:300]


def tokenize(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", text.lower())]


@dataclass
class NormListing:
    raw: RawListing
    title: str
    brand: Optional[str]
    tokens: set[str]
    core_tokens: frozenset  # tokens that identify the model (no colours / sizes / units / stop words)
    spec: frozenset  # variant-defining facts (colours, storage/size units, sizes, pack counts)
    gtin: Optional[str]
    mpn: Optional[str]
    queries: list[str] = field(default_factory=list)


def _spec_from(listing: RawListing, title: str) -> frozenset:
    spec = set()
    low = title.lower()
    for m in _UNIT.finditer(low):
        unit = {"ltr": "l", "litre": "l", "gm": "g", "inches": "in", "inch": "in", "pieces": "pcs"}.get(m.group(2), m.group(2))
        spec.add(f"{m.group(1)}{unit}")
    for m in _PACK.finditer(low):
        spec.add("pack" + (m.group(1) or m.group(2)))
    for w in tokenize(low):
        if w in COLORS or w in SIZE_TOKENS:
            spec.add(w)
    for k, v in listing.variant.items():
        for w in tokenize(str(v)):
            spec.add(w)
    return frozenset(spec)


def normalise(listing: RawListing, query: str = "") -> Optional[NormListing]:
    """Return None for unusable listings (no title, or a price of zero)."""
    title = clean_title(listing.title or "")
    if len(title) < 3:
        return None
    for price in (listing.selling_price, listing.offer_price, listing.listed_price):
        if price is not None and price.amount_minor == 0:
            return None
    brand = (listing.brand or "").strip() or None
    spec = _spec_from(listing, title)
    toks = set(tokenize(title))
    spec_words = {w for s in spec for w in re.findall(r"[a-z]+|\d+(?:\.\d+)?", s)}
    core = frozenset(w for w in toks
                     if w not in STOP and w not in COLORS and w not in SIZE_TOKENS and not w.isdigit()
                     and w not in spec_words and len(w) > 1)
    ids = {k.lower(): v for k, v in listing.identifiers.items()}
    gtin = next((re.sub(r"\D", "", ids[k]) for k in ("gtin", "ean", "upc", "isbn") if ids.get(k)), None)
    mpn = next((ids[k].lower() for k in ("mpn", "model") if ids.get(k)), None)
    return NormListing(raw=listing, title=title, brand=brand.lower() if brand else None, tokens=toks,
                       core_tokens=core, spec=spec, gtin=gtin or None, mpn=mpn, queries=[query] if query else [])
