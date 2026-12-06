"""Per-conversation state. In memory only, expires, and is addressed by an unguessable capability id.

Nothing here is persisted or shared: one user's conversation (requirements, messages, results) is never
reachable from another conversation id, and the provider cache holds retailer data only.
"""
from __future__ import annotations

import os
import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Optional

import logging

from .profile import ProfileContext
from .schemas import Message, Product, Recommendation, Requirement, TurnResult, PlanSummary

logger = logging.getLogger("giftbro.discovery")
_ANY = object()  # "the caller makes no claim about the account": for in-process code and tests; the API always states it explicitly


@dataclass
class ConversationState:
    id: str
    requirement: Requirement = field(default_factory=Requirement)
    messages: list[Message] = field(default_factory=list)
    asked: list[str] = field(default_factory=list)
    expecting: Optional[str] = None
    searched_once: bool = False
    variation: int = 0
    used_queries: list[str] = field(default_factory=list)
    seen_product_ids: set = field(default_factory=set)
    products: dict[str, Product] = field(default_factory=dict)
    last_order: list[str] = field(default_factory=list)  # product ids in the last displayed order
    last_recs: list[Recommendation] = field(default_factory=list)
    told_no_integration: bool = False
    seen_idea_ids: set = field(default_factory=set)  # ideas already shown for the current brief
    dismissed_ideas: set = field(default_factory=set)  # ideas the user said "not for me" to; never offered again in this chat
    last_result: Optional[TurnResult] = None  # the last full search turn, so a dismissal can update it without searching again
    last_turn: Optional[TurnResult] = None  # whatever the last turn returned (question, search, comparison...), so a resumed page shows it
    owner: Optional[str] = None  # the anonymous session that created this conversation; nobody else can read or continue it
    # Set when a signed-in person chooses a saved recipient profile. From then on the conversation ALSO belongs to that account: it is
    # reachable only from the owning anonymous session AND with a valid login of this same account. Never trusted from the client.
    account_id: Optional[str] = None
    profile: Optional[ProfileContext] = None  # what the chosen profile contributed; server memory only, same lifetime as the conversation
    # Preference learning: proposals the person dismissed (opaque ids) and whether they dismissed the whole section. Nothing else about the
    # proposals is stored: they are recomputed from the conversation on request, for the owning account only.
    memory_dismissed: set = field(default_factory=set)
    memory_section_dismissed: bool = False
    repeat_ignored: set = field(default_factory=set)  # idea ids whose "looks like a gift you recorded" note the person dismissed
    # Planning a calendar occasion (see the gift calendar). Both stay for the life of the conversation: once a saved occasion has shaped the
    # brief, the conversation belongs to that account and nothing from it is ever sent to a model.
    plan: Optional[PlanSummary] = None
    saved_context: bool = False
    # Every (account, recipient, used memory) this conversation ever drew on, kept even after the profile is removed or the chat is reset,
    # because the messages already written may repeat it. Erasure uses this, so nothing outlives the permission it was written under.
    used: set = field(default_factory=set)
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)


class ConversationStore:
    def __init__(self, ttl_seconds: Optional[int] = None, max_conversations: int = 5000):
        self.ttl = ttl_seconds if ttl_seconds is not None else int(os.getenv("GIFTBRO_CONVERSATION_TTL", "7200"))
        self.max = max_conversations
        self._data: dict[str, ConversationState] = {}
        self._lock = threading.Lock()

    def _purge(self, now: float) -> None:
        for cid in [c for c, s in self._data.items() if now - s.updated_at > self.ttl]:
            del self._data[cid]
        if len(self._data) >= self.max:
            for cid, _ in sorted(self._data.items(), key=lambda kv: kv[1].updated_at)[: len(self._data) - self.max + 1]:
                del self._data[cid]

    def create(self, owner: Optional[str] = None) -> ConversationState:
        with self._lock:
            now = time.time()
            self._purge(now)
            state = ConversationState(id=secrets.token_urlsafe(32), owner=owner)
            self._data[state.id] = state
            return state

    def get(self, cid: str, owner: Optional[str] = None, touch: bool = True, account_id=_ANY) -> Optional[ConversationState]:
        """The conversation, or None when it is unknown, expired, or not the caller's.

        `owner` is the caller's anonymous session. When the conversation was built from a saved profile it also has an `account_id`,
        and a caller that states its verified account (a user id, or None when signed out) must match it: another account, or no
        login at all, gets None. Someone else's conversation is indistinguishable from a missing one, and a refused lookup never
        refreshes its expiry. `touch=False` reads without sliding the expiry window (resuming a page is a read, not new activity).
        """
        if not cid or len(cid) > 64:
            return None
        with self._lock:
            s = self._data.get(cid)
            if s and time.time() - s.updated_at > self.ttl:
                del self._data[cid]
                return None
            if s and owner is not None and s.owner is not None and s.owner != owner:
                return None
            if s and account_id is not _ANY and s.account_id is not None and s.account_id != account_id:
                return None
            if s and touch:
                s.updated_at = time.time()
            return s

    def erase_for(self, user_id: str, recipient_id: Optional[str] = None, memory_only: bool = False, owner: Optional[str] = None) -> int:
        """Forget conversations built from one account's saved profiles (see accounts.hooks). Returns how many were forgotten.

        `recipient_id` limits it to one recipient, `memory_only` to conversations that used consented memory, `owner` to one anonymous
        session. Nothing identifying is logged: only the count.
        """
        with self._lock:
            def now_using(s) -> bool:
                return (s.account_id == user_id
                        and (recipient_id is None or (s.profile is not None and s.profile.recipient_id == recipient_id)
                             or (s.plan is not None and s.plan.recipient_id == recipient_id))
                        and (not memory_only or (s.profile is not None and s.profile.memory_used)))

            def once_used(s) -> bool:
                return any(u == user_id and (recipient_id is None or r == recipient_id) and (remembered or not memory_only) for u, r, remembered in s.used)

            doomed = [cid for cid, s in self._data.items() if (owner is None or s.owner == owner) and (now_using(s) or once_used(s))]
            for cid in doomed:
                del self._data[cid]
        if doomed:
            logger.info("forgot %d profile-based conversation(s)", len(doomed))
        return len(doomed)

    def delete(self, cid: str, owner: Optional[str] = None, account_id=_ANY) -> bool:
        with self._lock:
            s = self._data.get(cid)
            if s is None or (owner is not None and s.owner is not None and s.owner != owner):
                return False
            if account_id is not _ANY and s.account_id is not None and s.account_id != account_id:
                return False
            del self._data[cid]
            return True

    def __len__(self) -> int:
        return len(self._data)


store = ConversationStore()
