"""Conversational gift discovery orchestrator.

user message -> extract (deterministic, optionally Gemini) -> merge into the running requirement
-> ask the single most useful missing question OR search -> filter (hard constraints)
-> match/compare -> rank -> reply.

Never reads gifts.csv. Never invents products, prices, links or availability.
"""
from __future__ import annotations

import hashlib
import re
from typing import Callable, Optional

from . import llm as llm_mod
from . import profile as profile_mod
from . import replies
from . import requirements as R
from .conversation import ConversationState
from .filters import apply_hard_constraints
from .ideas import find_idea, suggest_ideas
from .matcher import Group, attach_similar, dedupe, group_exact
from .normalizer import NormListing, normalise
from .pricing import build_offers, compare, safe_image
from .product_discovery import discover
from .providers import RetailerProvider, get_providers, search_links
from .ranker import rank
from .schemas import Message, Product, ProviderStatus, Requirement, SearchBrief, TurnResult
from .search_planner import build_brief, plan_queries

DISCLAIMER = ("Prices and stock come from each retailer's data at the time shown and can change. "
              "Final price and availability are confirmed on the retailer's site.")  # only beside real product listings
IDEAS_NOTE = "These are gift ideas, not verified product listings. Prices and availability are determined by the stores you visit."
SEARCH_FIELDS = ("relationship", "occasion", "interests", "personality", "budget_min", "budget_max",
                 "excluded_categories", "excluded_brands", "excluded_products", "preferred_categories", "preferred_brands", "gift_style", "personalization",
                 "only_retailers", "novelty", "price_preference")

_ORDINALS = {"first": 0, "1st": 0, "1": 0, "second": 1, "2nd": 1, "2": 1, "third": 2, "3rd": 2, "3": 2,
             "fourth": 3, "4th": 3, "4": 3}


def product_id(group: Group) -> str:
    lead = group.lead
    basis = lead.gtin or f"{lead.brand}|{'-'.join(sorted(lead.core_tokens))}|{'-'.join(sorted(lead.spec))}"
    if not lead.gtin and not lead.brand:
        basis += f"|{lead.raw.provider}|{lead.raw.provider_item_id}"
    return hashlib.sha256(basis.encode()).hexdigest()[:12]


def assemble_products(listings: list[tuple[str, NormListing]], req: Requirement) -> tuple[list[Product], dict]:
    """(query, NormListing) pairs -> grouped Products with offers and comparisons, after hard constraints."""
    norm = []
    for q, l in listings:
        l.queries = [q]
        norm.append(l)
    kept, dropped = apply_hard_constraints(dedupe(norm), req)
    groups = group_exact(kept)
    attach_similar(groups)
    products: list[Product] = []
    for g in groups:
        offers, similar = build_offers(g)
        lead = g.lead
        queries = []
        for m in g.members:
            for q in m.queries:
                if q not in queries:
                    queries.append(q)
        products.append(Product(
            id=product_id(g), title=lead.title, brand=lead.raw.brand, description=lead.raw.description,
            image_url=safe_image(lead.raw.image_url), category=lead.raw.category,
            identifiers={k: v for k, v in lead.raw.identifiers.items()}, variant=lead.raw.variant,
            offers=offers, similar=similar, comparison=compare(offers), queries=queries,
            is_mock=any(m.raw.is_mock for m in g.members)))
    return products, dropped


