"""Request rate limiting: per-IP, per-session, new conversations and new-session minting, plus service-wide emergency ceilings.

One atomic `try_consume` covers every tier that applies to a request, so a rejected request consumes nothing at any tier.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

from .config import LimitConfig
from .errors import RateLimitError, rate_limited, unavailable
from .identity import Identity, log_id
from .store import Quota, RateLimitStore

logger = logging.getLogger("giftbro.ratelimit")


@dataclass(frozen=True)
class Violation:
    scope: str  # internal only (logs), never sent to the client
    retry_after: int


class RateLimitService:
    def __init__(self, cfg: LimitConfig, store: RateLimitStore):
        self.cfg = cfg
        self.store = store

    def _quotas(self, ident: Identity, new_conversation: bool) -> tuple[list[Quota], list[str]]:
        c = self.cfg
        qs, scopes = [], []
        if not ident.ip_shared:  # deferred for shared/loopback addresses: one counter would cover every visitor
            qs.append(Quota(f"ip:{ident.ip}", c.ip_per_min, 60))
            scopes.append("ip")
        qs.append(Quota(f"sess:{ident.session_key}", c.session_per_min, 60))
        scopes.append("session")
        if new_conversation:
            qs.append(Quota(f"newconv:{ident.session_key}", c.new_conversations, c.new_conversations_window))
            scopes.append("new_conversation")
        # `new_session` is reported ONLY when the frontend just minted a session; reusing a valid session never lands here.
        if ident.new_session and not ident.ip_shared:  # per address, so only with a real client address (as the other IP limit)
            qs.append(Quota(f"newsess:{ident.ip}", c.new_sessions_per_min, 60))
            scopes.append("new_session")
        # last, so that a visitor over their own allowance is told that, and consumes nothing from these
        if ident.new_session:
            qs.append(Quota("global:newsess", c.global_new_sessions_per_min, 60))
            scopes.append("global_new_session")
        if new_conversation:
            qs.append(Quota("global:newconv", c.global_new_conversations_per_min, 60))
            scopes.append("global_new_conversation")
        return qs, scopes

    def check(self, ident: Identity, *, new_conversation: bool = False) -> Optional[Violation]:
        if not self.cfg.enabled:
            return None
        qs, scopes = self._quotas(ident, new_conversation)
        out = self.store.try_consume(qs)
        if out.allowed:
            return None
        v = Violation(scopes[out.failed_index or 0], out.retry_after)
        secret = self.cfg.session_secret
        logger.warning("rate limit %s scope=%s ip=%s session=%s retry_after=%ss",
                       "WOULD BLOCK (log_only)" if self.cfg.mode == "log_only" else "blocked", v.scope,
                       log_id(secret, ident.ip), log_id(secret, ident.session_key), v.retry_after)
        return None if self.cfg.mode == "log_only" else v

    def enforce(self, ident: Identity, *, new_conversation: bool = False) -> None:
        v = self.check(ident, new_conversation=new_conversation)
        if v is not None:
            if v.scope.startswith("global_"):  # not this visitor's doing: say the service is busy (503), not that they are too fast
                raise unavailable(v.retry_after)
            raise rate_limited(v.retry_after)
