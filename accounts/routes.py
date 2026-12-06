"""HTTP routes for accounts. Mounted behind the same deny-by-default API-key check as the other routes.

The browser never talks to this API. The Next.js server does, holding the HttpOnly login cookie and forwarding its value in
`X-GiftBro-Auth`; the CSRF token the browser's script holds is forwarded in `X-CSRF-Token` and verified HERE as well as in Next.js.
Every state-changing authenticated route needs a valid CSRF token; every object route filters by the signed-in user (404 otherwise).
"""
from __future__ import annotations

import re
from datetime import date
from typing import Callable, Literal, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from pydantic import BaseModel, Field, field_validator, model_validator

import ratelimit
from ratelimit import identity_from
from security import clean_text

from . import backups, hooks
from .db import CONSENT_KINDS, MEMORY_KINDS, TRAITS
from .errors import AccountError, csrf_failed, unauthenticated
from .runtime import get_accounts

AUTH_HEADER = "x-giftbro-auth"
CSRF_HEADER = "x-csrf-token"
UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}

AgeBand = Literal["child", "teen", "young_adult", "adult", "middle_age", "senior"]
MemoryKind = Literal["likes", "dislikes", "owns", "allergy", "style", "note"]
ConsentKind = Literal["memory", "image_analysis", "reminders", "analytics"]


class _Strict(BaseModel):
    model_config = {"extra": "forbid"}


class RegisterIn(_Strict):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)
    display_name: Optional[str] = Field(default=None, max_length=60)


class LoginIn(_Strict):
    email: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class PasswordIn(_Strict):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=1, max_length=128)


class ResetRequestIn(_Strict):
    email: str = Field(min_length=1, max_length=254)


class ResetConfirmIn(_Strict):
    token: str = Field(min_length=20, max_length=200)
    new_password: str = Field(min_length=1, max_length=128)


class ProfileIn(_Strict):
    display_name: Optional[str] = Field(default=None, max_length=60)
    locale: Optional[str] = Field(default=None, max_length=12)


class ConsentIn(_Strict):
    kind: ConsentKind
    granted: bool


class PreferencesIn(_Strict):
    default_budget_min: Optional[int] = Field(default=None, ge=0, le=10_000_000)
    default_budget_max: Optional[int] = Field(default=None, ge=0, le=10_000_000)
    gift_style: list[str] = Field(default_factory=list, max_length=12)
    excluded_categories: list[str] = Field(default_factory=list, max_length=20)
    excluded_brands: list[str] = Field(default_factory=list, max_length=20)
    preferred_retailers: list[str] = Field(default_factory=list, max_length=12)

    @field_validator("gift_style", "excluded_categories", "excluded_brands", "preferred_retailers")
    @classmethod
    def _clean_list(cls, values: list[str]) -> list[str]:
        out = []
        for v in values:
            c = clean_text(v, 60)
            if c and c not in out:
                out.append(c)
        return out

    @model_validator(mode="after")
    def _range(self):
        if self.default_budget_min is not None and self.default_budget_max is not None and self.default_budget_min > self.default_budget_max:
            raise ValueError("default_budget_min must not exceed default_budget_max")
        return self


def _month_day(v: str) -> str:
    if not re.fullmatch(r"\d{2}-\d{2}", v):
        raise ValueError("use MM-DD")
    m, d = int(v[:2]), int(v[3:])
    try:
        date(2000, m, d)  # 2000 is a leap year, so 02-29 is allowed
    except ValueError:
        raise ValueError("not a real date") from None
    return v


