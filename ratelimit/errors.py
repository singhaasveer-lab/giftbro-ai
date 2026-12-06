"""Errors the rate limiter raises and the JSON contract the API returns for them.

Customer-facing text lives here (one place). No limit or budget value is ever put into a response; the only number sent
is `retry_after` (whole seconds), which the client needs for its countdown.
"""
from __future__ import annotations

RATE_LIMITED_MESSAGE = "You're making requests a little too quickly. Please wait before trying again."
UNAVAILABLE_MESSAGE = "GiftBro's assistant is temporarily unavailable. Please try again later."
DAILY_LIMIT_MESSAGE = "You've reached your daily GiftBro AI limit. Your allowance will reset at the displayed time."

CODE_RATE_LIMITED = "rate_limited"  # HTTP 429: this session or IP is going too fast
CODE_DAILY_LIMIT = "daily_limit"  # HTTP 429: this session used its daily AI allowance (retry_after = until UTC midnight)
CODE_UNAVAILABLE = "service_unavailable"  # HTTP 503: service-wide AI budget exhausted


class RateLimitError(Exception):
    """Raised by the policy; api.py turns it into the JSON response below."""

    def __init__(self, status: int, code: str, message: str, retry_after: int, extra: dict | None = None):
        super().__init__(message)
        self.extra = extra or {}
        self.status = status
        self.code = code
        self.message = message
        self.retry_after = max(1, int(retry_after))

    def body(self) -> dict:
        return {"detail": self.message, "code": self.code, "retry_after": self.retry_after, **self.extra}

    def headers(self) -> dict:
        return {"Retry-After": str(self.retry_after)}


def rate_limited(retry_after: int) -> RateLimitError:
    return RateLimitError(429, CODE_RATE_LIMITED, RATE_LIMITED_MESSAGE, retry_after)


def daily_limit(retry_after: int, reset_at: str | None = None) -> RateLimitError:
    """`reset_at` is the exact UTC instant the allowance resets (ISO 8601, ends in Z); the client shows it in local time."""
    return RateLimitError(429, CODE_DAILY_LIMIT, DAILY_LIMIT_MESSAGE, retry_after, {"reset_at": reset_at} if reset_at else None)


def unavailable(retry_after: int) -> RateLimitError:
    return RateLimitError(503, CODE_UNAVAILABLE, UNAVAILABLE_MESSAGE, retry_after)
