"""HTTP routes for gift history, the wishlist and saved bundles. Registered by `routes.make_router`, so they share its deny-by-default API key,
rate limit, session authentication and CSRF check. The user id always comes from the verified session, never from the request."""
from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from . import gifting

Status = Literal["considering", "planned", "purchased", "given"]
ItemType = Literal["idea", "manual", "concept", "bundle"]
Priority = Literal["low", "medium", "high"]


class _Strict(BaseModel):
    model_config = {"extra": "forbid"}


class GiftIn(_Strict):
    recipient_id: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=120)
    status: Status = "considering"
    category: Optional[str] = Field(default=None, max_length=60)
    occasion: Optional[str] = Field(default=None, max_length=60)
    event_date: Optional[str] = Field(default=None, max_length=10)
    note: Optional[str] = Field(default=None, max_length=500)
    amount_minor: Optional[int] = Field(default=None, ge=0)
    image_url: Optional[str] = Field(default=None, max_length=500)
    wishlist_item_id: Optional[str] = Field(default=None, max_length=64)


class GiftPatch(_Strict):
    title: Optional[str] = Field(default=None, min_length=1, max_length=120)
    status: Optional[Status] = None
    category: Optional[str] = Field(default=None, max_length=60)
    occasion: Optional[str] = Field(default=None, max_length=60)
    event_date: Optional[str] = Field(default=None, max_length=10)
    note: Optional[str] = Field(default=None, max_length=500)
    amount_minor: Optional[int] = Field(default=None, ge=0)
    image_url: Optional[str] = Field(default=None, max_length=500)
    wishlist_item_id: Optional[str] = Field(default=None, max_length=64)


class WishIn(_Strict):
    item_type: ItemType
    title: str = Field(min_length=1, max_length=160)
    description: Optional[str] = Field(default=None, max_length=1000)
    category: Optional[str] = Field(default=None, max_length=60)
    occasion: Optional[str] = Field(default=None, max_length=60)
    priority: Priority = "medium"
    note: Optional[str] = Field(default=None, max_length=500)
    recipient_id: Optional[str] = Field(default=None, max_length=64)
    source_label: Optional[str] = Field(default=None, max_length=160)
    payload: Optional[dict] = None


class WishPatch(_Strict):
    title: Optional[str] = Field(default=None, min_length=1, max_length=160)
    description: Optional[str] = Field(default=None, max_length=1000)
    category: Optional[str] = Field(default=None, max_length=60)
    occasion: Optional[str] = Field(default=None, max_length=60)
    priority: Optional[Priority] = None
    note: Optional[str] = Field(default=None, max_length=500)
    recipient_id: Optional[str] = Field(default=None, max_length=64)
    status: Optional[Literal["saved", "purchased"]] = None


class ToHistoryIn(_Strict):
    status: Status
    recipient_id: Optional[str] = Field(default=None, max_length=64)
    occasion: Optional[str] = Field(default=None, max_length=60)
    event_date: Optional[str] = Field(default=None, max_length=10)
    note: Optional[str] = Field(default=None, max_length=500)
    amount_minor: Optional[int] = Field(default=None, ge=0)


class BundleIn(_Strict):
    name: str = Field(min_length=1, max_length=80)
    budget_minor: int = Field(ge=0)
    occasion: Optional[str] = Field(default=None, max_length=60)
    recipient_id: Optional[str] = Field(default=None, max_length=64)
    items: list[dict] = Field(min_length=1, max_length=12)


class BundlePatch(_Strict):
    name: Optional[str] = Field(default=None, min_length=1, max_length=80)
    budget_minor: Optional[int] = Field(default=None, ge=0)
    occasion: Optional[str] = Field(default=None, max_length=60)
    recipient_id: Optional[str] = Field(default=None, max_length=64)
    items: Optional[list[dict]] = Field(default=None, min_length=1, max_length=12)


class DuplicateIn(_Strict):
    name: Optional[str] = Field(default=None, max_length=80)


def _set(body: BaseModel) -> dict:
    """Only the fields the client actually sent, so an omitted field is left alone and an explicit null clears it."""
    return body.model_dump(exclude_unset=True)