class _RecipientFields(_Strict):
    relationship: Optional[str] = Field(default=None, max_length=60)
    birthday_month_day: Optional[str] = None
    age_band: Optional[AgeBand] = None
    memory_enabled: Optional[bool] = None
    traits: Optional[dict[str, float]] = None

    @field_validator("birthday_month_day")
    @classmethod
    def _bd(cls, v):
        return None if v is None else _month_day(v)

    @field_validator("relationship")
    @classmethod
    def _rel(cls, v):
        return None if v is None else (clean_text(v, 60) or None)

    @field_validator("traits")
    @classmethod
    def _traits(cls, v):
        if v is None:
            return v
        if len(v) > len(TRAITS):
            raise ValueError("too many traits")
        for k, s in v.items():
            if k not in TRAITS:
                raise ValueError(f"unknown trait: {k}")
            if not 0 <= s <= 1:
                raise ValueError("trait scores are between 0 and 1")
        return v


class RecipientIn(_RecipientFields):
    name: str = Field(min_length=1, max_length=80)

    @field_validator("name")
    @classmethod
    def _name(cls, v):
        c = clean_text(v, 80)
        if not c:
            raise ValueError("must not be blank")
        return c


class RecipientPatch(_RecipientFields):
    name: Optional[str] = Field(default=None, min_length=1, max_length=80)

    @field_validator("name")
    @classmethod
    def _name(cls, v):
        if v is None:
            return v
        c = clean_text(v, 80)
        if not c:
            raise ValueError("must not be blank")
        return c


class MemoryIn(_Strict):
    kind: MemoryKind
    text: str = Field(min_length=1, max_length=500)

    @field_validator("text")
    @classmethod
    def _t(cls, v):
        c = clean_text(v, 500)
        if not c:
            raise ValueError("must not be blank")
        return c


class MemoryPatch(_Strict):
    kind: Optional[MemoryKind] = None
    text: Optional[str] = Field(default=None, min_length=1, max_length=500)

    @field_validator("text")
    @classmethod
    def _t(cls, v):
        if v is None:
            return v
        c = clean_text(v, 500)
        if not c:
            raise ValueError("must not be blank")
        return c


class PasswordConfirmIn(_Strict):
    password: str = Field(min_length=1, max_length=128)


class ClaimIn(_Strict):
    password: str = Field(min_length=1, max_length=128)
    confirm: Literal[True]


class RecipientDeleteIn(_Strict):
    confirm: Literal[True]  # an explicit confirmation is required
    expected_total: int = Field(ge=1)  # the number of records the person was shown


