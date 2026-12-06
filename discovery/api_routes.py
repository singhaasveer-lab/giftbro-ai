"""FastAPI routes for conversational discovery (mounted by api.py).

Auth (API key), rate limiting and security headers come from api.py. Conversations are addressed by an
unguessable capability id; unknown or expired ids return 404 (never revealing whether an id existed).
"""
from __future__ import annotations

import logging
from typing import Annotated, Any, Callable, Literal, NamedTuple, Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from pydantic import BaseModel, Field, model_validator

from accounts import hooks as account_hooks
from accounts.errors import AccountError, csrf_failed, unauthenticated

from ratelimit import Identity, ai_scope, get_budget, get_config, get_service, identity_from
from ratelimit.ai_budget import GLOBAL_DAY, SESSION_DAY
from ratelimit.errors import daily_limit, rate_limited, unavailable
from security import clean_text

from . import bundler as bundler_mod
from . import history as history_mod
from . import memory as memory_mod
from . import studio as studio_mod
from .schemas import PlanSummary, Requirement
from . import profile as profile_mod
from .conversation import store
from .llm import llm_enabled
from .providers import integration_available, provider_statuses
from .service import DiscoveryService

logger = logging.getLogger("giftbro.discovery")
service = DiscoveryService()

AUTH_HEADER = "x-giftbro-auth"  # the login token, forwarded by the Next.js server only (a browser cannot send it)
CSRF_HEADER = "x-csrf-token"


class Viewer(NamedTuple):
    """Who is asking. `account` is the VERIFIED signed-in account (never a client-supplied id), or None."""
    ident: Identity
    account: Optional[dict]

    @property
    def account_id(self) -> Optional[str]:
        return self.account["user_id"] if self.account else None


def _erase_profile_conversations(user_id: str, recipient_id: Optional[str], memory_only: bool, owner: Optional[str]) -> None:
    """Registered with the account system (accounts.hooks): sign-out, consent withdrawal, memory switched off, a deleted recipient or a
    deleted account forget the conversations that were built from the saved profile."""
    store.erase_for(user_id, recipient_id, memory_only, owner)


account_hooks.register(_erase_profile_conversations)


class MemorySaveIn(BaseModel):
    """Approval of ONE preference. Only what to remember: never an account or recipient id (the recipient is the one chosen for the
    conversation, the account is the verified login). Unknown fields are refused."""
    model_config = {"extra": "forbid"}
    kind: Literal["likes", "dislikes", "style", "owns"]  # "allergy" and "note" can never be learned from a conversation
    text: str = Field(min_length=1, max_length=200)
    candidate_id: Optional[str] = Field(default=None, pattern=r"^[a-f0-9]{12}$")  # the proposal this approves (so it is not offered again)


class _Tool(BaseModel):
    model_config = {"extra": "forbid"}

    @model_validator(mode="after")
    def _tidy(self):
        for name in ("interests", "styles", "exclusions", "details"):
            if hasattr(self, name):
                setattr(self, name, [t for t in (clean_text(x, 80) for x in getattr(self, name)) if t][:12])
        for name in ("occasion", "relationship", "name", "sender"):
            if getattr(self, name, None) is not None:
                setattr(self, name, clean_text(getattr(self, name), 60) or None)
        return self


class BundleBuildIn(_Tool):
    budget: int = Field(ge=50, le=1_000_000)  # whole rupees for the whole bundle
    size: int = Field(default=3, ge=1, le=6)
    occasion: Optional[str] = Field(default=None, max_length=60)
    relationship: Optional[str] = Field(default=None, max_length=60)
    interests: list[str] = Field(default_factory=list, max_length=12)
    styles: list[str] = Field(default_factory=list, max_length=12)
    exclusions: list[str] = Field(default_factory=list, max_length=12)
    recipient_id: Optional[str] = Field(default=None, max_length=64)
    use_wishlist: bool = True
    variant: int = Field(default=0, ge=0, le=50)


class BundleItemIn(BaseModel):
    model_config = {"extra": "ignore"}
    title: str = Field(min_length=1, max_length=120)
    category: Optional[str] = Field(default=None, max_length=60)
    allocation_minor: int = Field(default=0, ge=0, le=100_000_000)


class BundleReplaceIn(BundleBuildIn):
    current: list[BundleItemIn] = Field(min_length=1, max_length=12)
    index: int = Field(ge=0, le=11)
    step: int = Field(default=1, ge=0, le=100)


