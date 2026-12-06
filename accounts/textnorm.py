"""Small text helpers shared by the account system and gift discovery, so both agree on what counts as "the same" saved preference.

`pieces` is how a saved memory ("gardening, reading and cooking") is split into the individual things it names. Duplicate and conflict
detection (accounts) and the reviewable profile (discovery) both use it, so a preference is never saved twice under two spellings.

`is_sensitive` flags health, medical and allergy information. GiftBro never learns that kind of detail from a conversation (see
`docs/GIFTBRO_2_0_LIVE_DISCOVERY.md`, section 5d): a person can still record it deliberately in their dashboard.
"""
from __future__ import annotations

import re
import unicodedata

MAX_PIECES = 8

# Deliberately broad: a false positive only means "type it in your dashboard yourself", a false negative would store health data.
_SENSITIVE = re.compile(
    r"allerg|anaphyla|intoleran|coeliac|celiac|gluten|lactose|diabet|asthma|epilep|migraine|cancer|disease|disorder|illness|"
    r"\bsick\b|medic|prescription|pregnan|surgery|therap|depress|anxiet|mental health|\bhealth|\bdoctor|disabilit|disabled|"
    r"hospital|chronic|autis|\badhd\b|dementia|alzheimer|\bhiv\b|\bstd\b|\bcovid|vaccin", re.I)


MAX_INPUT = 10_000  # characters looked at; every caller passes short, already-limited text, so this only bounds abuse

# Single-character classes and plain alternations only: no nested or adjacent quantifiers, so matching time is linear in the input.
_SEPARATOR = re.compile(r",|;|/|&|\band\b|\bor\b", re.I)


def _strip_tags(text: str) -> str:
    """Replace each `<...>` with a space, in one left-to-right pass. (The regex `<[^>]*>` rescans to the end of the text from every
    unclosed `<`, which is quadratic on input such as "<<<<<<...".) An unclosed `<` stays as it is; the punctuation step removes it."""
    out: list[str] = []
    pos = 0
    while True:
        start = text.find("<", pos)
        if start < 0:
            break
        end = text.find(">", start + 1)
        if end < 0:  # no `>` anywhere after this point, so no later `<` can close either
            break
        out.append(text[pos:start])
        out.append(" ")
        pos = end + 1
    out.append(text[pos:])
    return "".join(out)


def _keeps(ch: str) -> bool:
    """Letters, digits, underscore, whitespace and ' & - stay (what `[\\w\\s'&-]` kept), plus combining marks. The old pattern treated
    marks as punctuation, which cut Hindi words apart: "किताबें" became "क त ब" because the vowel signs were removed."""
    return ch.isalnum() or ch in "_'&-" or ch.isspace() or unicodedata.category(ch)[0] == "M"


def clean(text: str, limit: int = 60) -> str:
    """Plain words only: HTML tags and punctuation are dropped, whitespace is collapsed."""
    plain = "".join(c if _keeps(c) else " " for c in _strip_tags((text or "")[:MAX_INPUT]))
    return " ".join(plain.split())[:limit]  # str.split() splits on exactly the characters `\s` matches


def pieces(text: str) -> list[str]:
    """One saved memory may list several things ("gardening, reading and cooking"): the individual, lower-cased items."""
    raw = _SEPARATOR.split((text or "")[:MAX_INPUT])  # clean() trims each piece, so the spaces around a separator need no pattern
    out: list[str] = []
    for p in raw:
        p = clean(p).lower()
        if p and p not in out:
            out.append(p)
    return out[:MAX_PIECES]


def is_sensitive(text: str) -> bool:
    return bool(_SENSITIVE.search(text or ""))
