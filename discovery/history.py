"""Repeat-gift awareness: notice when a generated idea resembles a gift the person recorded for the same recipient.

It only ever ANNOTATES. An idea is never removed or demoted because of the history: a gift given years ago, or one the person simply liked,
may be exactly what they want again. The note explains which recorded gift looks similar and why, and the person can dismiss the note for
the conversation. History is gift records the person entered themselves (planned / purchased / given); it is not a preference, is never
sent to any model, and is read fresh from the account database on each turn (nothing here stores it).
No network or model imports: a test enforces it.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Iterable, Optional

from .schemas import Idea, RepeatNote

_STOP = {"a", "an", "the", "for", "with", "and", "or", "of", "to", "in", "on", "set", "kit", "box", "gift", "gifts", "pack", "personalised", "personalized",
         "custom", "your", "her", "his", "their", "mini", "small", "large", "classic", "deluxe", "premium", "handmade", "making", "starter", "collection"}


def _stem(w: str) -> str:
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 4 and w.endswith(("ches", "shes", "sses", "xes", "zes")):
        return w[:-2]
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


def tokens(text: str) -> frozenset[str]:
    return frozenset(_stem(w) for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if w not in _STOP and len(w) > 1)


def similar(a: str, b: str) -> Optional[frozenset[str]]:
    """The shared words if the two titles describe much the same gift, else None.

    Similar means: they share at least two meaningful words, or one title's meaningful words are all inside the other's
    (so "Herb garden kit" matches "Indoor herb garden", but "Gardening tools" does not match "Gardening book")."""
    ta, tb = tokens(a), tokens(b)
    if not ta or not tb:
        return None
    shared = ta & tb
    if not shared:
        return None
    small = min(len(ta), len(tb))
    if len(shared) >= 2 or (len(shared) == small and small >= 1):
        return shared
    return None


def _when(d: Optional[str]) -> str:
    try:
        return date.fromisoformat(d).strftime("%b %Y") if d else ""
    except ValueError:
        return ""


def _message(label: str, gift: dict, shared: Iterable[str]) -> str:
    who, title, when = label or "this person", gift["title"], _when(gift.get("event_date"))
    how = {"given": f"You recorded giving {who} “{title}”", "purchased": f"You recorded buying “{title}” for {who}",
           "planned": f"You already have “{title}” planned for {who}"}.get(gift["status"], f"“{title}” is in your history for {who}")
    return f"{how}{' (' + when + ')' if when else ''}. This idea looks similar (it shares: {', '.join(sorted(shared))}). You can still choose it."


def annotate(ideas: list[Idea], history: list[dict], label: str, ignored: set) -> None:
    """Set `idea.repeat` in place. Always clears first, so a note never outlives the history that produced it."""
    for idea in ideas:
        idea.repeat = None
        for g in history:
            shared = similar(idea.title, g["title"])
            if shared:
                idea.repeat = RepeatNote(status=g["status"], gift_title=g["title"], event_date=g.get("event_date"), message=_message(label, g, shared),
                                         ignored=idea.id in ignored)
                break


def note_for(title: str, history: list[dict], label: str) -> Optional[RepeatNote]:
    """The same check for one title (used by the bundler and Gift Studio, which have no idea id to ignore)."""
    for g in history:
        shared = similar(title, g["title"])
        if shared:
            return RepeatNote(status=g["status"], gift_title=g["title"], event_date=g.get("event_date"), message=_message(label, g, shared), ignored=False)
    return None