class BundleFromChatIn(_Tool):
    budget: Optional[int] = Field(default=None, ge=50, le=1_000_000)
    size: int = Field(default=3, ge=1, le=6)
    variant: int = Field(default=0, ge=0, le=50)


class StudioConceptIn(_Tool):
    theme: str = Field(default="gift_box", max_length=20)
    budget: int = Field(ge=50, le=1_000_000)
    name: Optional[str] = Field(default=None, max_length=60)
    relationship: Optional[str] = Field(default=None, max_length=60)
    occasion: Optional[str] = Field(default=None, max_length=60)
    interests: list[str] = Field(default_factory=list, max_length=12)
    exclusions: list[str] = Field(default_factory=list, max_length=12)
    details: list[str] = Field(default_factory=list, max_length=6)
    recipient_id: Optional[str] = Field(default=None, max_length=64)
    variant: int = Field(default=0, ge=0, le=50)


class StudioMessageIn(_Tool):
    kind: str = Field(max_length=20)
    tone: str = Field(default="warm", max_length=20)
    name: Optional[str] = Field(default=None, max_length=60)
    sender: Optional[str] = Field(default=None, max_length=60)
    relationship: Optional[str] = Field(default=None, max_length=60)
    occasion: Optional[str] = Field(default=None, max_length=60)
    details: list[str] = Field(default_factory=list, max_length=6)
    recipient_id: Optional[str] = Field(default=None, max_length=64)
    variant: int = Field(default=0, ge=0, le=50)


class OccasionPlanIn(BaseModel):
    model_config = {"extra": "forbid"}
    occasion_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    budget: Optional[int] = Field(default=None, ge=100, le=10_000_000)  # whole rupees
    use_profile: bool = False  # the person's explicit choice: saved preferences are used only when they ask
    today: Optional[str] = Field(default=None, max_length=10)


class IdeaRefIn(BaseModel):
    model_config = {"extra": "forbid"}
    idea_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


class SaveIdeaIn(IdeaRefIn):
    recipient_id: Optional[str] = Field(default=None, max_length=64)
    priority: Literal["low", "medium", "high"] = "medium"
    note: Optional[str] = Field(default=None, max_length=500)


class MemoryDismissIn(BaseModel):
    model_config = {"extra": "forbid"}
    candidate_id: Optional[str] = Field(default=None, pattern=r"^[a-f0-9]{12}$")
    dismiss_all: bool = False

    @model_validator(mode="after")
    def _one(self):
        if self.dismiss_all == bool(self.candidate_id):
            raise ValueError("give either candidate_id or dismiss_all")
        return self


class ProfileSelectIn(BaseModel):
    """The ONLY thing a client sends to choose a profile: which of ITS OWN recipients. The account comes from the verified login."""
    model_config = {"extra": "forbid"}
    recipient_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")


class MessageIn(BaseModel):
    model_config = {"extra": "forbid"}
    message: str = Field(min_length=1, max_length=1000)


class StartIn(BaseModel):
    model_config = {"extra": "forbid"}
    message: Optional[str] = Field(default=None, max_length=1000)


class ActionIn(BaseModel):
    model_config = {"extra": "forbid"}
    action: Literal["skip", "search", "alternatives", "reset", "compare", "set_budget", "dismiss_idea"]
    product_ids: list[str] = Field(default_factory=list, max_length=4)
    max: Optional[int] = Field(default=None, ge=100, le=10_000_000)
    idea_id: Optional[str] = Field(default=None, pattern=r"^[a-f0-9]{12}$")  # only for dismiss_idea

    @model_validator(mode="after")
    def _idea_needs_id(self):
        if self.action == "dismiss_idea" and not self.idea_id:
            raise ValueError("idea_id is required for dismiss_idea")
        return self


