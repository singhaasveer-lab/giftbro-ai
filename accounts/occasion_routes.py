"""HTTP routes for the gift calendar. Registered by `routes.make_router`, so they share its API key, rate limit, session authentication and CSRF
check. The user id always comes from the verified session. `today` is the person's own calendar date (see occasions.resolve_today)."""
from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from . import occasions

Kind = Literal["birthday", "anniversary", "festival", "milestone", "custom"]


class _Strict(BaseModel):
    model_config = {"extra": "forbid"}


class OccasionIn(_Strict):
    source: Literal["manual", "recipient_birthday"] = "manual"
    title: Optional[str] = Field(default=None, max_length=80)
    kind: Optional[Kind] = None
    recipient_id: Optional[str] = Field(default=None, max_length=64)
    date: Optional[str] = Field(default=None, max_length=10)
    recurring: bool = True
    note: Optional[str] = Field(default=None, max_length=500)
    remind_days: list[int] = Field(default_factory=list, max_length=5)
    active: bool = True


class OccasionPatch(_Strict):
    title: Optional[str] = Field(default=None, max_length=80)
    kind: Optional[Kind] = None
    recipient_id: Optional[str] = Field(default=None, max_length=64)
    date: Optional[str] = Field(default=None, max_length=10)
    recurring: Optional[bool] = None
    note: Optional[str] = Field(default=None, max_length=500)
    remind_days: Optional[list[int]] = Field(default=None, max_length=5)
    active: Optional[bool] = None


class ReminderIn(_Strict):
    action: Literal["handled", "unhandled", "dismiss", "snooze"]
    occurrence_date: str = Field(min_length=10, max_length=10)
    days: Optional[int] = Field(default=None, ge=1, le=30)


def add_routes(router: APIRouter, A, user_ctx, csrf_ctx) -> None:
    day = occasions.resolve_today

    @router.get("/occasions")
    def list_occasions(today: Optional[str] = None, ctx: dict = Depends(user_ctx)):
        return {"today": day(today).isoformat(), "occasions": occasions.list_occasions(A(), ctx["user_id"], day(today))}

    @router.post("/occasions", status_code=201)
    def add_occasion(body: OccasionIn, today: Optional[str] = None, ctx: dict = Depends(csrf_ctx)):
        return occasions.add_occasion(A(), ctx["user_id"], body.model_dump(), day(today))

    @router.get("/occasions/{oid}")
    def get_occasion(oid: str, today: Optional[str] = None, ctx: dict = Depends(user_ctx)):
        return occasions.get_occasion(A(), ctx["user_id"], oid, day(today))

    @router.patch("/occasions/{oid}")
    def patch_occasion(oid: str, body: OccasionPatch, today: Optional[str] = None, ctx: dict = Depends(csrf_ctx)):
        return occasions.update_occasion(A(), ctx["user_id"], oid, body.model_dump(exclude_unset=True), day(today))

    @router.delete("/occasions/{oid}", status_code=204)
    def delete_occasion(oid: str, ctx: dict = Depends(csrf_ctx)):
        occasions.delete_occasion(A(), ctx["user_id"], oid)

    @router.post("/occasions/{oid}/reminder")
    def reminder_action(oid: str, body: ReminderIn, today: Optional[str] = None, ctx: dict = Depends(csrf_ctx)):
        return occasions.act(A(), ctx["user_id"], oid, body.model_dump(exclude_none=True), day(today))

    @router.get("/reminders")
    def reminders(today: Optional[str] = None, ctx: dict = Depends(user_ctx)):
        return occasions.reminders(A(), ctx["user_id"], day(today))
