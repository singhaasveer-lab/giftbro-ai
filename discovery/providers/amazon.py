"""Amazon Creators API adapter (SearchItems), India marketplace.

Implemented from the official Creators API documentation (affiliate-program.amazon.com/creatorsapi/docs):
  OAuth 2.0 client credentials (Login with Amazon), scope "creatorsapi::default"
  token endpoint depends on the credential version (EU 3.2 -> api.amazon.co.uk/auth/o2/token, includes IN)
  POST https://creatorsapi.amazon/...   headers: Authorization: Bearer <token>, x-marketplace: www.amazon.in
  body: keywords, partnerTag, marketplace, itemCount (1-10), resources, minPrice/maxPrice (lowest currency unit)
  response: searchResult.items[] {asin, detailPageURL, images.primary.medium.url,
            itemInfo.title.displayValue, offersV2.listings[].{price.money, availability.type, merchantInfo.name}}

UNVERIFIED (no credentials, never run against the live service):
  * The SearchItems URL path is not stated in the documentation pages that were read. It defaults to
    /catalog/v1/searchItems by analogy with the documented GetItems path and is overridable with
    AMAZON_CREATORS_SEARCH_PATH.
  * Resource names other than itemInfo.title are best-effort.
  * Access requires an Amazon Associates account for the target marketplace with qualifying sales
    (documentation: at least 10 qualifying sales in the last 30 days). Caching/price-display terms for India
    were not read; the Associates Operating Agreement must be reviewed before showing prices publicly.
Disabled until AMAZON_CREATORS_CLIENT_ID, AMAZON_CREATORS_CLIENT_SECRET and AMAZON_PARTNER_TAG are set.
"""
from __future__ import annotations

import os
import time
from typing import Any, Optional

import httpx

from ..schemas import RawListing
from .base import ProviderError, ProviderNotConfigured, ProviderRateLimited, RetailerProvider, to_money

API_BASE = os.getenv("AMAZON_CREATORS_API_BASE", "https://creatorsapi.amazon")
TOKEN_URLS = {
    "3.1": "https://api.amazon.com/auth/o2/token",
    "3.2": "https://api.amazon.co.uk/auth/o2/token",
    "3.3": "https://api.amazon.co.jp/auth/o2/token",
}
MARKETPLACE = "www.amazon.in"
RESOURCES = [
    "images.primary.medium",
    "itemInfo.title",
    "itemInfo.byLineInfo",
    "offersV2.listings.price",
    "offersV2.listings.availability",
    "offersV2.listings.merchantInfo",
]


def _get(d: Any, *path: str):
    for p in path:
        if not isinstance(d, dict):
            return None
        d = d.get(p)
    return d


def parse_search_response(payload: dict) -> list[RawListing]:
    out: list[RawListing] = []
    items = _get(payload, "searchResult", "items")
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict):
            continue
        asin, title = it.get("asin"), _get(it, "itemInfo", "title", "displayValue")
        if not asin or not title:
            continue
        listings = _get(it, "offersV2", "listings") or []
        offer = next((l for l in listings if l.get("isBuyBoxWinner")), listings[0] if listings else {})
        money = _get(offer, "price", "money") or {}
        basis = _get(offer, "price", "savingBasis", "money") or {}
        avail = _get(offer, "availability", "type")
        out.append(RawListing(
            provider="amazon",
            retailer_name="Amazon India",
            provider_item_id=str(asin),
            title=str(title),
            url=it.get("detailPageURL") or None,
            image_url=_get(it, "images", "primary", "medium", "url"),
            brand=_get(it, "itemInfo", "byLineInfo", "brand", "displayValue"),
            identifiers={"asin": str(asin)},
            selling_price=to_money(money.get("amount"), money.get("currency") or "INR"),
            listed_price=to_money(basis.get("amount"), basis.get("currency") or "INR"),
            availability=("in_stock" if avail == "IN_STOCK" else "out_of_stock" if avail in ("OUT_OF_STOCK", "UNAVAILABLE")
                          else "unknown"),
            seller=_get(offer, "merchantInfo", "name"),
        ))
    return out


