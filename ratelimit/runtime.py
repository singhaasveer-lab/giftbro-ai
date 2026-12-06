"""Process-wide singletons (config, store, services), created lazily from the environment.

Everything here is IN MEMORY and per process; see store.py for what that does and does not guarantee.
"""
from __future__ import annotations

import logging
import threading
from typing import Mapping, Optional

from .ai_budget import AIBudget, current_scope
from .config import LimitConfig
from .policy import RateLimitService
from .store import MemoryStore

logger = logging.getLogger("giftbro.ratelimit")
_lock = threading.Lock()
_state: dict = {}


def _build(env: Optional[Mapping[str, str]] = None) -> dict:
    cfg = LimitConfig.from_env(env)
    store = MemoryStore()
    logger.warning(
        "rate-limit store: memory (single instance only; resets on restart; not shared across instances or processes; "
        "the AI budget is therefore NOT a durable spending safeguard). mode=%s enabled=%s", cfg.mode, cfg.enabled)
    return {"cfg": cfg, "store": store, "service": RateLimitService(cfg, store), "budget": AIBudget(cfg, store)}


def _get() -> dict:
    if not _state:
        with _lock:
            if not _state:
                _state.update(_build())
    return _state


def get_config() -> LimitConfig:
    return _get()["cfg"]


def get_store() -> MemoryStore:
    """The shared in-memory counter store (used by the account routes for their own per-IP limits)."""
    return _get()["store"]


def get_service() -> RateLimitService:
    return _get()["service"]


def get_budget() -> AIBudget:
    return _get()["budget"]


def configure(env: Optional[Mapping[str, str]] = None) -> None:
    """(Re)build from `env` (default: the process environment). Used at API start-up and by tests."""
    with _lock:
        _state.clear()
        _state.update(_build(env))


def reserve_ai_attempt() -> bool:
    """Called by the AI call sites immediately before EVERY outbound provider attempt. True = go ahead.
    On refusal the current request scope (if any) remembers why, so the route can tell the user."""
    scope = current_scope()
    decision = get_budget().try_consume(scope.session_key if scope else None)
    if not decision.allowed and scope is not None and scope.denied is None:
        scope.denied = decision
    return decision.allowed
