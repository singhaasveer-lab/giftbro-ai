"""Retailer provider interface. Each integration is independent and knows nothing about Gemini."""
from __future__ import annotations

from abc import ABC, abstractmethod
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Optional

from ..schemas import Money, RawListing


class ProviderError(Exception):
    """A provider call failed. The message must be safe to show to users (no secrets, no URLs with tokens)."""


class ProviderNotConfigured(ProviderError):
    pass


class ProviderRateLimited(ProviderError):
    pass


def to_money(value: Any, currency: str = "INR") -> Optional[Money]:
    """Convert a provider amount in MAJOR units (rupees) to exact paise. None when absent or invalid."""
    if value is None or isinstance(value, bool):
        return None
    try:
        d = Decimal(str(value).replace(",", "").strip())
    except (InvalidOperation, ValueError):
        return None
    if d < 0:
        return None
    return Money(amount_minor=int((d * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)), currency=currency or "INR")


class RetailerProvider(ABC):
    name: str = "base"
    display_name: str = "Base"
    # True only after the adapter has been exercised against the real service with real credentials.
    verified_live: bool = False
    # Honest note about what has and has not been checked.
    integration_note: str = ""
    # Default cache lifetime for results from this provider (seconds). Conservative; see provider terms.
    cache_ttl_seconds: int = 600

    @abstractmethod
    def is_configured(self) -> bool: ...

    def unconfigured_message(self) -> str:
        return f"{self.display_name} is not configured (credentials missing)."

    @abstractmethod
    def search(self, query: str, *, max_price: Optional[int] = None, min_price: Optional[int] = None,
               limit: int = 10) -> list[RawListing]:
        """Search products. Prices are whole rupees. Must raise ProviderError on failure, never return invented data."""

    def get_product(self, item_id: str) -> Optional[RawListing]:  # pragma: no cover - optional
        raise NotImplementedError(f"{self.name} does not implement product detail lookup yet")