class AmazonProvider(RetailerProvider):
    name = "amazon"
    display_name = "Amazon India"
    verified_live = False
    integration_note = ("Implemented from the Amazon Creators API documentation; not tested against the live API. "
                        "The SearchItems path is inferred. Requires an Associates account with qualifying sales.")
    cache_ttl_seconds = 600

    def __init__(self, client: Optional[httpx.Client] = None):
        self._client = client
        self._token: Optional[str] = None
        self._token_expiry = 0.0

    def _cfg(self, key: str) -> str:
        return os.getenv(key, "")

    def is_configured(self) -> bool:
        return all(self._cfg(k) for k in ("AMAZON_CREATORS_CLIENT_ID", "AMAZON_CREATORS_CLIENT_SECRET", "AMAZON_PARTNER_TAG"))

    def _access_token(self, client: httpx.Client) -> str:
        if self._token and time.time() < self._token_expiry - 60:
            return self._token
        version = self._cfg("AMAZON_CREATORS_CREDENTIAL_VERSION") or "3.2"
        url = TOKEN_URLS.get(version, TOKEN_URLS["3.2"])
        try:
            r = client.post(url, json={
                "grant_type": "client_credentials",
                "client_id": self._cfg("AMAZON_CREATORS_CLIENT_ID"),
                "client_secret": self._cfg("AMAZON_CREATORS_CLIENT_SECRET"),
                "scope": "creatorsapi::default",
            }, headers={"Content-Type": "application/json"})
        except httpx.HTTPError as e:
            raise ProviderError("Amazon sign-in could not be reached.") from e
        if r.status_code >= 400:
            raise ProviderError("Amazon rejected the credentials.")
        try:
            data = r.json()
            self._token = data["access_token"]
            self._token_expiry = time.time() + int(data.get("expires_in", 3600))
        except (ValueError, KeyError) as e:
            raise ProviderError("Amazon returned an unreadable sign-in response.") from e
        return self._token

    def search(self, query, *, max_price=None, min_price=None, limit=10):
        if not self.is_configured():
            raise ProviderNotConfigured(self.unconfigured_message())
        client = self._client or httpx.Client(timeout=8.0)
        try:
            token = self._access_token(client)
            body: dict[str, Any] = {
                "keywords": query[:120],
                "partnerTag": self._cfg("AMAZON_PARTNER_TAG"),
                "marketplace": MARKETPLACE,
                "itemCount": max(1, min(10, limit)),
                "resources": RESOURCES,
                "availability": "Available",
            }
            if max_price is not None:
                body["maxPrice"] = int(max_price) * 100  # lowest currency unit
            if min_price:
                body["minPrice"] = int(min_price) * 100
            path = os.getenv("AMAZON_CREATORS_SEARCH_PATH", "/catalog/v1/searchItems")
            r = client.post(f"{API_BASE}{path}", json=body, headers={
                "Authorization": f"Bearer {token}", "Content-Type": "application/json",
                "x-marketplace": MARKETPLACE})
        except httpx.TimeoutException as e:
            raise ProviderError("Amazon did not respond in time.") from e
        except httpx.HTTPError as e:
            raise ProviderError("Amazon could not be reached.") from e
        finally:
            if self._client is None:
                client.close()
        if r.status_code == 429:
            raise ProviderRateLimited("Amazon rate limit reached.")
        if r.status_code in (401, 403):
            raise ProviderError("Amazon rejected the request (check credentials and Associates eligibility).")
        if r.status_code >= 400:
            raise ProviderError(f"Amazon returned an error ({r.status_code}).")
        try:
            return parse_search_response(r.json())
        except ValueError as e:
            raise ProviderError("Amazon returned an unreadable response.") from e