class RequirementPatch(BaseModel):
    """Direct edit of preferences. Only these fields; lists are replaced as given."""
    model_config = {"extra": "forbid"}
    relationship: Optional[str] = Field(default=None, max_length=60)
    occasion: Optional[str] = Field(default=None, max_length=60)
    interests: Optional[list[str]] = Field(default=None, max_length=12)
    personality: Optional[list[str]] = Field(default=None, max_length=8)
    budget_min: Optional[int] = Field(default=None, ge=0, le=10_000_000)
    budget_max: Optional[int] = Field(default=None, ge=0, le=10_000_000)
    excluded_categories: Optional[list[str]] = Field(default=None, max_length=15)
    excluded_brands: Optional[list[str]] = Field(default=None, max_length=10)
    excluded_products: Optional[list[str]] = Field(default=None, max_length=30)
    gift_style: Optional[list[str]] = Field(default=None, max_length=8)
    only_retailers: Optional[list[str]] = Field(default=None, max_length=8)
    novelty: Optional[Literal["usual", "unusual"]] = None
    price_preference: Optional[Literal["any", "affordable", "premium"]] = None
    delivery_location: Optional[str] = Field(default=None, max_length=80)

    @model_validator(mode="after")
    def _range(self):
        if self.budget_min is not None and self.budget_max is not None and self.budget_min > self.budget_max:
            raise ValueError("budget_min must not exceed budget_max")
        return self


# The format of a conversation id (secrets.token_urlsafe(32) is 43 of these characters). Checked on every conversation route, so a
# malformed id is refused with 422 before any lookup. The Next.js proxy applies the same rule.
CONVERSATION_ID = r"^[A-Za-z0-9_-]{20,64}$"
Cid = Annotated[str, Path(pattern=CONVERSATION_ID)]
RESUME_MESSAGE_CAP = 200  # a resumed page gets at most the most recent messages
NOT_FOUND = "Conversation not found or expired."

AI_UNAVAILABLE_NOTICE = "AI assistance was unavailable for part of this answer, so basic matching was used."
# Actions that can reach the AI (requirement extraction or search planning); the others never call it.
_AI_ACTIONS = {"search", "alternatives", "set_budget"}


