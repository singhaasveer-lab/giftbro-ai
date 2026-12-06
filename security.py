"""Shared security helpers for GiftBro AI (API and Streamlit UI).

- HTML escaping for untrusted text
- In-memory sliding-window rate limiter
- API-key verification (constant time, deny-by-default)
- Argon2id password hashing / verification for the optional UI login gate

Generate a password hash for the UI gate with:
    python security.py hash
"""
from __future__ import annotations

import hmac
import html
import os
import traceback
import logging
import threading
import time
from collections import defaultdict, deque

from argon2 import PasswordHasher
from dotenv import load_dotenv
from argon2.exceptions import InvalidHashError, VerificationError

# ------------------------------------------------------------
# Environment
# ------------------------------------------------------------

# Load .env for every entry point (API, UI, scripts). Real env vars win.
load_dotenv()


def is_production() -> bool:
    return os.getenv("GIFTBRO_ENV", "development").lower() == "production"


# ------------------------------------------------------------
# Escaping / input hygiene
# ------------------------------------------------------------


def esc(value: object) -> str:
    """Escape untrusted text before it is placed inside HTML."""
    return html.escape(str(value if value is not None else ""), quote=True)


def clean_text(value: object, max_len: int = 500) -> str:
    """Strip control characters, collapse whitespace (line breaks become spaces) and cap length."""
    text = "".join(
        ch if ch.isprintable() else (" " if ch.isspace() else "") for ch in str(value or "")
    )
    return " ".join(text.split())[:max_len]


# ------------------------------------------------------------
# Logging
# ------------------------------------------------------------

# Every logger that can record a crash while handling someone's request.
CRASH_LOGGERS = ("giftbro.api", "giftbro.discovery", "giftbro.accounts", "uvicorn.error")


class SafeTracebacks(logging.Filter):
    """Replace a logged exception with its type and the places it passed through. Error messages are dropped: validation and database
    errors repeat the offending value, which may be something a person typed (a chat message, a name, a password)."""

    def filter(self, record: logging.LogRecord) -> bool:
        if record.exc_info and record.exc_info[0] is not None:
            error, _value, trace = record.exc_info
            where = " <- ".join(f"{os.path.basename(f.filename)}:{f.lineno} {f.name}" for f in reversed(traceback.extract_tb(trace)[-8:]))
            record.exc_info, record.exc_text = None, f"[{error.__name__}] at {where}"  # a formatter prints this under the message
        return True


_safe_tracebacks = SafeTracebacks()


def protect_logs() -> None:
    """Install the filter (safe to call again)."""
    for name in CRASH_LOGGERS:
        logging.getLogger(name).addFilter(_safe_tracebacks)


# ------------------------------------------------------------
# Rate limiting
# ------------------------------------------------------------


class RateLimiter:
    """Thread-safe sliding-window limiter keyed by an arbitrary string."""

    def __init__(self) -> None:
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] >= window_seconds:
                hits.popleft()
            if len(hits) >= limit:
                return False, max(1, int(window_seconds - (now - hits[0])) + 1)
            hits.append(now)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


# ------------------------------------------------------------
# API key (server-to-server access to the FastAPI backend)
# ------------------------------------------------------------


def api_keys_configured() -> list[str]:
    raw = os.getenv("GIFTBRO_API_KEYS", "")
    return [k.strip() for k in raw.split(",") if len(k.strip()) >= 16]


def verify_api_key(candidate: str | None) -> bool:
    """Constant-time check. Denies everything when no key is configured."""
    if not candidate:
        return False
    ok = False
    for key in api_keys_configured():
        ok |= hmac.compare_digest(candidate.encode(), key.encode())
    return ok


# ------------------------------------------------------------
# Passwords (Argon2id)
# ------------------------------------------------------------

_hasher = PasswordHasher()  # argon2id with library defaults (RFC 9106 low-memory)


# Each hash or check deliberately uses about 64 MB of memory. Without a bound, 40 simultaneous sign-ins took 2.6 GB. Extra requests
# wait their turn (a fraction of a second); the strength of each hash is unchanged.
HASH_CONCURRENCY = 4
_hash_slots = threading.BoundedSemaphore(HASH_CONCURRENCY)


def hash_password(password: str) -> str:
    with _hash_slots:
        return _hasher.hash(password)


def verify_password(stored_hash: str, password: str) -> bool:
    try:
        with _hash_slots:
            return _hasher.verify(stored_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def password_policy_error(password: str) -> str | None:
    if len(password) < 12:
        return "Password must be at least 12 characters."
    if len(password) > 128:
        return "Password must be at most 128 characters."
    if password.lower() == password or password.upper() == password:
        return "Use a mix of upper- and lower-case letters."
    if not any(ch.isdigit() for ch in password):
        return "Include at least one digit."
    return None


if __name__ == "__main__":
    import getpass
    import sys

    if len(sys.argv) > 1 and sys.argv[1] == "hash":
        pw = getpass.getpass("New password: ")
        problem = password_policy_error(pw)
        if problem:
            sys.exit(problem)
        if pw != getpass.getpass("Repeat password: "):
            sys.exit("Passwords do not match.")
        print("Put this in .env as GIFTBRO_APP_PASSWORD_HASH (use single quotes):")
        print(f"GIFTBRO_APP_PASSWORD_HASH='{hash_password(pw)}'")
    else:
        print("Usage: python security.py hash")
