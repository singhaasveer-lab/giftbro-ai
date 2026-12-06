"""Errors raised by the account services and the JSON contract the routes turn them into.

Messages are deliberately generic where specifics would help an attacker (which accounts exist, whether a password was nearly
right, whether an account is disabled). `code` is machine-readable; `detail` is for people.
"""
from __future__ import annotations

from typing import Optional


class AccountError(Exception):
    def __init__(self, status: int, code: str, detail: str, retry_after: Optional[int] = None):
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail
        self.retry_after = retry_after

    def body(self) -> dict:
        out = {"detail": self.detail, "code": self.code}
        if self.retry_after is not None:
            out["retry_after"] = self.retry_after
        return out

    def headers(self) -> dict:
        return {"Retry-After": str(self.retry_after)} if self.retry_after is not None else {}


GENERIC_LOGIN_FAILURE = "Incorrect email or password."
GENERIC_REGISTER_FAILURE = "We couldn't create an account with those details."


def unauthenticated() -> AccountError:
    return AccountError(401, "unauthenticated", "Please sign in to continue.")


def forbidden() -> AccountError:
    return AccountError(403, "forbidden", "You don't have permission to do that.")


def not_found() -> AccountError:
    # Used for missing objects AND for objects owned by someone else: the two are indistinguishable by design.
    return AccountError(404, "not_found", "Not found.")


def csrf_failed() -> AccountError:
    return AccountError(403, "csrf_failed", "The request could not be verified. Reload the page and try again.")
