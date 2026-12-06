"""Provider registry and fallback search links."""
from __future__ import annotations

from urllib.parse import quote_plus

from ..schemas import ProviderStatus, SearchLink
from .amazon import AmazonProvider
from .base import ProviderError, ProviderNotConfigured, ProviderRateLimited, RetailerProvider, to_money  # noqa: F401
from .dev_mock import dev_mock_enabled, make_dev_mocks
from .flipkart import FlipkartProvider

_REAL: list[RetailerProvider] | None = None


def _real_providers() -> list[RetailerProvider]:
    global _REAL
    if _REAL is None:
        _REAL = [AmazonProvider(), FlipkartProvider()]
    return _REAL


def get_providers() -> list[RetailerProvider]:
    """All registered providers (configured or not). Dev mocks only outside production and only when enabled."""
    providers = list(_real_providers())
    if dev_mock_enabled():
        providers += make_dev_mocks()
    return providers


def provider_statuses() -> list[ProviderStatus]:
    out = []
    for p in get_providers():
        out.append(ProviderStatus(
            provider=p.name, display_name=p.display_name,
            state="ok" if p.is_configured() else "not_configured",
            message=p.integration_note if p.is_configured() else p.unconfigured_message(),
            verified_live=p.verified_live))
    return out


def integration_available() -> bool:
    return any(p.is_configured() for p in get_providers())


def search_links(query: str) -> list[SearchLink]:
    """General search pages. These are SEARCH links, never verified product listings."""
    q = quote_plus(query[:120])
    return [
        SearchLink(retailer="Amazon India", label="Search on Amazon India", url=f"https://www.amazon.in/s?k={q}"),
        SearchLink(retailer="Flipkart", label="Search on Flipkart", url=f"https://www.flipkart.com/search?q={q}"),
        SearchLink(retailer="Google Shopping", label="Search on Google Shopping",
                   url=f"https://www.google.com/search?tbm=shop&q={q}"),
    ]
