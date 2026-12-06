"""Exact-product matching and duplicate detection.

Rules (conservative on purpose: a wrong merge produces a false price comparison):
  EXACT   same GTIN/EAN/UPC/ISBN, OR same brand + same model number + same variant spec,
          OR same brand + identical model-defining title tokens (>= 3) + identical variant spec.
  SIMILAR token overlap >= 0.55 but not exact (different variant, missing brand/identifiers, ...).
          Similar items are never merged into a comparison and are always labelled "similar".
Different variant specs (colour, storage, size, pack count) are never exact matches.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .normalizer import NormListing

SIMILAR_THRESHOLD = 0.55


def jaccard(a, b) -> float:
    a, b = set(a), set(b)
    return len(a & b) / len(a | b) if a and b else 0.0


def is_exact(a: NormListing, b: NormListing) -> bool:
    if a.spec != b.spec:
        return False
    if a.gtin and b.gtin:
        return a.gtin == b.gtin
    if not (a.brand and b.brand and a.brand == b.brand):
        return False
    if a.mpn and b.mpn:
        return a.mpn == b.mpn
    return len(a.core_tokens) >= 3 and a.core_tokens == b.core_tokens


def is_similar(a: NormListing, b: NormListing) -> bool:
    if a.brand and b.brand and a.brand != b.brand:
        return False
    return jaccard(a.core_tokens, b.core_tokens) >= SIMILAR_THRESHOLD


def dedupe(listings: list[NormListing]) -> list[NormListing]:
    """Drop repeats: same provider + item id, or same provider + title + spec + seller."""
    seen: dict[tuple, NormListing] = {}
    for l in listings:
        key = (l.raw.provider, l.raw.provider_item_id)
        alt = (l.raw.provider, l.title.lower(), l.spec, (l.raw.seller or "").lower())
        k = key if key in seen else alt if alt in seen else None
        if k is None:
            seen[key] = l
            seen[alt] = l
            continue
        keep = seen[k]
        for q in l.queries:  # remember every query that surfaced the item
            if q not in keep.queries:
                keep.queries.append(q)
        if l.raw.fetched_at > keep.raw.fetched_at:
            keep.raw = l.raw
    uniq, ids = [], set()
    for l in seen.values():
        if id(l) not in ids:
            ids.add(id(l))
            uniq.append(l)
    return uniq


@dataclass
class Group:
    members: list[NormListing] = field(default_factory=list)  # exact matches (one per provider offer)
    similar: list[NormListing] = field(default_factory=list)

    @property
    def lead(self) -> NormListing:
        # prefer a member with identifiers, an image and a description
        return max(self.members, key=lambda m: (bool(m.gtin), bool(m.raw.image_url), bool(m.raw.description),
                                                len(m.raw.title)))


def group_exact(listings: list[NormListing]) -> list[Group]:
    groups: list[Group] = []
    for l in listings:
        for g in groups:
            if is_exact(g.members[0], l) and all(is_exact(m, l) or m.raw.provider == l.raw.provider
                                                 for m in g.members):
                g.members.append(l)
                break
        else:
            groups.append(Group(members=[l]))
    return groups


def attach_similar(groups: list[Group]) -> None:
    """Attach other groups' leads as labelled similar alternatives; never merges them."""
    for g in groups:
        for other in groups:
            if other is g:
                continue
            if is_similar(g.lead, other.lead) and not is_exact(g.lead, other.lead):
                g.similar.extend(other.members)