def make_router(auth: Callable) -> APIRouter:
    """Rate limits and the AI budget come from the `ratelimit` package (configured from environment variables)."""
    router = APIRouter(prefix="/discover", tags=["discovery"], dependencies=[Depends(auth)])

    def guard(request: Request) -> Identity:
        """Per-IP and per-session limits for EVERY discovery route, plus the new-conversation and new-session limits."""
        ident = identity_from(request.headers, request.client.host if request.client else None, get_config())
        new_conv = request.method == "POST" and request.url.path.rstrip("/") == "/discover/conversations"
        get_service().enforce(ident, new_conversation=new_conv)
        return ident

    def preflight(ident: Identity) -> None:
        """Before a turn that may use the AI: refuse up front (nothing is changed) if no attempt would be allowed."""
        if not llm_enabled():
            return
        d = get_budget().check(ident.session_key)
        if d.allowed:
            return
        if d.reason == GLOBAL_DAY:
            raise unavailable(d.retry_after)  # HTTP 503: service-wide budget
        if d.reason == SESSION_DAY:
            raise daily_limit(d.retry_after, get_budget().next_reset_iso())  # HTTP 429: this session's daily allowance, with the exact reset instant
        raise rate_limited(d.retry_after)  # HTTP 429: this session's per-minute AI allowance

    def repeat_notes(state, ideas) -> None:
        """Mark ideas that resemble a gift this account recorded for the chosen recipient. Only for a conversation bound to an account AND a
        recipient; read fresh from the account database (never kept, never sent to a model); any failure just means no notes."""
        if not ideas:
            return
        if state.account_id is None or state.profile is None:
            for i in ideas:
                i.repeat = None
            return
        try:
            from accounts import get_accounts, gifting
            hist = gifting.history_for_discovery(get_accounts(), state.account_id, state.profile.recipient_id)
        except Exception:
            hist = []
        history_mod.annotate(ideas, hist, state.profile.label, state.repeat_ignored)

    def run(ident: Identity, state, **kw):
        """Run one turn inside an AI-budget scope; a mid-turn refusal degrades that turn to basic matching, visibly."""
        with ai_scope(ident.session_key) as scope:
            res = service.handle(state, **kw)
        if scope.denied is not None and AI_UNAVAILABLE_NOTICE not in res.notices:
            res.notices.append(AI_UNAVAILABLE_NOTICE)
        repeat_notes(state, res.ideas)
        return res

    def viewer(request: Request, ident: Identity = Depends(guard)) -> Viewer:
        """Who is asking: the anonymous session, and (only if a login token is presented and valid) the signed-in account.

        The account is ALWAYS established here, by verifying the login token the Next.js server forwards in `X-GiftBro-Auth` against
        the account database. A user id supplied in a body, query or header is never read. No token means signed out, and the
        accounts database is not even opened (so anonymous discovery is unchanged)."""
        token = request.headers.get(AUTH_HEADER)
        ctx = None
        if token:
            try:
                from accounts import get_accounts
                ctx = get_accounts().authenticate(token)
            except Exception:
                logger.exception("account check failed")  # nothing about the caller is logged; the request proceeds as signed out
        return Viewer(ident, ctx)

    def require_account(v: Viewer) -> dict:
        if v.account is None:
            raise unauthenticated()
        return v.account

    def require_csrf(request: Request, account: dict) -> None:
        """State-changing, account-authenticated calls need the per-session CSRF token (the same rule as every account route)."""
        from accounts import get_accounts
        if not get_accounts().check_csrf(account["token_hash"], request.headers.get(CSRF_HEADER)):
            raise csrf_failed()

    def get_state(cid: str, v: Viewer, touch: bool = True):
        """The caller's own live conversation. Unknown, expired and someone-else's all give the same 404, so a conversation id
        cannot be probed, and a refused lookup never refreshes the expiry of a conversation that is not the caller's.

        "Someone else's" means a different anonymous session, OR a conversation built from a saved profile asked for by a different
        account or by nobody signed in (after sign-out, or after switching accounts in the same browser)."""
        state = store.get(cid, owner=v.ident.session_key, touch=touch, account_id=v.account_id)
        if state is None:
            raise HTTPException(status_code=404, detail=NOT_FOUND)
        return state

    def dump(result) -> dict[str, Any]:
        return result.model_dump(mode="json")

    @router.get("/providers")
    def providers(_: Identity = Depends(guard)):
        return {"integration_available": integration_available(),
                "providers": [p.model_dump(mode="json") for p in provider_statuses()]}

    # ------------------------------------------------------------------------------------------ recipient intelligence
    @router.post("/profile/preview")
    def profile_preview(body: ProfileSelectIn, v: Viewer = Depends(viewer)):
        """Show what a saved recipient profile WOULD contribute, before anything is applied. Needs a signed-in account; the recipient
        is looked up for THAT account only (someone else's recipient is a 404, like a missing one). Read-only: no conversation is
        touched and nothing is recorded."""
        account = require_account(v)
        from accounts import get_accounts
        raw = get_accounts().discovery_profile(account["user_id"], body.recipient_id)
        return {"profile": profile_mod.prepare(raw).summary.model_dump(mode="json")}

    @router.post("/conversations/{cid}/profile")
    def profile_apply(cid: Cid, body: ProfileSelectIn, request: Request, v: Viewer = Depends(viewer)):
        """Use a saved recipient profile in this conversation. The person must have chosen it explicitly (this call is that choice);
        the account and the recipient's ownership are verified here, memory is read only with both consents, and the conversation
        becomes reachable only by this account from this browser session."""
        account = require_account(v)
        require_csrf(request, account)
        state = get_state(cid, v)
        from accounts import get_accounts
        raw = get_accounts().discovery_profile(account["user_id"], body.recipient_id, record_use=True)
        ctx = profile_mod.prepare(raw)
        try:
            return dump(run(v.ident, state, action="apply_profile", payload={"profile": ctx, "account_id": account["user_id"]}))
        except Exception:
            logger.exception("profile apply failed")
            raise HTTPException(status_code=500, detail="Internal server error.") from None

    @router.delete("/conversations/{cid}/profile")
    def profile_remove(cid: Cid, request: Request, v: Viewer = Depends(viewer)):
        """Take the chosen profile out of this conversation and carry on manually."""
        account = require_account(v)
        require_csrf(request, account)
        state = get_state(cid, v)
        try:
            return dump(run(v.ident, state, action="remove_profile"))
        except Exception:
            logger.exception("profile removal failed")
            raise HTTPException(status_code=500, detail="Internal server error.") from None

    @router.post("/conversations/{cid}/occasion")
    def plan_occasion(cid: Cid, body: OccasionPlanIn, request: Request, v: Viewer = Depends(viewer)):
        """Start planning one of the account's own calendar occasions in this conversation: pre-fills the occasion (and the budget and saved
        profile only if chosen). It never searches. From now on the conversation belongs to this account and never reaches a model."""
        account = require_account(v)
        require_csrf(request, account)
        state = get_state(cid, v)
        from accounts import get_accounts, occasions
        acc = get_accounts()
        o = occasions.get_occasion(acc, account["user_id"], body.occasion_id, occasions.resolve_today(body.today))
        ctx = None
        if body.use_profile:
            if not o["recipient_id"]:
                raise AccountError(422, "no_recipient", "This occasion has no recipient whose profile could be used.")
            ctx = profile_mod.prepare(acc.discovery_profile(account["user_id"], o["recipient_id"], record_use=True))
        plan = PlanSummary(occasion_id=o["id"], title=o["title"], date=o["next_date"], recipient_id=o["recipient_id"], recipient_name=o["recipient_name"])
        word = o["kind"] if o["kind"] in ("birthday", "anniversary") else o["title"][:60]
        try:
            return dump(run(v.ident, state, action="plan_occasion",
                            payload={"plan": plan, "occasion": word, "budget": body.budget, "profile": ctx, "account_id": account["user_id"]}))
        except Exception:
            logger.exception("occasion planning failed")
            raise HTTPException(status_code=500, detail="Internal server error.") from None

    # ------------------------------------------------------------------------------------------ preference learning
    @router.get("/conversations/{cid}/memory")
    def memory_candidates(cid: Cid, v: Viewer = Depends(viewer)):
        """Preferences this conversation could teach GiftBro about the chosen recipient, for the person to review. Read-only and never
        activity (it does not extend the conversation). Only the owning account, from the owning browser session, with a recipient chosen.
        Memory off (either consent) means no proposals at all, only the reason."""
        account = require_account(v)
        state = get_state(cid, v, touch=False)
        if state.profile is None:
            return {"available": False, "reason": "no_profile"}
        from accounts import get_accounts
        return memory_mod.payload(state, get_accounts().discovery_profile(account["user_id"], state.profile.recipient_id))

    @router.post("/conversations/{cid}/memory")
    def memory_save(cid: Cid, body: MemorySaveIn, request: Request, v: Viewer = Depends(viewer)):
        """APPROVE one preference (as proposed, edited, or written by the person). The recipient is NOT a parameter: it is the one chosen
        for this conversation, owned by the verified account. Needs the CSRF token, and BOTH memory consents are enforced inside the
        account service (never trusted from the page). A duplicate or a contradiction is refused, and nothing already saved is changed."""
        account = require_account(v)
        require_csrf(request, account)
        state = get_state(cid, v)
        if state.profile is None:
            raise AccountError(409, "no_profile", "Choose one of your saved recipients first.")
        try:
            text = memory_mod.normalize_for_save(body.kind, body.text)
        except ValueError as e:
            code, detail = e.args
            raise AccountError(422, code, detail) from None
        from accounts import get_accounts
        accounts_service = get_accounts()
        saved = accounts_service.add_memory(account["user_id"], state.profile.recipient_id, body.kind, text, None, learned=True)
        raw = accounts_service.discovery_profile(account["user_id"], state.profile.recipient_id)
        state.profile = profile_mod.refresh(state.profile, raw)  # the profile card now lists it, honestly, as saved
        if body.candidate_id:
            state.memory_dismissed.add(body.candidate_id)
        summary = DiscoveryService._profile_summary(state)
        if state.last_turn is not None:
            state.last_turn.profile = summary
        return {"saved": {"kind": saved["kind"], "text": saved["text"]}, "review": memory_mod.payload(state, raw),
                "profile": summary.model_dump(mode="json")}

    @router.post("/conversations/{cid}/memory/dismiss")
    def memory_dismiss(cid: Cid, body: MemoryDismissIn, request: Request, v: Viewer = Depends(viewer)):
        """"Not this one" for a proposal, or "Not now" for the whole section. Nothing is saved; the proposal is not offered again."""
        account = require_account(v)
        require_csrf(request, account)
        state = get_state(cid, v)
        if state.profile is None:
            raise AccountError(409, "no_profile", "Choose one of your saved recipients first.")
        if body.dismiss_all:
            state.memory_section_dismissed = True
        elif body.candidate_id:
            state.memory_dismissed.add(body.candidate_id)
        from accounts import get_accounts
        return memory_mod.payload(state, get_accounts().discovery_profile(account["user_id"], state.profile.recipient_id))

    # ------------------------------------------------------------------------------------------ gift history + wishlist, from the chat
    @router.post("/conversations/{cid}/repeat-ack")
    def repeat_ack(cid: Cid, body: IdeaRefIn, request: Request, v: Viewer = Depends(viewer)):
        """"That similar gift is fine": hide the repeat note for this idea in this conversation. The idea itself was never removed."""
        account = require_account(v)
        require_csrf(request, account)
        state = get_state(cid, v)
        state.repeat_ignored.add(body.idea_id)
        if state.last_turn is not None:
            repeat_notes(state, state.last_turn.ideas)
            return dump(state.last_turn)
        return {}

    @router.post("/conversations/{cid}/wishlist", status_code=201)
    def save_idea(cid: Cid, body: SaveIdeaIn, request: Request, v: Viewer = Depends(viewer)):
        """Save one of THIS conversation's ideas to the wishlist. The idea's title and reasons are taken from the server's own copy of
        the conversation (never from the request), so a client cannot save text that GiftBro did not suggest. The recipient is the
        one chosen for the conversation unless another of the account's own recipients is named (ownership is verified)."""
        account = require_account(v)
        require_csrf(request, account)
        state = get_state(cid, v)
        idea = next((i for i in (state.last_turn.ideas if state.last_turn else []) if i.id == body.idea_id), None)
        if idea is None:
            raise HTTPException(status_code=404, detail="That idea isn't on the list any more.")
        req = state.requirement
        rid = body.recipient_id or (state.profile.recipient_id if state.profile else None)
        bits = [b for b in (req.occasion, req.relationship) if b]
        from accounts import get_accounts, gifting
        item = gifting.add_wishlist(get_accounts(), account["user_id"], {
            "item_type": "idea", "title": idea.title, "recipient_id": rid, "occasion": req.occasion, "priority": body.priority, "note": body.note,
            "source_label": ("Suggested for " + " · ".join(bits)) if bits else "Suggested in a GiftBro chat",
            "payload": {"reasons": idea.reasons[:6]}}, origin=state.profile.recipient_id if state.profile is not None else None)
        return item

    # ------------------------------------------------------------------------------------------ Gift Bundler and Gift Studio
    def recipient_context(v: Viewer, request: Request, rid: Optional[str], req: Requirement):
        """(label, merged requirement, ctx, raw profile) for a recipient of THIS signed-in account, else (None, req, None, None). Ownership and both
        memory consents are enforced by the account service; nothing here is ever sent to a model (there is none on these routes)."""
        if not rid:
            return None, req, None, None
        account = require_account(v)
        require_csrf(request, account)
        from accounts import get_accounts
        raw = get_accounts().discovery_profile(account["user_id"], rid, record_use=True)
        ctx = profile_mod.prepare(raw)
        return ctx.label, profile_mod.apply_to_requirement(req, ctx), ctx, raw

    def bundle_spec(body: BundleBuildIn, v: Viewer, request: Request) -> bundler_mod.Spec:
        req = Requirement(relationship=body.relationship, occasion=body.occasion, interests=body.interests, gift_style=body.styles,
                          excluded_categories=body.exclusions)
        label, req, ctx, _raw = recipient_context(v, request, body.recipient_id, req)
        spec = bundler_mod.Spec(budget=body.budget, size=body.size, occasion=req.occasion, relationship=req.relationship, label=label, interests=req.interests,
                                styles=req.gift_style, excluded=req.excluded_categories, excluded_titles=req.excluded_products, variant=body.variant,
                                recipient_id=body.recipient_id if ctx is not None else None)
        if ctx is not None:
            from accounts import get_accounts, gifting
            uid = v.account_id
            spec.owned = list(ctx.summary.already_owns)
            spec.history = gifting.history_for_discovery(get_accounts(), uid, body.recipient_id)
            if body.use_wishlist:
                spec.wishlist = gifting.list_wishlist(get_accounts(), uid, recipient_id=body.recipient_id, status="saved")
        return spec

    def bundle_response(b: dict, spec) -> dict:
        from accounts import gifting
        b["totals"] = gifting.bundle_totals(b["items"], b["budget_minor"]) if b["items"] else None
        b["recipient_label"] = spec.label
        # What this bundle was built from, so the page can ask for a replacement or another bundle with the same inputs (the saved recipient's
        # exclusions are included, so they keep applying).
        b["spec"] = {"budget": spec.budget, "size": b["size"] or spec.size, "occasion": spec.occasion, "relationship": spec.relationship,
                     "interests": spec.interests[:12], "styles": spec.styles[:12], "exclusions": spec.excluded[:12], "recipient_id": spec.recipient_id}
        return b

    @router.post("/bundler/build")
    def bundler_build(body: BundleBuildIn, request: Request, v: Viewer = Depends(viewer)):
        """Build a bundle of complementary gift IDEAS for one budget. Anonymous callers supply the details themselves; a signed-in caller may
        name one of their own recipients, which adds that recipient's approved profile, saved exclusions, gift history and wishlist (all read
        and ownership-checked on the server). Allocations are suggested shares of the budget, never prices."""
        spec = bundle_spec(body, v, request)
        try:
            return bundle_response(bundler_mod.build(spec), spec)
        except ValueError:
            raise HTTPException(status_code=422, detail="Set a budget of at least ₹50.") from None

    @router.post("/bundler/replace")
    def bundler_replace(body: BundleReplaceIn, request: Request, v: Viewer = Depends(viewer)):
        """A different gift for one place in a bundle, keeping that place's suggested amount."""
        spec = bundle_spec(body, v, request)
        current = [c.model_dump() for c in body.current]
        spec.size = len(current)
        try:
            item = bundler_mod.replace(spec, current, body.index, body.step)
        except ValueError as e:
            raise HTTPException(status_code=422, detail="There is no other suitable idea to swap in." if str(e) == "no_alternative" else "Unknown place in the bundle.") from None
        return {"item": item}

    @router.post("/studio/concept")
    def studio_concept(body: StudioConceptIn, request: Request, v: Viewer = Depends(viewer)):
        """A personal gift concept (an idea you make or arrange yourself, not a product). Uses only what the caller typed and, for a signed-in
        caller who names one of their own recipients, that recipient's approved profile."""
        req = Requirement(relationship=body.relationship, occasion=body.occasion, interests=body.interests, excluded_categories=body.exclusions)
        label, req, ctx, raw = recipient_context(v, request, body.recipient_id, req)
        memories = [m["text"] for m in (raw or {}).get("memories", []) if m["kind"] in ("likes", "style", "owns")][:4]
        brief = studio_mod.Brief(theme=body.theme, budget=body.budget, label=label or body.name, relationship=req.relationship, occasion=req.occasion,
                                 interests=req.interests[:4], details=body.details, memories=memories, excluded=req.excluded_categories, variant=body.variant)
        try:
            out = studio_mod.concept(brief)
        except ValueError as e:
            raise HTTPException(status_code=422, detail="Choose a budget of at least ₹50." if str(e) == "budget_too_small" else "Unknown theme.") from None
        if ctx is not None:
            from accounts import get_accounts, gifting
            note = history_mod.note_for(out["title"], gifting.history_for_discovery(get_accounts(), v.account_id, body.recipient_id), label or "")
            out["repeat"] = note.model_dump(mode="json") if note else None
        out["recipient_label"] = label or body.name
        return out

    @router.post("/studio/message")
    def studio_message(body: StudioMessageIn, request: Request, v: Viewer = Depends(viewer)):
        """A draft message to edit. Uses only the names and details the caller typed (and a chosen recipient's name); never invents a memory."""
        label = body.name
        if body.recipient_id:
            account = require_account(v)
            require_csrf(request, account)
            from accounts import get_accounts
            label = get_accounts().discovery_profile(account["user_id"], body.recipient_id)["name"]
        try:
            return studio_mod.message(body.kind, label=label, relationship=body.relationship, occasion=body.occasion, sender=body.sender,
                                      details=body.details, tone=body.tone, variant=body.variant)
        except ValueError:
            raise HTTPException(status_code=422, detail="Unknown message type or tone.") from None

    @router.post("/conversations/{cid}/bundle")
    def bundle_from_chat(cid: Cid, body: BundleFromChatIn, request: Request, v: Viewer = Depends(viewer)):
        """Turn this conversation's brief into a bundle: same occasion, interests, exclusions and (if a recipient was chosen) profile."""
        state = get_state(cid, v, touch=False)
        req = state.requirement
        budget = body.budget or req.budget_max or 2000
        rid = state.profile.recipient_id if (state.profile is not None and v.account_id == state.account_id) else None
        spec = bundle_spec(BundleBuildIn(budget=max(budget, 50), size=body.size, occasion=req.occasion, relationship=req.relationship,
                                         interests=req.interests[:12], styles=req.gift_style[:8], exclusions=req.excluded_categories[:15],
                                         recipient_id=rid, variant=body.variant), v, request)
        spec.excluded_titles = list(dict.fromkeys(spec.excluded_titles + list(req.excluded_products)))[:30]
        out = bundle_response(bundler_mod.build(spec), spec)
        out["budget_defaulted"] = not (body.budget or req.budget_max)
        return out

    @router.post("/conversations")
    def start(body: StartIn, v: Viewer = Depends(viewer)):
        ident = v.ident
        has_message = bool(body.message and body.message.strip())
        if has_message:
            preflight(ident)
        state = store.create(owner=ident.session_key)
        try:
            if has_message:
                return dump(run(ident, state, message=clean_text(body.message, 1000)))
            return dump(run(ident, state, action="reset"))
        except Exception:
            logger.exception("start failed")
            raise HTTPException(status_code=500, detail="Internal server error.") from None

    @router.post("/conversations/{cid}/messages")
    def message(cid: Cid, body: MessageIn, v: Viewer = Depends(viewer)):
        ident = v.ident
        state = get_state(cid, v)
        preflight(ident)
        text = clean_text(body.message, 1000)
        if not text:
            raise HTTPException(status_code=422, detail="Message must not be blank.")
        try:
            return dump(run(ident, state, message=text))
        except Exception:
            logger.exception("turn failed")
            raise HTTPException(status_code=500, detail="Internal server error.") from None

    @router.post("/conversations/{cid}/actions")
    def act(cid: Cid, body: ActionIn, v: Viewer = Depends(viewer)):
        ident = v.ident
        state = get_state(cid, v)
        if body.action in _AI_ACTIONS:
            preflight(ident)
        payload = {"product_ids": body.product_ids, "max": body.max, "idea_id": body.idea_id}
        try:
            return dump(run(ident, state, action=body.action, payload=payload))
        except Exception:
            logger.exception("action failed")
            raise HTTPException(status_code=500, detail="Internal server error.") from None

    @router.patch("/conversations/{cid}/requirement")
    def patch_requirement(cid: Cid, body: RequirementPatch, v: Viewer = Depends(viewer)):
        ident = v.ident
        state = get_state(cid, v)
        preflight(ident)
        payload = body.model_dump(exclude_none=True)
        for k in ("interests", "personality", "excluded_categories", "excluded_brands", "excluded_products",
                  "gift_style", "only_retailers"):
            if k in payload:
                payload[k] = [clean_text(x, 60) for x in payload[k] if clean_text(x, 60)]
        try:
            return dump(run(ident, state, action="set_requirement", payload=payload))
        except Exception:
            logger.exception("requirement edit failed")
            raise HTTPException(status_code=500, detail="Internal server error.") from None

    @router.get("/conversations/{cid}")
    def get(cid: Cid, v: Viewer = Depends(viewer)):
        """Resume a conversation after a page refresh or a return visit.

        Read-only: it does NOT refresh the two-hour expiry (only a message or an action does), so refreshing a page can never keep a
        conversation alive. It returns exactly what the chat page needs to draw itself again, and nothing internal: the chat
        messages, the requirement, and the last turn (question, brief, products, ideas, providers, notices) as it was last sent.
        Ideas the user dismissed are already absent from that turn, and stay dismissed on the server.
        """
        state = get_state(cid, v, touch=False)
        if state.last_turn is not None:
            repeat_notes(state, state.last_turn.ideas)
        return {"conversation_id": state.id, "requirement": state.requirement.model_dump(mode="json"),
                "messages": [{"role": m.role, "text": m.text} for m in state.messages[-RESUME_MESSAGE_CAP:]],
                "recommendations": [r.model_dump(mode="json") for r in state.last_recs],
                "turn": state.last_turn.model_dump(mode="json") if state.last_turn is not None else None,
                "integration_available": integration_available()}

    @router.delete("/conversations/{cid}")
    def delete(cid: Cid, v: Viewer = Depends(viewer)):
        if not store.delete(cid, owner=v.ident.session_key, account_id=v.account_id):
            raise HTTPException(status_code=404, detail=NOT_FOUND)
        return {"deleted": True}

    return router
