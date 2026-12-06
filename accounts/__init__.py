"""GiftBro accounts (roadmap Phase 5): registration, login, secure sessions, recipient profiles, consents, preferences, dashboard.

Storage is a separate SQLite file (`giftbro_accounts.db`); the legacy `giftbro.db` is never written to. The anonymous session
system (`ratelimit`) is unchanged and keeps working for visitors who never sign in.
"""
from .config import AccountsConfig, AccountsConfigError
from .errors import AccountError
from .runtime import configure, get_accounts
from .service import Accounts

__all__ = ["Accounts", "AccountsConfig", "AccountsConfigError", "AccountError", "configure", "get_accounts"]
