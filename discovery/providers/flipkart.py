"""Flipkart Affiliate API adapter (keyword search).

Implemented from the official documentation (affiliate.flipkart.com/api-docs):
  GET https://affiliate-api.flipkart.net/affiliate/1.0/search.json?query=...&resultCount=N   (N <= 10)
  headers  Fk-Affiliate-Id: <tracking id>   Fk-Affiliate-Token: <API token>
  response productInfoList[].productBaseInfoV1 / productShippingInfoV1
  rate limit: 20 calls/second per affiliate

NOT verified against the live service (no credentials were available). Disabled until
FLIPKART_AFFILIATE_ID and FLIPKART_AFFILIATE_TOKEN are set.

Terms note (from the API Terms of Use, to be reviewed by the owner before launch): use is limited to
"solely in conjunction with Flipkart's platform", and the terms prohibit sub-licensing/distributing
access and use "in a similar or competitive platform". A multi-retailer price-comparison product may
conflict with these terms. Confirm with Flipkart before enabling in production.
"""
from __future__ import annotations

import os
from typing import Any, Optional

import httpx

from ..schemas import RawListing
from .base import ProviderError, ProviderNotConfigured, ProviderRateLimited, RetailerProvider, to_money

BASE = os.getenv("FLIPKART_API_BASE", "https://affiliate-api.flipkart.net/affiliate")


def _first_image(urls: Any) -> Optional[str]:
    if not isinstance(urls, dict):
        return None
    for key in ("400x400", "800x800", "200x200", "unknown"):
        if urls.get(key):
            return str(urls[key])
    for v in urls.values():
        if v:
            return str(v)
    return None


def _amount(obj: Any):
    return to_money(obj.get("amount"), obj.get("currency") or "INR") if isinstance(obj, dict) else None


def parse_search_response(payload: dict) -> list[RawListing]:
    """Parse a Flipkart search/feed JSON payload. Tolerant: skips malformed items rather than guessing."""
    out: list[RawListing] = []
    items = (payload or {}).get("productInfoList") if isinstance(payload, dict) else None
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        legacy = item.get("productBaseInfo")
        base = item.get("productBaseInfoV1") or (legacy.get("productAttributes") if isinstance(legacy, dict) else None)
        ship = item.get("productShippingInfoV1")
        ship = ship if isinstance(ship, dict) else {}
        if not isinstance(base, dict):
            continue
        pid, title = base.get("productId"), base.get("title")
        if not pid or not title:
            continue
        attrs = base.get("attributes") or {}
        variant = {k: str(v) for k, v in attrs.items()
                   if k in ("color", "size", "storage", "displaySize") and v}
        in_stock = base.get("inStock")
        selling = _amount(base.get("flipkartSellingPrice"))
        special = _amount(base.get("flipkartSpecialPrice"))
        out.append(RawListing(
            provider="flipkart",
            retailer_name="Flipkart",
            provider_item_id=str(pid),
            title=str(title),
            url=base.get("productUrl") or None,
            image_url=_first_image(base.get("imageUrls")),
            brand=base.get("productBrand") or None,
            description=base.get("productDescription") or None,
            category=base.get("categoryPath") if isinstance(base.get("categoryPath"), str) else None,
            identifiers={k: str(base[k]) for k in ("styleCode",) if base.get(k)},
            variant=variant,
            listed_price=_amount(base.get("maximumRetailPrice")),
            selling_price=selling,
            # special price is offer-dependent; keep it separate and only if it differs
            offer_price=special if special and selling and special.amount_minor != selling.amount_minor else None,
            shipping=_amount(ship.get("shippingCharges")),
            availability=("in_stock" if in_stock is True else "out_of_stock" if in_stock is False else "unknown"),
            seller=ship.get("sellerName") or None,
        ))
    return out


class FlipkartProvider(RetailerProvider):
    name = "flipkart"
    display_name = "Flipkart"
    verified_live = False
    integration_note = ("Implemented from the Flipkart Affiliate API documentation; not tested against the live API. "
                        "Terms of use need review for a multi-retailer comparison product.")
    cache_ttl_seconds = 600

    def __init__(self, client: Optional[httpx.Client] = None):
        self._client = client

    @property
    def _id(self) -> str:
        return os.getenv("FLIPKART_AFFILIATE_ID", "")

    @property
    def _token(self) -> str:
        return os.getenv("FLIPKART_AFFILIATE_TOKEN", "")

    def is_configured(self) -> bool:
        return bool(self._id and self._token)

    def search(self, query, *, max_price=None, min_price=None, limit=10):
        if not self.is_configured():
            raise ProviderNotConfigured(self.unconfigured_message())
        params = {"query": query[:120], "resultCount": max(1, min(10, limit))}  # documented maximum is 10
        client = self._client or httpx.Client(timeout=8.0)
        try:
            r = client.get(f"{BASE}/1.0/search.json", params=params,
                           headers={"Fk-Affiliate-Id": self._id, "Fk-Affiliate-Token": self._token})
        except httpx.TimeoutException as e:
            raise ProviderError("Flipkart did not respond in time.") from e
        except httpx.HTTPError as e:
            raise ProviderError("Flipkart could not be reached.") from e
        finally:
            if self._client is None:
                client.close()
        if r.status_code == 429:
            raise ProviderRateLimited("Flipkart rate limit reached.")
        if r.status_code in (401, 403):
            raise ProviderError("Flipkart rejected the credentials.")
        if r.status_code >= 400:
            raise ProviderError(f"Flipkart returned an error ({r.status_code}).")
        try:
            listings = parse_search_response(r.json())
        except ValueError as e:
            raise ProviderError("Flipkart returned an unreadable response.") from e
        # The search endpoint has no price filter; apply it here on listed selling price only.
        def ok(l: RawListing) -> bool:
            if not l.selling_price:
                return True
            rupees = l.selling_price.amount_minor / 100
            return (max_price is None or rupees <= max_price) and (min_price is None or rupees >= min_price)
        return [l for l in listings if ok(l)]
