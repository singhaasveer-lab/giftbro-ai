"""AI call budget: per-session (per minute and per UTC day) and a GLOBAL per-UTC-day emergency cap.

What is counted: every OUTBOUND provider attempt (see discovery/llm.py and gemini_service.py), reserved immediately BEFORE the
call is made. Retries, fallback models, timeouts, errors and empty answers all count, and nothing is refunded. A model skipped
by the existing cool-down makes no attempt and is not counted.

What this is NOT (see docs/RATE_LIMITING.md):
  * it counts attempts, not tokens or money: a very long prompt costs the same as a short one. Token and cost budgets, plus
    provider-side billing alerts and quotas, are the real spending controls and are recommended future work;
  * with `MemoryStore` the counters live in this process and reset when it restarts, so it is NOT a durable production
    spending safeguard, and other processes (for example the Streamlit app) are not counted.
"""
from __future__ import annotations

import contextlib
import contextvars
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional

from .config import LimitConfig
from .identity import log_id
from .store import Quota, RateLimitStore

logger = logging.getLogger("giftbro.ratelimit")

GLOBAL_DAY, SESSION_DAY, SESSION_MIN = "global_day", "session_day", "session_min"


@dataclass(frozen=True)
class BudgetDecision:
    allowed: bool
    reason: Optional[str] = None  # internal only; never sent to the client
    retry_after: int = 0


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class AIBudget:
    def __init__(self, cfg: LimitConfig, store: RateLimitStore, utcnow: Callable[[], datetime] = _utcnow):
        self.cfg = cfg
        self.store = store
        self._utcnow = utcnow

    def next_reset(self) -> datetime:
        """The exact instant the daily counters reset: the next 00:00 UTC."""
        now = self._utcnow()
        return (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)

    def next_reset_iso(self) -> str:
        return self.next_reset().astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def seconds_until_reset(self) -> int:
        return max(1, int((self.next_reset() - self._utcnow()).total_seconds()) + 1)

    def _quotas(self, session_key: Optional[str]) -> tuple[list[Quota], list[str]]:
        c = self.cfg
        day = self._utcnow().strftime("%Y-%m-%d")
        qs = [Quota(f"ai:g:{day}", c.global_ai_per_day, 172_800, fixed=True)]
        reasons = [GLOBAL_DAY]
        if session_key:
            qs.append(Quota(f"ai:sd:{day}:{session_key}", c.ai_per_day, 172_800, fixed=True))
            reasons.append(SESSION_DAY)
            qs.append(Quota(f"ai:sm:{session_key}", c.ai_per_min, 60))
            reasons.append(SESSION_MIN)
        return qs, reasons

    def _decision(self, out, reasons) -> BudgetDecision:
        if out.allowed:
            return BudgetDecision(True)
        reason = reasons[out.failed_index or 0]
        retry = out.retry_after if reason == SESSION_MIN else self.seconds_until_reset()
        return BudgetDecision(False, reason, retry)

    def try_consume(self, session_key: Optional[str]) -> BudgetDecision:
        """Reserve ONE outbound attempt. Always enforced when rate limiting is enabled (log_only mode never relaxes it)."""
        if not self.cfg.enabled:
            return BudgetDecision(True)
        qs, reasons = self._quotas(session_key)
        d = self._decision(self.store.try_consume(qs), reasons)
        if not d.allowed:
            logger.warning("AI budget exhausted (%s) session=%s retry_after=%ss", d.reason,
                           log_id(self.cfg.session_secret, session_key or "none"), d.retry_after)
        return d

    def check(self, session_key: Optional[str]) -> BudgetDecision:
        """Would one more attempt be allowed? Counts nothing (used for the pre-flight check before a turn starts)."""
        if not self.cfg.enabled:
            return BudgetDecision(True)
        qs, reasons = self._quotas(session_key)
        return self._decision(self.store.peek(qs), reasons)


# --- per-request scope: tells the AI call sites WHICH session is spending, and records a mid-turn denial -----------------
class AIScope:
    def __init__(self, session_key: Optional[str]):
        self.session_key = session_key
        self.denied: Optional[BudgetDecision] = None


_current: contextvars.ContextVar[Optional[AIScope]] = contextvars.ContextVar("giftbro_ai_scope", default=None)


@contextlib.contextmanager
def ai_scope(session_key: Optional[str]):
    scope = AIScope(session_key)
    token = _current.set(scope)
    try:
        yield scope
    finally:
        _current.reset(token)


def current_scope() -> Optional[AIScope]:
    return _current.get()