def add_routes(router: APIRouter, A, user_ctx, csrf_ctx) -> None:
    # --------------------------------------------------------------------------------------------- gift history
    @router.get("/gifts")
    def list_gifts(recipient_id: Optional[str] = None, status: Optional[str] = None, occasion: Optional[str] = None, q: Optional[str] = None,
                   ctx: dict = Depends(user_ctx)):
        return {"gifts": gifting.list_gifts(A(), ctx["user_id"], recipient_id, status=status, occasion=occasion, q=q)}

    @router.post("/gifts", status_code=201)
    def add_gift(body: GiftIn, ctx: dict = Depends(csrf_ctx)):
        d = _set(body)
        return gifting.add_gift(A(), ctx["user_id"], d.pop("recipient_id"), d)

    @router.patch("/gifts/{gid}")
    def patch_gift(gid: str, body: GiftPatch, ctx: dict = Depends(csrf_ctx)):
        return gifting.update_gift(A(), ctx["user_id"], gid, _set(body))

    @router.delete("/gifts/{gid}", status_code=204)
    def delete_gift(gid: str, ctx: dict = Depends(csrf_ctx)):
        gifting.delete_gift(A(), ctx["user_id"], gid)

    # --------------------------------------------------------------------------------------------- wishlist
    @router.get("/wishlist")
    def list_wishlist(recipient_id: Optional[str] = None, item_type: Optional[str] = None, occasion: Optional[str] = None, category: Optional[str] = None,
                      priority: Optional[str] = None, status: Optional[str] = None, q: Optional[str] = None, sort: str = "newest", ctx: dict = Depends(user_ctx)):
        return {"items": gifting.list_wishlist(A(), ctx["user_id"], recipient_id=recipient_id, item_type=item_type, occasion=occasion, category=category,
                                               priority=priority, status=status, q=q, sort=sort)}

    @router.post("/wishlist", status_code=201)
    def add_wishlist(body: WishIn, ctx: dict = Depends(csrf_ctx)):
        return gifting.add_wishlist(A(), ctx["user_id"], _set(body))

    @router.patch("/wishlist/{wid}")
    def patch_wishlist(wid: str, body: WishPatch, ctx: dict = Depends(csrf_ctx)):
        return gifting.update_wishlist(A(), ctx["user_id"], wid, _set(body))

    @router.delete("/wishlist/{wid}", status_code=204)
    def delete_wishlist(wid: str, ctx: dict = Depends(csrf_ctx)):
        gifting.delete_wishlist(A(), ctx["user_id"], wid)

    @router.post("/wishlist/{wid}/to-history", status_code=201)
    def to_history(wid: str, body: ToHistoryIn, ctx: dict = Depends(csrf_ctx)):
        return gifting.wishlist_to_history(A(), ctx["user_id"], wid, _set(body))

    # --------------------------------------------------------------------------------------------- bundles
    @router.get("/bundles")
    def list_bundles(ctx: dict = Depends(user_ctx)):
        return {"bundles": gifting.list_bundles(A(), ctx["user_id"])}

    @router.post("/bundles", status_code=201)
    def add_bundle(body: BundleIn, ctx: dict = Depends(csrf_ctx)):
        return gifting.add_bundle(A(), ctx["user_id"], recipient_id=body.recipient_id, name=body.name, occasion=body.occasion,
                                  budget_minor=body.budget_minor, items=body.items)

    @router.get("/bundles/{bid}")
    def get_bundle(bid: str, ctx: dict = Depends(user_ctx)):
        return gifting.get_bundle(A(), ctx["user_id"], bid)

    @router.patch("/bundles/{bid}")
    def patch_bundle(bid: str, body: BundlePatch, ctx: dict = Depends(csrf_ctx)):
        return gifting.update_bundle(A(), ctx["user_id"], bid, _set(body))

    @router.post("/bundles/{bid}/duplicate", status_code=201)
    def duplicate_bundle(bid: str, body: DuplicateIn, ctx: dict = Depends(csrf_ctx)):
        return gifting.duplicate_bundle(A(), ctx["user_id"], bid, body.name)

    @router.delete("/bundles/{bid}", status_code=204)
    def delete_bundle(bid: str, ctx: dict = Depends(csrf_ctx)):
        gifting.delete_bundle(A(), ctx["user_id"], bid)