class DiscoveryService:
    def __init__(self, providers: Optional[list[RetailerProvider]] = None,
                 llm_extract: Optional[Callable] = None, llm_plan: Optional[Callable] = None):
        self._providers = providers
        self._llm_extract = llm_extract if llm_extract is not None else llm_mod.extract_requirement
        self._llm_plan = llm_plan if llm_plan is not None else llm_mod.plan_queries

    def providers(self) -> list[RetailerProvider]:
        return self._providers if self._providers is not None else get_providers()

    # ------------------------------------------------------------------ turn
    def handle(self, state: ConversationState, message: Optional[str] = None, action: Optional[str] = None,
               payload: Optional[dict] = None) -> TurnResult:
        """One turn. The result is also kept as `state.last_turn`, so a page that is refreshed can show it again."""
        result = self._handle(state, message=message, action=action, payload=payload)
        # A conversation built from a saved profile always carries what that profile contributed, for its owner to review.
        result.profile = self._profile_summary(state)
        result.plan = state.plan
        if state.account_id is not None:
            if state.profile is not None:
                state.used.add((state.account_id, state.profile.recipient_id, bool(state.profile.memory_used)))
            if state.plan is not None and state.plan.recipient_id:
                state.used.add((state.account_id, state.plan.recipient_id, False))
        state.last_turn = result
        return result

    @staticmethod
    def _profile_summary(state: ConversationState):
        """The saved profile's summary, plus anything it added that the person has since taken out of the brief (so the card never
        claims the brief still avoids or targets something the person removed)."""
        ctx = state.profile
        if ctx is None:
            return None
        req = state.requirement
        gone = []
        for field_name, label in (("interests", "interest"), ("excluded_categories", "exclusion"), ("excluded_products", "already owns"),
                                  ("gift_style", "style")):
            present = {v.lower() for v in getattr(req, field_name)}
            gone += [f"{label}: {v}" for v in ctx.added.get(field_name, []) if v.lower() not in present
                     and f"{label}: {v.lower()}" not in ctx.overridden]  # set aside by a current request is reported separately
        styles_now = {v.lower() for v in req.gift_style} | {v.lower() for v in req.personality}
        overridden = [o for o in ctx.overridden if o.split(": ", 1)[1] not in styles_now]  # asking for the style again brings it back
        return ctx.summary.model_copy(update={"dropped": gone, "overridden": overridden})

    def _drop_profile(self, state: ConversationState) -> None:
        """Take the chosen profile out of the brief (only what it added) and forget it."""
        if state.profile is not None:
            state.requirement = profile_mod.remove_from_requirement(state.requirement, state.profile)
            state.profile = None

    def _handle(self, state: ConversationState, message: Optional[str] = None, action: Optional[str] = None,
                payload: Optional[dict] = None) -> TurnResult:
        payload = payload or {}
        notices: list[str] = []
        changes: list[str] = []
        force_search = False
        alternatives = False
        compare_ids: list[str] = []
        before_req = state.requirement
        before = before_req.model_dump()
        understood = True
        profile_note = ""

        if action == "reset":
            state.requirement, state.asked, state.expecting = Requirement(), [], None
            state.searched_once, state.variation, state.told_no_integration = False, 0, False
            state.used_queries, state.seen_product_ids, state.products, state.last_recs = [], set(), {}, []
            state.seen_idea_ids, state.dismissed_ideas, state.last_result = set(), set(), None
            state.profile, state.account_id = None, None  # a new gifting conversation starts without a saved profile
            state.plan, state.saved_context = None, False
            state.memory_dismissed, state.memory_section_dismissed = set(), False
            q = R.next_question(state.requirement, state.asked)
            state.asked.append(q.field)
            state.expecting = q.field
            return self._result(state, "Fresh start. " + q.text, question=q)

        if action == "dismiss_idea":
            return self._dismiss_idea(state, payload.get("idea_id"))

        if action == "plan_occasion":
            return self._plan_occasion(state, payload)

        if message is not None:
            state.messages.append(Message(role="user", text=message))
            ex = R.extract(message, state.expecting)
            if self._should_use_llm(state, message, ex):
                lx = self._llm_extract(message, state.requirement, state.id)
                if lx:
                    merged = dict(lx.updates)
                    if "budget_min" in ex.updates or "budget_max" in ex.updates:
                        # the stated bounds were parsed exactly; a model must not add the other bound
                        merged.pop("budget_min", None)
                        merged.pop("budget_max", None)
                    for k, v in ex.updates.items():  # deterministic extraction wins on conflicts
                        if isinstance(v, list) and isinstance(merged.get(k), list):
                            merged[k] = list(dict.fromkeys(merged[k] + v))
                        else:
                            merged[k] = v
                    ex.updates = merged
            state.expecting = None
            if "reset" in ex.intents:
                return self.handle(state, action="reset")
            if "compare" in ex.intents:
                compare_ids = self._resolve_compare(state, ex.compare_refs)
            alternatives = "alternatives" in ex.intents
            force_search = "search" in ex.intents
            # A style the message says it does NOT want ("even if it isn't handmade") must not be read as wanted.
            negated = R.negated_styles(message)
            if negated and "gift_style" in ex.updates:
                kept = [s for s in ex.updates["gift_style"] if s not in negated]
                if kept:
                    ex.updates["gift_style"] = kept
                else:
                    ex.updates.pop("gift_style")
            state.requirement, changes = R.apply(state.requirement, ex)
            if negated:
                data = state.requirement.model_dump(exclude={"preferred_interests", "active_interests", "budget_label"})
                gone = [s for s in data["gift_style"] if s.lower() in negated]
                if gone:
                    data["gift_style"] = [s for s in data["gift_style"] if s.lower() not in negated]
                    state.requirement = Requirement(**data)
                    changes.append(f"No longer prioritising: {', '.join(gone)}")
            if state.profile is not None:
                # CURRENT INSTRUCTIONS COME FIRST: a saved style preference never competes with what the person asked for this time.
                explicit = set(ex.updates.get("gift_style", [])) | ({"unusual"} if ex.updates.get("novelty") == "unusual" else set())
                before_styles = list(state.requirement.gift_style)
                state.requirement = profile_mod.override_styles(state.requirement, state.profile, explicit, negated)
                if before_styles != list(state.requirement.gift_style):
                    changes.append("Set aside a saved style for this request")
            understood = bool(changes or ex.intents or ex.skipped_field or ex.remove or negated)

        if action == "skip" and state.expecting:
            ex = R.Extraction(skipped_field=state.expecting)
            state.requirement, _ = R.apply(state.requirement, ex)
            state.expecting = None
        elif action == "skip":
            pass
        if action == "search":
            force_search = True
        if action == "alternatives":
            alternatives = True
        if action == "apply_profile":
            # The route has already verified the signed-in account and its ownership of the recipient. A previously chosen recipient is
            # taken out first (only what it added), so switching recipients never leaves the old one's preferences behind.
            new_ctx, account_id = payload.get("profile"), payload.get("account_id")
            if isinstance(new_ctx, profile_mod.ProfileContext) and account_id:
                self._drop_profile(state)
                state.requirement = profile_mod.apply_to_requirement(state.requirement, new_ctx)
                state.profile, state.account_id = new_ctx, account_id
                state.memory_dismissed, state.memory_section_dismissed = set(), False  # proposals are per recipient
                profile_note = f"I'm using {new_ctx.label}'s saved profile for this gifting conversation only."
                changes.append(f"Using {new_ctx.label}'s saved profile")
        if action == "remove_profile":
            if state.profile is None:
                return self._result(state, "No saved profile is selected for this conversation.")
            label = state.profile.label
            self._drop_profile(state)
            if state.plan is None:
                state.account_id = None  # the conversation is anonymous-session-only again (a planned occasion stays account-only)
            state.memory_dismissed, state.memory_section_dismissed = set(), False
            profile_note = f"I've taken {label}'s saved profile out of this conversation. Anything you added yourself stays."
            changes.append(f"Removed {label}'s saved profile")
        if action == "set_requirement":
            changes += self._edit_requirement(state, payload)
        if action == "set_budget":
            val = payload.get("max")
            if isinstance(val, int) and 100 <= val <= 10_000_000:
                cur_min = state.requirement.budget_min
                data = state.requirement.model_dump()
                data.update(budget_max=val, budget_min=cur_min if cur_min is not None and cur_min <= val else None)
                state.requirement = Requirement(**data)
                changes.append(f"Budget: {R.budget_text(state.requirement.budget_min, val)}")
        if action == "compare":
            compare_ids = [i for i in (payload.get("product_ids") or []) if i in state.products][:4]

        if compare_ids:
            prods = [state.products[i] for i in compare_ids]
            return self._result(state, f"Here is how these {len(prods)} compare. Prices are compared only between "
                                "identical products; anything else is labelled similar.", comparison=prods,
                                notices=[DISCLAIMER])

        after = state.requirement.model_dump()
        search_changed = any(before[k] != after[k] for k in SEARCH_FIELDS)

        if alternatives:
            state.variation += 1
        ready = R.ready_to_search(state.requirement, len(state.asked))
        should_search = (force_search and (state.requirement.relationship or state.requirement.interests
                                           or state.requirement.occasion or state.requirement.preferred_categories)) \
            or alternatives or (state.searched_once and search_changed) or (not state.searched_once and ready)

        ack = replies.acknowledge(before_req, state.requirement)
        if profile_note:
            ack = (profile_note + " " + ack).strip()

        if should_search:
            return self._search(state, changes, alternatives, notices, ack)

        # A message that changed nothing must not trigger the same generic answer again.
        if message is not None and not understood and state.searched_once:
            return self._result(state, replies.not_understood(state.requirement), changes=[])

        q = R.next_question(state.requirement, state.asked)
        if q is None and (state.requirement.relationship or state.requirement.interests or state.requirement.occasion):
            return self._search(state, changes, False, notices, ack)
        if q is None:
            return self._result(state, "Tell me a little about who the gift is for and I'll search.", changes=changes)
        state.asked.append(q.field)
        state.expecting = q.field
        return self._result(state, (ack + " " if ack else "") + q.text, question=q, changes=changes)

    def _plan_occasion(self, state: ConversationState, payload: dict) -> TurnResult:
        """Pre-fill a conversation from a calendar occasion. The route has verified the account, the occasion's ownership and the CSRF token.
        It NEVER searches: it sets the occasion (and a budget and the saved profile, only if the person chose them) and asks what comes next."""
        plan, account_id, ctx = payload.get("plan"), payload.get("account_id"), payload.get("profile")
        if plan is None or not account_id:
            return self._result(state, "Choose an occasion from your calendar to plan it.")
        changes = [f"Planning: {plan.title}"]
        self._drop_profile(state)
        if isinstance(ctx, profile_mod.ProfileContext):
            state.requirement = profile_mod.apply_to_requirement(state.requirement, ctx)
            changes.append(f"Using {ctx.label}'s saved profile")
        else:
            ctx = None
        state.profile, state.plan, state.account_id, state.saved_context = ctx, plan, account_id, True
        data = state.requirement.model_dump(exclude={"preferred_interests", "active_interests", "budget_label"})
        data["occasion"] = payload.get("occasion")
        budget = payload.get("budget")
        if budget:
            data.update(budget_max=budget, budget_min=None)
            changes.append(f"Budget: {R.budget_text(None, budget)}")
        state.requirement = Requirement(**data)
        used = f"I'm using {ctx.label}'s saved profile for this gifting conversation only." if ctx else "No saved profile is being used."
        reply = f"Ready to plan {plan.title}. {used} Nothing has been searched yet."
        q = R.next_question(state.requirement, state.asked)
        if q is not None:
            state.asked.append(q.field)
            state.expecting = q.field
            return self._result(state, f"{reply} {q.text}", question=q, changes=changes)
        return self._result(state, f"{reply} Choose Search when you are ready, or tell me more.", changes=changes)

    # ------------------------------------------------------------------ helpers
    def _should_use_llm(self, state: ConversationState, message: str, ex: R.Extraction) -> bool:
        # A conversation that uses a saved recipient profile NEVER reaches a model: the model would be sent the current brief as context,
        # and that brief now holds the person's saved (and possibly consented-memory) details. Understanding stays deterministic.
        if state.profile is not None or state.saved_context:
            return False
        if not llm_mod.llm_enabled() and self._llm_extract is llm_mod.extract_requirement:
            return False
        # Gemini is a fallback for messages the built-in parser could not make sense of. When the parser
        # already extracted several facts, a model call would only add latency and spend quota.
        words = len(message.split())
        found = len([k for k in ex.updates if not k.startswith("_")]) + len(ex.remove)
        return words >= 4 and not ex.skipped_field and (found == 0 or (words > 12 and found < 3))

    def _resolve_compare(self, state: ConversationState, refs: list) -> list[str]:
        ids = []
        for r in refs:
            idx = _ORDINALS.get(str(r))
            if idx is not None and idx < len(state.last_order):
                ids.append(state.last_order[idx])
        if not ids and len(state.last_order) >= 2:
            ids = state.last_order[:2]
        return list(dict.fromkeys(ids))[:4]

    def _edit_requirement(self, state: ConversationState, payload: dict) -> list[str]:
        """Direct edit of preferences (UI controls). Validated through the Requirement model."""
        allowed = {"relationship", "occasion", "interests", "personality", "budget_min", "budget_max",
                   "excluded_categories", "excluded_brands", "excluded_products",
                   "preferred_categories", "preferred_brands", "gift_style",
                   "personalization", "delivery_location", "only_retailers", "novelty", "price_preference",
                   "age_min", "age_max"}
        data = state.requirement.model_dump()
        changes = []
        for k, v in payload.items():
            if k in allowed and data.get(k) != v:
                data[k] = v
                changes.append(f"Updated {k.replace('_', ' ')}")
        # Keep the range valid: the bound being edited wins and the stale opposite bound is cleared.
        lo, hi = data.get("budget_min"), data.get("budget_max")
        if lo is not None and hi is not None and lo > hi:
            if "budget_max" in payload and "budget_min" in payload:
                return []  # contradictory request; the API layer rejects this with 422 before it gets here
            if "budget_max" in payload:
                data["budget_min"] = None
            else:
                data["budget_max"] = None
        try:
            state.requirement = Requirement(**data)
        except Exception:
            return []
        return changes

    def _queries(self, state: ConversationState) -> tuple[list[str], bool]:
        req = state.requirement
        avoid = list(state.used_queries) if state.variation else []
        qs = None
        used_llm = False
        # Model-written queries are only worth a call (time and quota) when a retailer can actually be searched.
        configured = any(p.is_configured() for p in self.providers())
        # Never with a saved profile (see _should_use_llm): the deterministic planner uses the brief locally.
        if configured and state.profile is None and not state.saved_context and (self._llm_plan is not llm_mod.plan_queries or llm_mod.llm_enabled()):
            qs = self._llm_plan(req, avoid, state.id)
            used_llm = bool(qs)
        det = plan_queries(req, variation=state.variation, avoid=avoid)
        out = list(dict.fromkeys((qs or []) + det))
        return out[:6], used_llm

    def _search(self, state: ConversationState, changes: list[str], alternatives: bool, notices: list[str],
                ack: str = "") -> TurnResult:
        req = state.requirement
        queries, used_llm = self._queries(state)
        brief = build_brief(req, queries, used_llm)
        providers = self.providers()
        configured = any(p.is_configured() for p in providers)
        statuses: list[ProviderStatus] = []
        recs = []
        if configured:
            found, statuses = discover(queries, req, providers)
            normed = [(q, n) for q, l in found if (n := normalise(l, q))]
            products, dropped = assemble_products(normed, req)
            recs = rank(products, req, top_n=8, min_n=5, exclude_ids=state.seen_product_ids if alternatives else None,
                        profile=state.profile)
            for r in recs:
                state.products[r.product.id] = r.product
                state.seen_product_ids.add(r.product.id)
            state.last_recs = recs
            state.last_order = [r.product.id for r in recs]
        else:
            from .providers import provider_statuses
            statuses = provider_statuses() if self._providers is None else [
                ProviderStatus(provider=p.name, display_name=p.display_name, state="not_configured",
                               message=p.unconfigured_message(), verified_live=p.verified_live) for p in providers]
        state.searched_once = True
        state.used_queries = list(dict.fromkeys(state.used_queries + queries))

        # Generated IDEAS: a separate list from the real products above. Dismissed ideas never return; on "alternatives"
        # the ones already shown are skipped too, so each round brings new ones.
        skip = set(state.dismissed_ideas) | (set(state.seen_idea_ids) if alternatives else set())
        ideas = suggest_ideas(req, exclude_ids=skip, profile=state.profile)
        state.seen_idea_ids = (set(state.seen_idea_ids) if alternatives else set()) | {i.id for i in ideas}

        failed = [s for s in statuses if s.state in ("error", "unavailable")]
        reply = (ack + " ") if ack else ""
        links = []
        if not configured:
            reply += replies.status_no_integration(len(ideas), first_time=not state.told_no_integration)
            state.told_no_integration = True
            links = search_links(queries[0] if queries else "gift ideas")
        elif not recs:
            reply += replies.status_nothing(req)
            links = search_links(queries[0] if queries else "gift ideas")
        else:
            reply += replies.status_results(len(recs), sum(1 for s in statuses if s.state == "ok"), alternatives)
        if failed:
            reply += " Could not check: " + ", ".join(s.display_name for s in failed) + "."
        if ideas and not recs and configured:
            reply += " " + replies.status_ideas(len(ideas), after_nothing=True)
        elif alternatives and not ideas:
            reply += " I have no new gift ideas left for this brief; changing the brief will bring more."
        if any(r.product.is_mock for r in recs):
            notices.append("MOCK DATA: development listings only. These are not real products, prices or retailers.")
        if recs:
            notices.append(DISCLAIMER)  # about the listings shown
        elif ideas:
            notices.append(IDEAS_NOTE)
        q = None if recs else None
        state.messages.append(Message(role="assistant", text=reply))
        result = TurnResult(conversation_id=state.id, reply=reply, requirement=req, changes=changes, question=q,
                            brief=brief, searched=configured, providers=statuses, recommendations=recs, ideas=ideas,
                            search_links=links, notices=notices, integration_available=configured)
        state.last_result = result
        return result

    def _dismiss_idea(self, state: ConversationState, idea_id) -> TurnResult:
        """"Not for me": drop one idea for the rest of this conversation and offer the next best one in its place.
        Nothing is searched and no model is called; the products, providers and brief from the last search stay as they were."""
        last = state.last_result
        if last is None:
            return self._result(state, "There are no gift ideas to change yet. Tell me a little more and I'll draft some.")
        target = find_idea(last.ideas, idea_id)
        if target is None:
            return self._reply_from_last(state, last, "That idea isn't on the list any more.", last.ideas)
        state.dismissed_ideas.add(target.id)
        remaining = [i for i in last.ideas if i.id != target.id]
        wanted = max(len(last.ideas), 1)
        fresh = suggest_ideas(state.requirement, limit=wanted, exclude_ids=state.dismissed_ideas | state.seen_idea_ids, profile=state.profile)
        extra = fresh[: max(wanted - len(remaining), 0)]
        state.seen_idea_ids |= {i.id for i in extra}
        text = f"Dropped “{target.title}”. I won't suggest it again in this conversation."
        if extra:
            text += " Here's another idea in its place."
        return self._reply_from_last(state, last, text, remaining + extra)

    def _reply_from_last(self, state: ConversationState, last: TurnResult, reply: str, ideas) -> TurnResult:
        state.messages.append(Message(role="assistant", text=reply))
        result = last.model_copy(update={"reply": reply, "changes": [], "ideas": list(ideas)})
        state.last_result = result
        return result

    def _result(self, state: ConversationState, reply: str, question=None, changes=None, comparison=None,
                notices=None) -> TurnResult:
        state.messages.append(Message(role="assistant", text=reply))
        return TurnResult(conversation_id=state.id, reply=reply, requirement=state.requirement,
                          changes=changes or [], question=question, comparison=comparison,
                          notices=notices or [], integration_available=any(p.is_configured() for p in self.providers()))
