"""DEVELOPMENT-ONLY mock retailers.

NOT real products, prices or retailers. Registered only when GIFTBRO_DEV_MOCK_PROVIDER=1 and
GIFTBRO_ENV is not "production". Every title starts with "[MOCK]", every listing has is_mock=True,
and URLs are None so the UI can never present a mock item as a purchasable product.
Exists so the conversation, comparison and card UI can be exercised without retailer credentials.
"""
from __future__ import annotations

import os
from typing import Optional

from ..schemas import Money, RawListing
from .base import RetailerProvider

# keyword -> (title, brand, gtin, base price in rupees, category)
_ITEMS = [
    ("watercolor", "Watercolour paint set 24 colours", "MockBrand Arts", "8900000000011", 1299, "Art supplies"),
    ("paint", "Acrylic paint starter kit with canvases", "MockBrand Arts", "8900000000028", 1799, "Art supplies"),
    ("sketch", "Sketchbook A4 hardbound 120 gsm", "Paperly", "8900000000035", 499, "Stationery"),
    ("travel", "Passport holder and travel organiser", "RoamCo", "8900000000042", 699, "Travel accessories"),
    ("scratch", "Scratch-off world map poster", "RoamCo", "8900000000059", 899, "Travel accessories"),
    ("book", "Illustrated hardcover journal", "Paperly", "8900000000066", 599, "Stationery"),
    ("journal", "Leatherette journal with pen loop", "Paperly", "8900000000073", 749, "Stationery"),
    ("candle", "Soy wax scented candle set", "Glowworks", "8900000000080", 899, "Home"),
    ("plant", "Self-watering indoor planter", "Greenly", "8900000000097", 649, "Home"),
    ("headphones", "Wireless on-ear headphones", "SoundMock", "8900000000103", 2499, "Electronics"),
    ("coffee", "Pour-over coffee dripper set", "BrewMock", "8900000000110", 1199, "Kitchen"),
    ("handmade", "Handmade macrame wall hanging", "Knotted", "8900000000127", 999, "Decor"),
    ("gift", "Personalised photo frame, wood", "FrameCo", "8900000000134", 799, "Decor"),
    ("jewellery", "Silver-tone pendant necklace", "Gleam", "8900000000141", 1499, "Jewellery"),
    ("perfume", "Eau de parfum 50 ml", "Essence", "8900000000158", 1999, "Beauty"),
]


class DevMockProvider(RetailerProvider):
    verified_live = False
    integration_note = "MOCK DATA for development only. Not real products, prices or retailers."
    cache_ttl_seconds = 60

    def __init__(self, name: str, display_name: str, price_factor: float, subset_mod: int = 1):
        self.name = name
        self.display_name = display_name
        self._factor = price_factor
        self._mod = subset_mod

    def is_configured(self) -> bool:
        return True

    def search(self, query, *, max_price=None, min_price=None, limit=10):
        words = [w for w in query.lower().replace("-", " ").split() if len(w) > 2]
        hits = []
        for idx, (kw, title, brand, gtin, price, cat) in enumerate(_ITEMS):
            if any(kw in w or w in kw for w in words):
                if idx % self._mod:
                    continue  # this mock retailer does not stock every item
                hits.append((title, brand, gtin, price, cat))
        out: list[RawListing] = []
        for title, brand, gtin, price, cat in hits[:limit]:
            p = int(round(price * self._factor))
            if max_price is not None and p > max_price:
                continue
            if min_price is not None and p < min_price:
                continue
            out.append(RawListing(
                provider=self.name, provider_item_id=f"{self.name}-{gtin}", title=f"[MOCK] {title}",
                url=None, image_url=None, brand=brand, category=cat,
                description=f"MOCK listing for development: {title}. Not a real product.",
                identifiers={"gtin": gtin},
                selling_price=Money(amount_minor=p * 100), listed_price=Money(amount_minor=int(p * 1.2) * 100),
                availability="in_stock", seller=f"{self.display_name} (mock)", retailer_name=self.display_name, is_mock=True))
        return out


def dev_mock_enabled() -> bool:
    return os.getenv("GIFTBRO_DEV_MOCK_PROVIDER", "") == "1" and os.getenv("GIFTBRO_ENV", "development") != "production"


def make_dev_mocks() -> list[RetailerProvider]:
    return [
        DevMockProvider("mock_a", "MockMart A", 1.00),
        DevMockProvider("mock_b", "MockMart B", 0.92, subset_mod=1),
        DevMockProvider("mock_c", "MockMart C", 1.08, subset_mod=2),
    ]
