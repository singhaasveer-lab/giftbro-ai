"""Erasure hooks: other parts of GiftBro learn when saved account data they may have copied must be forgotten.

Gift discovery copies a few saved recipient details into a conversation (server memory, two hours) when a signed-in person chooses a
profile. This package must not import discovery, so discovery REGISTERS a handler here and the account service calls `erased(...)` after
the database change has been committed. A handler that fails never breaks the account operation.

`erased(user_id, recipient_id=None, memory_only=False, owner=None)`:
  * `recipient_id`  limit to conversations built from that recipient;
  * `memory_only`   limit to conversations that used consented memory (consent withdrawn, or memory switched off for a recipient);
  * `owner`         limit to one anonymous browser session (sign-out: this browser's conversations, not another device's).
"""
from __future__ import annotations

import logging
from typing import Callable, Optional

logger = logging.getLogger("giftbro.accounts")

Handler = Callable[[str, Optional[str], bool, Optional[str]], None]
_handlers: list[Handler] = []


def register(handler: Handler) -> None:
    if handler not in _handlers:
        _handlers.append(handler)


def erased(user_id: str, recipient_id: Optional[str] = None, memory_only: bool = False, owner: Optional[str] = None) -> None:
    for handler in list(_handlers):
        try:
            handler(user_id, recipient_id, memory_only, owner)
        except Exception:  # an erasure handler must never break signing out, deleting data or withdrawing consent
            logger.exception("erasure handler failed")  # no user data is logged: only that it failed
