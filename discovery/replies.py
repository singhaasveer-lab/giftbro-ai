"""Specific, non-repetitive replies built from what actually changed in the requirement.

Deterministic: the acknowledgement is derived from a before/after diff of the backend requirement,
so the text can never claim a change that did not happen.
"""
from __future__ import annotations

from typing import Optional

from .requirements import budget_text
from .schemas import Requirement

_HER = {"girlfriend", "wife", "mother", "sister", "daughter", "grandmother", "aunt"}
_HIS = {"boyfriend", "husband", "father", "brother", "son", "grandfather", "uncle"}


def possessive(req: Requirement) -> str:
    rel = (req.relationship or "").lower()
    return "her" if rel in _HER else "his" if rel in _HIS else "their"


def join(items: list[str]) -> str:
    items = [i for i in items if i]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def _added(before: list[str], after: list[str]) -> list[str]:
    low = [b.lower() for b in before]
    return [a for a in after if a.lower() not in low]


def acknowledge(before: Requirement, after: Requirement) -> str:
    """One or two sentences naming exactly what changed. Empty string when nothing changed."""
    parts: list[str] = []
    excl_new = _added(before.excluded_categories, after.excluded_categories) + \
        [f"the brand {b}" for b in _added(before.excluded_brands, after.excluded_brands)]
    excl_gone = _added(after.excluded_categories, before.excluded_categories) + \
        _added(after.excluded_brands, before.excluded_brands)
    if excl_new:
        parts.append(f"excluded {join(excl_new)}")
    if excl_gone:
        parts.append(f"allowed {join(excl_gone)} again")
    if (before.budget_min, before.budget_max) != (after.budget_min, after.budget_max):
        verb = "adjusted your budget to" if (before.budget_min or before.budget_max) else "set your budget to"
        parts.append(f"{verb} {budget_text(after.budget_min, after.budget_max)}")
    if after.relationship and after.relationship != before.relationship:
        parts.append(f"noted this is for your {after.relationship}")
    if after.occasion and after.occasion != before.occasion:
        parts.append(("changed the occasion to " if before.occasion else "noted the occasion is ") + after.occasion)
    if after.age_min is not None and after.age_min != before.age_min:
        parts.append(f"noted the age ({after.age_min})")
    ints_new = _added(before.interests, after.interests)
    if ints_new:
        parts.append(f"added {join(ints_new)} to {possessive(after)} interests")
    ints_gone = _added(after.interests, before.interests)
    if ints_gone:
        parts.append(f"removed {join(ints_gone)} from {possessive(after)} interests")
    if _added(before.only_retailers, after.only_retailers):
        parts.append(f"limited the search to {join([r.title() for r in after.only_retailers])}")
    if after.delivery_location and after.delivery_location != before.delivery_location:
        parts.append(f"noted delivery to {after.delivery_location}")

    out = ""
    if parts:
        out = "Got it! I've " + join(parts) + "."

    # style / direction sentence
    style_new = _added(before.gift_style, after.gift_style)
    if after.novelty == "unusual" and before.novelty != "unusual" and "unusual" not in style_new:
        style_new.append("unusual")
    if after.price_preference != before.price_preference and after.price_preference != "any":
        style_new.append("more affordable" if after.price_preference == "affordable" else "premium")
    if after.personalization and not before.personalization:
        style_new.append("personalised")
    if style_new:
        s = f"I'll prioritise {join(style_new)} gifts"
        active = after.active_interests
        if active:
            s += f" that match {possessive(after)} interest in {join(active)}"
        out = (out + " " if out else "Got it! ") + s + "."
    # tell the user when an exclusion is now overriding something they said earlier
    suppressed = [i for i in after.interests if i not in after.active_interests]
    newly = [i for i in suppressed if i in before.active_interests]
    if newly:
        out += f" I'll leave {join(newly)} out of the search even though it was listed as an interest."
    return out.strip()


def status_no_integration(ideas: int, first_time: bool) -> str:
    """Said when there are no product listings to show: what the person has (ideas, and links to the stores' own search pages)."""
    if not ideas:
        return "You can explore the stores using the search links."
    what = f"{ideas} personalised gift idea{'' if ideas == 1 else 's'}"
    lead = f"I've put together {what} for you." if first_time else f"I've updated your gift ideas: you now have {what}."
    return f"{lead} Explore {'it' if ideas == 1 else 'them'} using the store search links."


def status_ideas(n: int, after_nothing: bool) -> str:
    """Said when there are ideas but no real products. Always says they are ideas, never products."""
    s = "" if n == 1 else "s"
    lead = "Meanwhile, here" if after_nothing else "Here"
    return (f"{lead} {'is' if n == 1 else 'are'} {n} gift idea{s} drawn from your brief. "
            f"{'It is an idea' if n == 1 else 'They are ideas'} to explore, not {'a product' if n == 1 else 'products'}, "
            "so no price or stock is attached.")


def status_results(n: int, retailers_ok: int, alternatives: bool) -> str:
    what = "different option" if alternatives else "option"
    return f"I found {n} {what}{'s' if n != 1 else ''} from {retailers_ok} retailer{'s' if retailers_ok != 1 else ''}."


def status_nothing(req: Requirement) -> str:
    tips = []
    if req.budget_min:
        tips.append("lowering the minimum budget")
    if req.budget_max:
        tips.append("raising the maximum budget")
    if req.excluded_categories:
        tips.append("loosening an exclusion")
    tip = f" You could try {join(tips)}." if tips else ""
    return "I searched the connected retailers but found nothing that fits your current brief." + tip


def not_understood(req: Requirement) -> str:
    return ("I didn't catch a change to your brief there, so nothing was updated. You can tell me a budget "
            "(\"under ₹2,000\"), something to avoid (\"no perfume\"), an interest, a different occasion, or a style "
            "(\"more unusual\").")
