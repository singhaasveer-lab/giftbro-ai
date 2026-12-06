"""Process-wide Accounts instance, created lazily from the environment (tests call `configure` with their own settings)."""
from __future__ import annotations

import threading
from typing import Mapping, Optional

import ratelimit

from .config import AccountsConfig
from .service import Accounts

_lock = threading.Lock()
_state: dict = {}


def configure(env: Optional[Mapping[str, str]] = None, *, secret: Optional[str] = None) -> Accounts:
    """(Re)build the Accounts service. The HMAC secret is the rate limiter's session secret unless one is passed (tests)."""
    with _lock:
        cfg = AccountsConfig.from_env(env)
        _state["accounts"] = Accounts(cfg, secret or ratelimit.get_config().session_secret, store=ratelimit.get_store())
        return _state["accounts"]


def get_accounts() -> Accounts:
    if "accounts" not in _state:
        configure()
    return _state["accounts"]
