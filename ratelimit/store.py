"""Rate-limit storage abstraction and the in-memory implementation.

IMPORTANT LIMITATIONS OF `MemoryStore` (also in docs/RATE_LIMITING.md):
  * counters live in this process only: several instances or workers each have their own counters, so every limit is
    multiplied by the number of instances. It is NOT safe for multi-instance production;
  * everything resets when the process restarts, including the daily AI budget, so it is NOT a durable spending safeguard;
  * other processes (for example the Streamlit app) have separate counters.

A shared store (for example Redis) must implement `RateLimitStore` and pass the `StoreContract` tests in
tests/test_ratelimit.py. The contract that matters for a shared store: `try_consume` must be atomic across ALL listed
quotas (all-or-nothing), including under concurrent writers, and counters must expire on their own.
"""
from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable, Optional, Protocol, Sequence


@dataclass(frozen=True)
class Quota:
    """One counter. `fixed=False`: a sliding window of `window_s` seconds. `fixed=True`: a counter that expires `window_s`
    seconds after its first use (used for calendar-day budgets, where the key already contains the date)."""

    key: str
    limit: int
    window_s: int
    fixed: bool = False


@dataclass(frozen=True)
class Outcome:
    allowed: bool
    failed_index: Optional[int] = None  # index into the quotas passed in, when denied
    retry_after: int = 0  # whole seconds, at least 1 when denied


class RateLimitStore(Protocol):
    def try_consume(self, quotas: Sequence[Quota]) -> Outcome:
        """Atomically: if EVERY quota has room, count one use against each and allow; otherwise count nothing and deny,
        reporting the first quota that is full and when it frees up."""

    def peek(self, quotas: Sequence[Quota]) -> Outcome:
        """Like try_consume but never counts anything."""

    def reset(self) -> None:
        """Forget every counter (tests and operator reset)."""


class MemoryStore:
    def __init__(self, clock: Callable[[], float] = time.monotonic, max_keys: int = 200_000, sweep_every: int = 500):
        self._clock = clock
        self._lock = threading.Lock()
        self._logs: dict[str, deque] = {}  # sliding windows: timestamps
        self._counts: dict[str, list] = {}  # fixed windows: [count, expires_at]
        self._max_keys = max_keys
        self._sweep_every = sweep_every
        self._ops = 0

    # -- internals (lock held) --
    def _room(self, q: Quota, now: float) -> tuple[bool, int]:
        if q.fixed:
            slot = self._counts.get(q.key)
            if slot is None or slot[1] <= now or slot[0] < q.limit:
                return True, 0
            return False, max(1, int(slot[1] - now) + 1)
        log = self._logs.get(q.key)
        if log is None:
            return True, 0
        while log and now - log[0] >= q.window_s:
            log.popleft()
        if len(log) < q.limit:
            return True, 0
        return False, max(1, int(q.window_s - (now - log[0])) + 1)

    def _count(self, q: Quota, now: float) -> None:
        if q.fixed:
            slot = self._counts.get(q.key)
            if slot is None or slot[1] <= now:
                self._counts[q.key] = [1, now + q.window_s]
            else:
                slot[0] += 1
        else:
            self._logs.setdefault(q.key, deque()).append(now)

    def _sweep(self, now: float) -> None:
        for k in [k for k, v in self._counts.items() if v[1] <= now]:
            del self._counts[k]
        for k in [k for k, v in self._logs.items() if not v or now - v[-1] >= 86_400]:
            del self._logs[k]
        # Hard bound on memory. If a flood of unique keys still exceeds it, the oldest keys are dropped (their counters
        # reset): the lesser evil compared with unbounded growth. Another reason this store is for development only.
        extra = len(self._logs) + len(self._counts) - self._max_keys
        if extra > 0:
            for k in list(self._logs)[:extra]:
                del self._logs[k]

    def _decide(self, quotas: Sequence[Quota], now: float) -> Outcome:
        for i, q in enumerate(quotas):
            ok, retry = self._room(q, now)
            if not ok:
                return Outcome(False, i, retry)
        return Outcome(True)

    # -- public --
    def try_consume(self, quotas: Sequence[Quota]) -> Outcome:
        with self._lock:
            now = self._clock()
            self._ops += 1
            if self._ops % self._sweep_every == 0:
                self._sweep(now)
            out = self._decide(quotas, now)
            if out.allowed:
                for q in quotas:
                    self._count(q, now)
            return out

    def peek(self, quotas: Sequence[Quota]) -> Outcome:
        with self._lock:
            return self._decide(quotas, self._clock())

    def reset(self) -> None:
        with self._lock:
            self._logs.clear()
            self._counts.clear()

    def size(self) -> int:
        with self._lock:
            return len(self._logs) + len(self._counts)
