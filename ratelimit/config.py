"""Rate-limit and AI-budget configuration. Every limit comes from an environment variable; nothing is hardcoded elsewhere.

The defaults below are BETA defaults, not permanent production values (see docs/RATE_LIMITING.md).
"""
from __future__ import annotations

import ipaddress
import logging
import os
from dataclasses import dataclass
from typing import Mapping

logger = logging.getLogger("giftbro.ratelimit")

# Used ONLY outside production when GIFTBRO_SESSION_SECRET is unset, so local development works out of the box.
# It is public (it is in the source), so it is never accepted in production.
DEV_SESSION_SECRET = "giftbro-dev-only-session-secret-not-for-production-use"
MIN_SECRET_LENGTH = 32


class ConfigError(RuntimeError):
    """The rate-limit configuration is invalid. The API refuses to start rather than run with a silent bypass."""


def _int(env: Mapping[str, str], name: str, default: int) -> int:
    raw = (env.get(name) or "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise ConfigError(f"{name} must be a whole number, got {raw!r}") from None
    if value < 1:
        raise ConfigError(f"{name} must be at least 1, got {value}")
    return value


def _networks(raw: str) -> tuple:
    out = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            out.append(ipaddress.ip_network(part, strict=False))
        except ValueError:
            raise ConfigError(f"GIFTBRO_TRUSTED_PROXIES contains an invalid address or network: {part!r}") from None
    return tuple(out)


@dataclass(frozen=True)
class LimitConfig:
    enabled: bool
    mode: str  # "enforce" | "log_only"
    backend: str  # only "memory" exists today
    session_per_min: int
    ip_per_min: int
    new_conversations: int
    new_conversations_window: int
    ai_per_min: int
    ai_per_day: int
    global_ai_per_day: int
    new_sessions_per_min: int
    trusted_proxies: tuple
    client_ip_header: str
    session_secret: str
    production: bool
    # Per-address limits are DEFERRED while the address is not a real client address (see identity.is_shared_address). Setting
    # this forces them on anyway: for a deployment whose address handling has been verified, and for tests of the mechanism.
    enforce_shared_ip_limits: bool = False
    # Emergency ceilings for the WHOLE service, shared by everyone: they protect the process against a flood, and are set far above
    # ordinary use so that one visitor's activity does not become another's refusal.
    global_new_sessions_per_min: int = 600
    global_new_conversations_per_min: int = 600

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "LimitConfig":
        env = os.environ if env is None else env
        production = (env.get("GIFTBRO_ENV", "development") or "development").strip().lower() == "production"
        mode = (env.get("GIFTBRO_RATELIMIT_MODE") or "enforce").strip().lower()
        if mode not in ("enforce", "log_only"):
            raise ConfigError(f"GIFTBRO_RATELIMIT_MODE must be 'enforce' or 'log_only', got {mode!r}")
        backend = (env.get("GIFTBRO_RATELIMIT_BACKEND") or "memory").strip().lower()
        if backend != "memory":
            # A shared store (for example Redis) is NOT implemented. Refuse to start instead of pretending it is active.
            raise ConfigError(
                f"GIFTBRO_RATELIMIT_BACKEND={backend!r} is not implemented. Only 'memory' exists; "
                "a shared store must be added before multi-instance deployment (docs/RATE_LIMITING.md)."
            )
        enabled = (env.get("GIFTBRO_RATELIMIT_ENABLED") or "1").strip().lower() not in ("0", "false", "no", "off")
        secret = (env.get("GIFTBRO_SESSION_SECRET") or "").strip()
        if not secret:
            if production:
                raise ConfigError("GIFTBRO_SESSION_SECRET is required in production (at least 32 random characters).")
            secret = DEV_SESSION_SECRET
            logger.warning("GIFTBRO_SESSION_SECRET is not set: using the public development secret. Never do this in production.")
        elif len(secret) < MIN_SECRET_LENGTH:
            raise ConfigError(f"GIFTBRO_SESSION_SECRET must be at least {MIN_SECRET_LENGTH} characters.")
        elif production and secret == DEV_SESSION_SECRET:
            raise ConfigError("GIFTBRO_SESSION_SECRET must not be the development secret in production.")
        return cls(
            enabled=enabled,
            mode=mode,
            backend=backend,
            session_per_min=_int(env, "GIFTBRO_LIMIT_SESSION_PER_MIN", 60),
            ip_per_min=_int(env, "GIFTBRO_LIMIT_IP_PER_MIN", 120),
            new_conversations=_int(env, "GIFTBRO_LIMIT_SESSION_NEW_CONVERSATIONS", 10),
            new_conversations_window=_int(env, "GIFTBRO_LIMIT_SESSION_NEW_CONVERSATIONS_WINDOW_SECONDS", 600),
            ai_per_min=_int(env, "GIFTBRO_LIMIT_SESSION_AI_PER_MIN", 10),
            ai_per_day=_int(env, "GIFTBRO_LIMIT_SESSION_AI_PER_DAY", 30),
            global_ai_per_day=_int(env, "GIFTBRO_LIMIT_GLOBAL_AI_PER_DAY", 500),
            new_sessions_per_min=_int(env, "GIFTBRO_LIMIT_NEW_SESSIONS_PER_MIN", 30),
            global_new_sessions_per_min=_int(env, "GIFTBRO_LIMIT_GLOBAL_NEW_SESSIONS_PER_MIN", 600),
            global_new_conversations_per_min=_int(env, "GIFTBRO_LIMIT_GLOBAL_NEW_CONVERSATIONS_PER_MIN", 600),
            trusted_proxies=_networks(env.get("GIFTBRO_TRUSTED_PROXIES", "") or ""),
            client_ip_header=(env.get("GIFTBRO_CLIENT_IP_HEADER") or "").strip().lower(),
            session_secret=secret,
            production=production,
            enforce_shared_ip_limits=(env.get("GIFTBRO_ENFORCE_SHARED_IP_LIMITS") or "").strip().lower() in {"1", "true", "yes", "on"},
        )
