"""Offer construction and honest price comparison.

A price claim is made only between EXACT matches that carry a listed selling price, are not out of stock
and are fresh. Offer-dependent prices (coupons/extra offers) and shipping are shown separately and
never silently folded into the comparison. Missing data stays missing.
"""
from __future__ import annotations

import os
from datetime import datetime
from typing import Optional

from .matcher import Group
from .normalizer import NormListing
from .schemas import Money, Offer, PriceComparison, utcnow

RETAILER_NAMES = {"amazon": "Amazon India", "flipkart": "Flipkart"}

# Provider-supplied links are shown only when HTTPS and on the retailer's own domains (or its short-link domains).
ALLOWED_LINK_DOMAINS = {
    "amazon": ("amazon.in", "amzn.in", "amzn.to", "a.co"),
    "flipkart": ("flipkart.com", "fkrt.it", "fkrt.cc"),
}


def safe_url(provider: str, url: Optional[str]) -> Optional[str]:
    """Return the URL only if it is https and on an allow-listed domain for that provider; else None."""
    if not url:
        return None
    from urllib.parse import urlparse
    try:
        u = urlparse(url.strip())
    except ValueError:
        return None
    host = (u.hostname or "").lower()
    domains = ALLOWED_LINK_DOMAINS.get(provider, ())
    if u.scheme != "https" or not host or not any(host == d or host.endswith("." + d) for d in domains):
        return None
    return url.strip()


def safe_image(url: Optional[str]) -> Optional[str]:
    return url.strip() if url and url.strip().lower().startswith("https://") and len(url) < 600 else None


def fresh_seconds() -> int:
    return int(os.getenv("GIFTBRO_PRICE_FRESH_SECONDS", "900"))


def retailer_name(provider: str) -> str:
    return RETAILER_NAMES.get(provider, provider.replace("_", " ").title())


def to_offer(l: NormListing, match: str = "exact", now: Optional[datetime] = None) -> Offer:
    now = now or utcnow()
    r = l.raw
    total = None
    if r.selling_price is not None and r.shipping is not None:
        total = Money(amount_minor=r.selling_price.amount_minor + r.shipping.amount_minor)
    age = (now - r.fetched_at).total_seconds()
    return Offer(
        provider=r.provider, retailer=r.retailer_name or retailer_name(r.provider), provider_item_id=r.provider_item_id,
        url=safe_url(r.provider, r.url), title=l.title, variant=r.variant, listed_price=r.listed_price, selling_price=r.selling_price,
        offer_price=r.offer_price, shipping=r.shipping, estimated_total=total, availability=r.availability,
        seller=r.seller, last_checked=r.fetched_at, stale=age > fresh_seconds(), match=match, is_mock=r.is_mock)


def comparable(o: Offer) -> bool:
    return (o.match == "exact" and o.selling_price is not None and o.availability != "out_of_stock"
            and not o.stale)


def compare(offers: list[Offer]) -> PriceComparison:
    priced = [o for o in offers if comparable(o)]
    if not priced:
        return PriceComparison(comparable_offers=0, note="No fresh, in-stock, priced offers to compare.")
    lowest = min(priced, key=lambda o: o.selling_price.amount_minor)
    highest = max(priced, key=lambda o: o.selling_price.amount_minor)
    if len(priced) < 2:
        return PriceComparison(comparable_offers=1, lowest=lowest, highest=lowest, best_value=lowest,
                               note="Only one retailer was found for this exact product; no comparison possible.")
    spread = Money(amount_minor=highest.selling_price.amount_minor - lowest.selling_price.amount_minor)
    # best value: use estimated totals only when every comparable offer has known shipping
    if all(o.estimated_total is not None for o in priced):
        best = min(priced, key=lambda o: o.estimated_total.amount_minor)
        note = "Best value compares price plus shipping."
    else:
        best = lowest
        note = "Shipping cost was not provided by every retailer, so the comparison uses listed prices only."
    return PriceComparison(
        comparable_offers=len(priced), lowest=lowest, highest=highest, spread=spread,
        potential_savings=spread if spread.amount_minor > 0 else None, best_value=best, note=note)


def build_offers(group: Group, now: Optional[datetime] = None) -> tuple[list[Offer], list[Offer]]:
    exact = [to_offer(m, "exact", now) for m in group.members]
    similar = [to_offer(m, "similar", now) for m in group.similar]
    exact.sort(key=lambda o: (o.selling_price.amount_minor if o.selling_price else 10**12))
    return exact, similar
