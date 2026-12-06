"""GiftBro rate limiting and AI budget. See docs/RATE_LIMITING.md for the architecture and its limitations."""
from .ai_budget import AIBudget, BudgetDecision, ai_scope, current_scope
from .config import ConfigError, LimitConfig
from .errors import RateLimitError
from .identity import Identity, identity_from, is_shared_address, sign_session, verify_session
from .policy import RateLimitService
from .runtime import configure, get_budget, get_config, get_service, get_store, reserve_ai_attempt
from .store import MemoryStore, Outcome, Quota, RateLimitStore

__all__ = [
    "AIBudget", "BudgetDecision", "ai_scope", "current_scope", "ConfigError", "LimitConfig", "RateLimitError", "Identity",
    "identity_from", "is_shared_address", "sign_session", "verify_session", "RateLimitService", "configure", "get_budget", "get_config",
    "get_service", "get_store", "reserve_ai_attempt", "MemoryStore", "Outcome", "Quota", "RateLimitStore",
]
