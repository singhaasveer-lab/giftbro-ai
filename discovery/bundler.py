"""Gift Bundler: assemble a few complementary gift IDEAS for one budget. Deterministic; no model, no network, no retailer data.

What a bundle line carries is an idea, why it fits, and a SUGGESTED ALLOCATION: a share of the budget to set aside for it. An allocation is
an estimate GiftBro made by dividing the budget, never a price, and the allocations never add up to more than the budget. Real money enters
only when the person types a price or confirms what they paid (kept as separate fields; see accounts.gifting.bundle_totals).
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Optional

from . import history as history_mod
from .filters import term_excluded
from .ideas import _nice, idea_id, suggest_grouped
from .schemas import Requirement

MAX_SIZE = 6
MIN_BUDGET = 50  # whole rupees, for the whole bundle
MIN_PER_GIFT = 50
LEAD_WEIGHT = 1.5  # the first (main) gift gets a larger share of the budget
NOTE = "Amounts are suggested shares of your budget, not prices. Check real prices wherever you shop; you can enter what you actually pay."


@dataclass
class Spec:
    budget: int  # whole rupees for the whole bundle
    size: int = 3
    occasion: Optional[str] = None
    relationship: Optional[str] = None
    label: Optional[str] = None  # the recipient's name, when one was chosen
    interests: list[str] = field(default_factory=list)
    styles: list[str] = field(default_factory=list)
    excluded: list[str] = field(default_factory=list)  # saved + current exclusions (words)
    excluded_titles: list[str] = field(default_factory=list)
    owned: list[str] = field(default_factory=list)
    history: list[dict] = field(default_factory=list)
    wishlist: list[dict] = field(default_factory=list)  # the person's own saved items for this recipient (status "saved" only)
    variant: int = 0
    recipient_id: Optional[str] = None  # one of the signed-in account's own recipients (verified by the caller)


def _category(group: str) -> str:
    kind, _, name = group.partition(":")
    return _nice(name or kind or "General")


def _requirement(s: Spec) -> Requirement:
    per_gift = max(s.budget // max(s.size, 1), 1)
    return Requirement(relationship=s.relationship, occasion=s.occasion, interests=s.interests[:12], gift_style=s.styles[:8],
                       excluded_categories=s.excluded[:15], excluded_products=s.excluded_titles[:30], budget_max=per_gift)


def _blocked(title: str, s: Spec) -> bool:
    low = title.lower()
    return (term_excluded(title, s.excluded) or any(t.lower() in low or low in t.lower() for t in s.excluded_titles if t)
            or any(o.lower() in low for o in s.owned if o))


def allocate(budget: int, n: int) -> list[int]:
    """Whole-rupee shares, the first one larger, summing to EXACTLY the budget (never more). Rounded to tens of rupees where the budget allows."""
    weights = [LEAD_WEIGHT] + [1.0] * (n - 1)
    total = sum(weights)
    step = 10 if budget >= n * 100 else 1
    shares = [int(budget * w / total) // step * step for w in weights]
    shares[0] += budget - sum(shares)  # whatever rounding left over goes to the main gift
    return shares


def _candidates(s: Spec) -> list[dict]:
    seen: set[str] = set()
    out: list[dict] = []
    for w in s.wishlist:
        if w.get("status", "saved") != "saved" or w.get("item_type") == "bundle" or _blocked(w["title"], s):
            continue
        key = idea_id(w["title"])
        if key in seen:
            continue
        seen.add(key)
        why = ["It is already on your wishlist" + (f" ({w['source_label']})" if w.get("source_label") else "")]
        out.append({"kind": "wishlist", "title": w["title"], "category": w.get("category") or "Your wishlist", "group": f"wish:{key}", "why": why,
                    "wishlist_item_id": w["id"], "priority": w.get("priority", "medium")})
    req = _requirement(s)
    for idea, group in suggest_grouped(req, limit=30):
        key = idea.id
        if key in seen or _blocked(idea.title, s):
            continue
        seen.add(key)
        out.append({"kind": "idea", "title": idea.title, "category": _category(group), "group": group, "why": idea.reasons[:3], "wishlist_item_id": None, "priority": "medium"})
    for c in out:
        note = history_mod.note_for(c["title"], s.history, s.label or "")
        c["repeat_note"] = note.message if note else None
    return out


def _order(cands: list[dict], variant: int) -> list[dict]:
    """Wishlist items the person marked high priority first, then other wishlist items, then generated ideas; items that resemble a recorded gift
    go last (they stay available). `variant` rotates the choice so "try another" gives a different bundle."""
    tier = lambda c: (c["repeat_note"] is not None, 0 if c["kind"] == "wishlist" and c["priority"] == "high" else 1 if c["kind"] == "wishlist" else 2)  # noqa: E731
    cands = sorted(cands, key=tier)  # stable: keeps the generated ranking inside a tier
    if variant and len(cands) > 1:
        head = [c for c in cands if tier(c)[0] is False]
        tail = [c for c in cands if tier(c)[0] is True]
        k = variant % max(len(head), 1)
        cands = head[k:] + head[:k] + tail
    return cands


def _pick(cands: list[dict], n: int) -> list[dict]:
    """Complementary gifts: one per category first (so never three of a kind), and only then fill any remaining places."""
    chosen: list[dict] = []
    groups: set[str] = set()
    cats: set[str] = set()
    for c in cands:
        if len(chosen) >= n:
            break
        if c["group"] in groups or c["category"].lower() in cats:
            continue
        chosen.append(c)
        groups.add(c["group"])
        cats.add(c["category"].lower())
    if len(chosen) < n:
        for c in cands:
            if len(chosen) >= n:
                break
            if c not in chosen:
                chosen.append(c)
    return chosen


def _item(c: dict, alloc: int) -> dict:
    return {"kind": c["kind"], "title": c["title"], "category": c["category"], "why": c["why"], "allocation_minor": alloc * 100,
            "own_price_minor": None, "confirmed_minor": None, "wishlist_item_id": c["wishlist_item_id"], "repeat_note": c["repeat_note"]}


def build(s: Spec) -> dict:
    if s.budget < MIN_BUDGET:
        raise ValueError("budget_too_small")
    warnings: list[str] = []
    size = max(1, min(s.size, MAX_SIZE))
    fit = max(1, s.budget // MIN_PER_GIFT)
    if size > fit:
        warnings.append(f"A budget of ₹{s.budget:,} only stretches to {fit} gift{'s' if fit != 1 else ''}, so the bundle has {fit}.")
        size = fit
    s.size = size
    picked = _pick(_order(_candidates(s), s.variant), size)
    if len(picked) < size:
        warnings.append(f"Only {len(picked)} suitable idea{'s' if len(picked) != 1 else ''} could be found with these preferences and exclusions.")
    if not picked:
        return {"name": "", "occasion": s.occasion, "budget_minor": s.budget * 100, "size": 0, "items": [], "warnings": warnings, "note": NOTE}
    shares = allocate(s.budget, len(picked))
    who = s.label or (f"your {s.relationship}" if s.relationship else None)
    name = " ".join(x for x in (_nice(s.occasion) if s.occasion else "Gift", "bundle", f"for {who}" if who else "") if x)
    items = [_item(c, a) for c, a in zip(picked, shares)]
    if any(i["repeat_note"] for i in items):
        warnings.append("Some gifts look similar to ones you recorded before. They are marked, and you can swap or keep them.")
    return {"name": name[:80], "occasion": s.occasion, "budget_minor": s.budget * 100, "size": len(items), "items": items, "warnings": warnings, "note": NOTE}


def replace(s: Spec, current: list[dict], index: int, step: int = 1) -> dict:
    """A different gift for ONE place in the bundle. It keeps that place's suggested amount, avoids anything already in the bundle, and prefers a
    category the bundle does not have yet."""
    if not 0 <= index < len(current):
        raise ValueError("bad_index")
    have = {c["title"].lower() for c in current}
    cats = {(c.get("category") or "").lower() for i, c in enumerate(current) if i != index}
    s.size = len(current)
    pool = [c for c in _order(_candidates(s), 0) if c["title"].lower() not in have]
    if not pool:
        raise ValueError("no_alternative")
    fresh = [c for c in pool if c["category"].lower() not in cats] or pool
    # a different alternative each time the person asks, deterministically
    seed = int(hashlib.sha256((current[index]["title"] + str(step)).encode()).hexdigest()[:6], 16)
    pick = fresh[(seed + step) % min(len(fresh), 6)]
    out = _item(pick, 0)
    out["allocation_minor"] = int(current[index].get("allocation_minor") or 0)
    return out
