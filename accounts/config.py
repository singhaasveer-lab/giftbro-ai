"""Account configuration, read from environment variables (never from code defaults for secrets).

The HMAC secret used for CSRF tokens and for hashing e-mails and IPs in the login-attempt log is the SAME secret the rate limiter
and the anonymous-session cookie use (`GIFTBRO_SESSION_SECRET`), so there is exactly one secret to manage. Each use is
domain-separated by a prefix, so a value produced for one purpose can never be replayed for another.
"""
from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Optional
from urllib.parse import urlparse

from .backups import BackupError, BackupPolicy

BASE_DIR = Path(__file__).resolve().parent.parent


class AccountsConfigError(ValueError):
    pass


def _int(env: Mapping[str, str], name: str, default: int, lo: int, hi: int) -> int:
    raw = (env.get(name) or "").strip()
    if not raw:
        return default
    try:
        v = int(raw)
    except ValueError:
        raise AccountsConfigError(f"{name} must be an integer") from None
    if not lo <= v <= hi:
        raise AccountsConfigError(f"{name} must be between {lo} and {hi}")
    return v


def _flag(env: Mapping[str, str], name: str, default: bool) -> bool:
    raw = (env.get(name) or "").strip().lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on"}


def _is_loopback_host(host: str) -> bool:
    h = (host or "").strip().lower().strip("[]")
    if h == "localhost":
        return True
    try:
        return ipaddress.ip_address(h).is_loopback
    except ValueError:
        return False


