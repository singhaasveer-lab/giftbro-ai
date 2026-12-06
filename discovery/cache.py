"""Provider result cache.

Keyed ONLY by (provider, search query, price bounds). It holds retailer data, never user messages,
requirements or identifiers, so one user's conversation can never leak to another.
Entries expire after the provider's cache_ttl_seconds (conservative; retailer terms on price retention
must be confirmed before raising it) and keep their original fetched_at so "last checked" stays accurate.
"""
from __future__ import annotations

import threading
import time
from typing import Optional

from .schemas import RawListing


class ProviderCache:
    def __init__(self, max_entries: int = 500):
        self._data: dict[tuple, tuple[float, list[RawListing]]] = {}
        self._lock = threading.Lock()
        self._max = max_entries

    @staticmethod
    def key(provider: str, query: str, min_price: Optional[int], max_price: Optional[int]) -> tuple:
        # bucket the bounds so tiny budget edits still reuse results; the price filter is re-applied after.
        def bucket(v):
            return None if v is None else int(round(v / 250.0) * 250)
        return (provider, " ".join(query.lower().split()), bucket(min_price), bucket(max_price))

    def get(self, key: tuple, ttl: int) -> Optional[list[RawListing]]:
        with self._lock:
            hit = self._data.get(key)
            if not hit:
                return None
            stored_at, listings = hit
            if time.time() - stored_at > ttl:
                del self._data[key]
                return None
            return [l.model_copy(deep=True) for l in listings]

    def put(self, key: tuple, listings: list[RawListing]) -> None:
        with self._lock:
            if len(self._data) >= self._max:
                oldest = min(self._data, key=lambda k: self._data[k][0])
                del self._data[oldest]
            self._data[key] = (time.time(), [l.model_copy(deep=True) for l in listings])

    def clear(self) -> None:
        with self._lock:
            self._data.clear()
