"""Small text helpers shared by the account system and gift discovery, so both agree on what counts as "the same" saved preference.

`pieces` is how a saved memory ("gardening, reading and cooking") is split into the individual things it names. Duplicate and conflict
detection (accounts) and the reviewable profile (discovery) both use it, so a preference is never saved twice under two spellings.

`is_sensitive` flags health, medical and allergy information. GiftBro never learns that kind of detail from a conversation (see
`docs/GIFTBRO_2_0_LIVE_DISCOVERY.md`, section 5d): a person can still record it deliberately in their dashboard.
"""
from __future__ import annotations

import re

MAX_PIECES = 8

# Deliberately broad: a false positive only means "type it in your dashboard yourself", a false negative would store health data.
_SENSITIVE = re.compile(
    r"allerg|anaphyla|intoleran|coeliac|celiac|gluten|lactose|diabet|asthma|epilep|migraine|cancer|disease|disorder|illness|"
    r"\bsick\b|medic|prescription|pregnan|surgery|therap|depress|anxiet|mental health|\bhealth|\bdoctor|disabilit|disabled|"
    r"hospital|chronic|autis|\badhd\b|dementia|alzheimer|\bhiv\b|\bstd\b|\bcovid|vaccin", re.I)


def clean(text: str, limit: int = 60) -> str:
    """Plain words only: HTML tags and punctuation are dropped, whitespace is collapsed."""
    no_tags = re.sub(r"<[^>]*>", " ", text or "")
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s'&-]", " ", no_tags)).strip()[:limit]


def pieces(text: str) -> list[str]:
    """One saved memory may list several things ("gardening, reading and cooking"): the individual, lower-cased items."""
    raw = re.split(r"\s*(?:,|;|/|&|\band\b|\bor\b)\s*", text or "", flags=re.I)
    out: list[str] = []
    for p in raw:
        p = clean(p).lower()
        if p and p not in out:
            out.append(p)
    return out[:MAX_PIECES]


def is_sensitive(text: str) -> bool:
    return bool(_SENSITIVE.search(text or ""))