@dataclass(frozen=True)
class AccountsConfig:
    db_path: Path
    registration_enabled: bool
    session_absolute_days: int  # a session never lives longer than this, however active
    session_idle_hours: int  # ...and ends after this long without use
    login_window_minutes: int  # failures are counted over this window
    login_fail_per_account_ip: int  # failures per (account, IP) before a lockout
    login_fail_per_account: int  # failures per account from ANY address (distributed guessing)
    login_fail_per_ip: int  # failures per IP across accounts (credential stuffing)
    register_per_hour_per_ip: int
    max_recipients: int
    max_memories_per_recipient: int
    legacy_claim_enabled: bool
    legacy_db_path: Path
    # --- password reset by e-mail (provider-neutral SMTP; everything comes from environment variables, nothing is hardcoded) ---
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_security: str = "starttls"  # starttls | ssl | none (none is accepted for a loopback host only)
    smtp_timeout_s: int = 10
    public_url: str = ""  # the site's own address, used to build the link in the e-mail
    reset_token_minutes: int = 30
    reset_per_email_per_hour: int = 3
    reset_per_ip_per_hour: int = 20

    backups: BackupPolicy = field(default_factory=BackupPolicy)  # encrypted, expiring backups (accounts/backups.py)

    @property
    def email_configured(self) -> bool:
        """True only when a message could really be delivered. Without this, no reset token is created and nothing is sent."""
        if not (self.smtp_host and self.smtp_from and self.public_url):
            return False
        if self.smtp_security == "none":
            return _is_loopback_host(self.smtp_host)
        return bool(self.smtp_username and self.smtp_password)

    @classmethod
    def from_env(cls, env: Optional[Mapping[str, str]] = None) -> "AccountsConfig":
        env = os.environ if env is None else env
        db = (env.get("GIFTBRO_ACCOUNTS_DB") or "").strip()
        legacy = (env.get("GIFTBRO_LEGACY_DB") or "").strip()
        host = (env.get("GIFTBRO_SMTP_HOST") or "").strip()
        security = (env.get("GIFTBRO_SMTP_SECURITY") or "starttls").strip().lower()
        if security not in {"starttls", "ssl", "none"}:
            raise AccountsConfigError("GIFTBRO_SMTP_SECURITY must be starttls, ssl or none")
        if security == "none" and host and not _is_loopback_host(host):
            raise AccountsConfigError("GIFTBRO_SMTP_SECURITY=none is only allowed for a loopback SMTP host: credentials and reset links must not travel unencrypted")
        public = (env.get("GIFTBRO_PUBLIC_URL") or "").strip().rstrip("/")
        if public:
            u = urlparse(public)
            if u.scheme not in {"http", "https"} or not u.hostname or u.username or u.password or u.query or u.fragment or u.path not in {"", "/"}:
                raise AccountsConfigError("GIFTBRO_PUBLIC_URL must look like https://giftbro.example (no path, query, fragment or credentials)")
            if u.scheme == "http" and not _is_loopback_host(u.hostname):
                raise AccountsConfigError("GIFTBRO_PUBLIC_URL must use https (http is accepted for localhost only): the reset link carries a secret")
        user = (env.get("GIFTBRO_SMTP_USERNAME") or "").strip()
        pw = env.get("GIFTBRO_SMTP_PASSWORD") or ""
        if bool(user) != bool(pw):
            raise AccountsConfigError("GIFTBRO_SMTP_USERNAME and GIFTBRO_SMTP_PASSWORD must be set together")
        legacy_path = Path(legacy) if legacy else BASE_DIR / "giftbro.db"
        try:
            policy = BackupPolicy.from_env(env, protected=(legacy_path, BASE_DIR / "giftbro.db"))
        except BackupError as e:
            raise AccountsConfigError(str(e)) from None
        return cls(
            backups=policy,
            db_path=Path(db) if db else BASE_DIR / "giftbro_accounts.db",
            registration_enabled=_flag(env, "GIFTBRO_REGISTRATION_ENABLED", True),
            session_absolute_days=_int(env, "GIFTBRO_AUTH_SESSION_DAYS", 30, 1, 365),
            session_idle_hours=_int(env, "GIFTBRO_AUTH_IDLE_HOURS", 168, 1, 24 * 365),
            login_window_minutes=_int(env, "GIFTBRO_AUTH_LOCKOUT_MINUTES", 15, 1, 1440),
            login_fail_per_account_ip=_int(env, "GIFTBRO_AUTH_FAILS_PER_ACCOUNT_IP", 5, 1, 1000),
            login_fail_per_account=_int(env, "GIFTBRO_AUTH_FAILS_PER_ACCOUNT", 15, 1, 10000),
            login_fail_per_ip=_int(env, "GIFTBRO_AUTH_FAILS_PER_IP", 40, 1, 100000),
            register_per_hour_per_ip=_int(env, "GIFTBRO_REGISTER_PER_HOUR", 10, 1, 10000),
            max_recipients=_int(env, "GIFTBRO_MAX_RECIPIENTS", 100, 1, 10000),
            max_memories_per_recipient=_int(env, "GIFTBRO_MAX_MEMORIES", 200, 1, 10000),
            # Off by default: copying pre-2.0 data into an account is an explicit, owner-enabled, one-time action.
            legacy_claim_enabled=_flag(env, "GIFTBRO_LEGACY_CLAIM_ENABLED", False),
            legacy_db_path=legacy_path,
            smtp_host=host,
            smtp_port=_int(env, "GIFTBRO_SMTP_PORT", 587, 1, 65535),
            smtp_username=user,
            smtp_password=pw,
            smtp_from=(env.get("GIFTBRO_SMTP_FROM") or "").strip(),
            smtp_security=security,
            smtp_timeout_s=_int(env, "GIFTBRO_SMTP_TIMEOUT_SECONDS", 10, 1, 120),
            public_url=public,
            reset_token_minutes=_int(env, "GIFTBRO_RESET_TOKEN_MINUTES", 30, 5, 1440),
            reset_per_email_per_hour=_int(env, "GIFTBRO_RESET_PER_EMAIL_PER_HOUR", 3, 1, 100),
            reset_per_ip_per_hour=_int(env, "GIFTBRO_RESET_PER_HOUR_PER_IP", 20, 1, 10000),
        )