def make_router(api_key_auth: Callable) -> APIRouter:
    router = APIRouter(tags=["accounts"], dependencies=[Depends(api_key_auth)])

    def guard(request: Request):
        """Per-IP and per-session request limits (the same limiter as discovery). Returns the identity (its `ip` feeds the lockout)."""
        ident = identity_from(request.headers, request.client.host if request.client else None, ratelimit.get_config())
        ratelimit.get_service().enforce(ident)
        return ident

    def user_ctx(request: Request, ident=Depends(guard)) -> dict:
        ctx = get_accounts().authenticate(request.headers.get(AUTH_HEADER))
        if not ctx:
            raise unauthenticated()
        ctx["ip"] = ident.ip
        ctx["ip_known"] = not ident.ip_shared
        return ctx

    def csrf_ctx(request: Request, ctx: dict = Depends(user_ctx)) -> dict:
        if request.method in UNSAFE and not get_accounts().check_csrf(ctx["token_hash"], request.headers.get(CSRF_HEADER)):
            raise csrf_failed()
        return ctx

    def admin_ctx(ctx: dict = Depends(csrf_ctx)) -> dict:
        get_accounts().require_admin(ctx)
        return ctx

    A = get_accounts  # resolved per call so tests can swap the instance

    # ----------------------------------------------------------------------------------------------- auth
    @router.post("/auth/register", status_code=201)
    def register(body: RegisterIn, request: Request, ident=Depends(guard)):
        return A().register(body.email, body.password, body.display_name, ident.ip, request.headers.get("user-agent", ""), ip_known=not ident.ip_shared)

    @router.post("/auth/login")
    def login(body: LoginIn, request: Request, ident=Depends(guard)):
        return A().login(body.email, body.password, ident.ip, request.headers.get("user-agent", ""), ip_known=not ident.ip_shared)

    @router.post("/auth/logout", status_code=204)
    def logout(request: Request, ident=Depends(guard)):
        ctx = A().authenticate(request.headers.get(AUTH_HEADER))
        if ctx and not A().check_csrf(ctx["token_hash"], request.headers.get(CSRF_HEADER)):
            raise csrf_failed()
        if ctx:
            # Signing out forgets the gifting conversations THIS browser built from the account's saved profiles (shared computers),
            # not those of the same account on another device.
            hooks.erased(ctx["user_id"], owner=ident.session_key)
        A().logout(request.headers.get(AUTH_HEADER))  # signing out is always safe to complete, signed in or not

    @router.get("/auth/password-reset/status")
    def reset_status(ident=Depends(guard)):
        return {"available": A().reset_available()}

    @router.post("/auth/password-reset/request", status_code=202)
    def reset_request(body: ResetRequestIn, background: BackgroundTasks, ident=Depends(guard)):
        result = A().request_password_reset(body.email, ident.ip, ip_known=not ident.ip_shared)
        if result:
            # delivered after the response is sent, so the response time never shows whether an account exists
            background.add_task(A().mailer.send_password_reset, result[0], result[1])
        return {"message": "If that address belongs to an account, we have sent it a link to reset the password."}

    @router.post("/auth/password-reset/confirm", status_code=204)
    def reset_confirm(body: ResetConfirmIn, ident=Depends(guard)):
        A().confirm_password_reset(body.token, body.new_password, ident.ip, ip_known=not ident.ip_shared)

    @router.get("/auth/me")
    def me(ctx: dict = Depends(user_ctx)):
        return A().me(ctx)

    @router.post("/auth/password", status_code=204)
    def password(body: PasswordIn, ctx: dict = Depends(csrf_ctx)):
        A().change_password(ctx["user_id"], body.current_password, body.new_password, ctx["ip"], ctx["session_id"], ctx["ip_known"])

    @router.post("/auth/claim-legacy")
    def claim_legacy(body: ClaimIn, ctx: dict = Depends(csrf_ctx)):
        return A().claim_legacy(ctx["user_id"], body.password, ctx["ip"], ctx["ip_known"])

    # ----------------------------------------------------------------------------------------------- account
    @router.patch("/account/profile")
    def profile(body: ProfileIn, ctx: dict = Depends(csrf_ctx)):
        return A().update_profile(ctx["user_id"], body.display_name, body.locale)

    @router.get("/account/consents")
    def get_consents(ctx: dict = Depends(user_ctx)):
        return {"consents": A().get_consents(ctx["user_id"])}

    @router.put("/account/consents")
    def put_consent(body: ConsentIn, ctx: dict = Depends(csrf_ctx)):
        return {"consents": A().set_consent(ctx["user_id"], body.kind, body.granted)}

    @router.get("/account/preferences")
    def get_prefs(ctx: dict = Depends(user_ctx)):
        return A().get_preferences(ctx["user_id"])

    @router.put("/account/preferences")
    def put_prefs(body: PreferencesIn, ctx: dict = Depends(csrf_ctx)):
        return A().put_preferences(ctx["user_id"], body.model_dump(exclude_unset=True, exclude_none=True))

    @router.get("/account/export")
    def export(ctx: dict = Depends(user_ctx)):
        return A().export(ctx["user_id"])

    @router.delete("/account", status_code=204)
    def delete_account(body: PasswordConfirmIn, ctx: dict = Depends(csrf_ctx)):
        A().delete_account(ctx["user_id"], body.password, ctx["ip"], ctx["ip_known"])

    @router.get("/dashboard")
    def dashboard(ctx: dict = Depends(user_ctx)):
        return A().dashboard(ctx)

    # ----------------------------------------------------------------------------------------------- recipients
    @router.get("/recipients")
    def list_recipients(ctx: dict = Depends(user_ctx)):
        return {"recipients": A().list_recipients(ctx["user_id"])}

    @router.post("/recipients", status_code=201)
    def create_recipient(body: RecipientIn, ctx: dict = Depends(csrf_ctx)):
        return A().create_recipient(ctx["user_id"], body.model_dump(exclude_unset=True))

    @router.get("/recipients/{rid}")
    def get_recipient(rid: str, ctx: dict = Depends(user_ctx)):
        return A().get_recipient(ctx["user_id"], rid)

    @router.patch("/recipients/{rid}")
    def patch_recipient(rid: str, body: RecipientPatch, ctx: dict = Depends(csrf_ctx)):
        return A().update_recipient(ctx["user_id"], rid, body.model_dump(exclude_unset=True))

    @router.get("/recipients/{rid}/deletion-preview")
    def deletion_preview(rid: str, ctx: dict = Depends(user_ctx)):
        return A().deletion_preview(ctx["user_id"], rid)

    @router.delete("/recipients/{rid}", status_code=204)
    def delete_recipient(rid: str, body: Optional[RecipientDeleteIn] = None, ctx: dict = Depends(csrf_ctx)):
        if body is None:
            A().deletion_preview(ctx["user_id"], rid)  # someone else's recipient is a 404 before anything else is said
            raise AccountError(422, "confirmation_required", "Review what will be deleted, then confirm.")
        A().delete_recipient(ctx["user_id"], rid, body.expected_total)

    @router.get("/account/data-retention")
    def data_retention(ctx: dict = Depends(user_ctx)):
        """How long backups are kept, and whether the ones that exist right now were verified as encrypted. No paths, names or counts."""
        acc = A()
        return backups.status(acc.cfg.db_path, acc.cfg.backups)

    @router.get("/recipients/{rid}/memories")
    def list_memories(rid: str, ctx: dict = Depends(user_ctx)):
        return {"memories": A().list_memories(ctx["user_id"], rid)}

    @router.post("/recipients/{rid}/memories", status_code=201)
    def add_memory(rid: str, body: MemoryIn, ctx: dict = Depends(csrf_ctx)):
        return A().add_memory(ctx["user_id"], rid, body.kind, body.text)

    @router.patch("/recipients/{rid}/memories/{mid}")
    def patch_memory(rid: str, mid: str, body: MemoryPatch, ctx: dict = Depends(csrf_ctx)):
        return A().update_memory(ctx["user_id"], rid, mid, body.kind, body.text)

    @router.delete("/recipients/{rid}/memories/{mid}", status_code=204)
    def delete_memory(rid: str, mid: str, ctx: dict = Depends(csrf_ctx)):
        A().delete_memory(ctx["user_id"], rid, mid)

    @router.delete("/recipients/{rid}/memories")
    def clear_memories(rid: str, ctx: dict = Depends(csrf_ctx)):
        return {"deleted": A().clear_memories(ctx["user_id"], rid)}

    from . import gifting_routes
    gifting_routes.add_routes(router, A, user_ctx, csrf_ctx)
    from . import occasion_routes
    occasion_routes.add_routes(router, A, user_ctx, csrf_ctx)

    # ----------------------------------------------------------------------------------------------- admin (users only; never content)
    @router.get("/admin/users")
    def admin_users(limit: int = 50, offset: int = 0, ctx: dict = Depends(admin_ctx)):
        return A().admin_list_users(max(1, min(limit, 200)), max(0, offset))

    @router.post("/admin/users/{uid}/disable", status_code=204)
    def admin_disable(uid: str, ctx: dict = Depends(admin_ctx)):
        A().admin_set_disabled(ctx["user_id"], uid, True)

    @router.post("/admin/users/{uid}/enable", status_code=204)
    def admin_enable(uid: str, ctx: dict = Depends(admin_ctx)):
        A().admin_set_disabled(ctx["user_id"], uid, False)

    return router


__all__ = ["make_router", "AccountError", "CONSENT_KINDS", "MEMORY_KINDS"]
