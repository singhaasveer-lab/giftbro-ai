"""Recipient intelligence: turn a signed-in person's SAVED recipient profile into a gifting brief, honestly.

What a profile can contribute is fixed by what the account system actually stores (see `accounts.service.Accounts.discovery_profile`):
  * name and relationship;
  * trait scores (minimalist, romantic, adventurous, creative, luxury, technology, sentimental, practical), each recorded by "user", a
    "quiz" or "memory";
  * consented MEMORY, only when the account-level memory consent AND the recipient's own memory switch are both on:
      likes -> interests          dislikes, allergy -> exclusions          owns -> products not to repeat
      style -> a gift style (only when it matches a style GiftBro understands)       note -> NEVER used (unrelated personal text)
Nothing else is read: no e-mail, birthday, age band, notes or account preferences. Nothing is inferred: a trait that was not saved by
the person is never described as saved, and a saved item that cannot be turned into a gifting preference is listed as "not used"
rather than guessed at.

Occasion and budget are deliberately NOT part of a profile. They belong to the gift being chosen now, so the conversation asks for
them (or keeps what the person already said in this conversation) instead of inheriting them.

`prepare()` builds the summary the person reviews before anything is applied. `apply_to_requirement()` merges it into the brief and
records EXACTLY which values it added, so removing the profile takes out only those and never something the person typed themselves.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from .requirements import RELATIONSHIPS, STYLE_CUES
from .schemas import (ProfileExclusion, ProfileMemoryStatus, ProfileNotUsed, ProfileSummary, ProfileTrait, Requirement)

TRAIT_THRESHOLD = 0.6  # a saved trait score of at least this counts as a preference; weaker scores are left out, not rounded up
KNOWN_TRAITS = ("minimalist", "romantic", "adventurous", "creative", "luxury", "technology", "sentimental", "practical")  # accounts.db.TRAITS
# trait -> the gift style that ranking and search planning understand. A trait with no entry still appears for ideas (personality).
TRAIT_STYLE = {"practical": "practical", "romantic": "romantic", "minimalist": "minimalist", "creative": "creative",
               "sentimental": "sentimental", "luxury": "premium"}
MAX_PIECES = 8  # items taken from one memory kind
MAX_WORDS = 4  # a saved "like" longer than this is a sentence, not an interest

# An exclusion is stored as a CANONICAL category when the saved words clearly belong to one, so filtering and gift ideas (which expand
# those categories with synonyms) catch every related item: "Strong fragrances" becomes "scents", which also removes scented candles,
# incense and perfume. Otherwise the saved words themselves are the exclusion. Each tuple holds word beginnings.
EXCLUSION_GROUPS: list[tuple[tuple[str, ...], str]] = [
    (("fragrance", "perfume", "scent", "cologne", "aroma", "incense", "deodorant"), "scents"),
    (("jewel", "necklace", "earring", "bracelet", "pendant"), "jewellery"),
    (("cloth", "apparel", "garment", "shirt"), "clothing"),
    (("candle",), "candles"),
    (("chocolate",), "chocolate"),
    (("flower", "bouquet"), "flowers"),
    (("plant",), "plants"),
    (("book", "novel"), "books"),
    (("toy", "plush"), "toys"),
    (("alcohol", "wine", "whisky", "whiskey", "vodka", "beer", "liquor"), "alcohol"),
    (("electronic", "gadget", "headphone", "earbud"), "electronics"),
    (("mug",), "mugs"),
]
LIMITS = {"interests": 12, "personality": 8, "excluded_categories": 15, "excluded_products": 30, "gift_style": 8}  # the Requirement's own caps


from accounts.textnorm import clean as _clean  # noqa: E402  (the account system and discovery split saved text identically)
from accounts.textnorm import pieces as _pieces  # noqa: E402


def canonical_exclusion(text: str) -> Optional[str]:
    """The exclusion a saved dislike becomes: a known category when the words clearly belong to one, else the words themselves."""
    phrase = _clean(text).lower()
    if not phrase:
        return None
    tokens = re.findall(r"[a-z]+", phrase)
    for prefixes, canonical in EXCLUSION_GROUPS:
        if any(t.startswith(p) for t in tokens for p in prefixes):
            return canonical
    return phrase


def _normal_relationship(value: Optional[str]) -> Optional[str]:
    v = _clean(value or "", 60).lower()
    return RELATIONSHIPS.get(v, v) or None


def _style_from_text(text: str) -> list[str]:
    low = (text or "").lower()
    found = []
    for cue, style in STYLE_CUES.items():
        if re.search(rf"\b{re.escape(cue)}", low) and style not in found:
            found.append(style)
    return found


@dataclass
class ProfileContext:
    """A selected profile as it lives in ONE conversation (server memory, same lifetime as the conversation)."""

    summary: ProfileSummary
    # exactly the values this profile put into the brief (not those already there), so removal subtracts only these
    added: dict[str, list[str]] = field(default_factory=dict)
    relationship_set: Optional[str] = None  # the relationship this profile set, if it did
    relationship_before: Optional[str] = None
    # what the brief would take from the profile, before it is merged (kept so a switch/removal never re-reads the account)
    wanted: dict[str, list[str]] = field(default_factory=dict)
    style_sources: dict[str, str] = field(default_factory=dict)  # gift style -> who recorded it: "user", "quiz" or "memory"
    style_memory: set = field(default_factory=set)  # styles that came from a saved "style" memory: the ones a current instruction may replace
    overridden: list = field(default_factory=list)  # "style: handmade": saved preferences set aside because THIS conversation asked for otherwise

    # -- provenance helpers: only things that really came from the saved profile are described as saved
    @property
    def label(self) -> str:
        return self.summary.label

    @property
    def memory_used(self) -> bool:
        return self.summary.memory.used

    @property
    def recipient_id(self) -> str:
        return self.summary.recipient_id

    def has_interest(self, interest: str) -> bool:
        return interest.lower() in {i.lower() for i in self.summary.interests}

    def has_style(self, style: str) -> bool:
        return style.lower() in {s.lower() for s in self.summary.styles}

    def trait_source(self, trait: str) -> Optional[str]:
        for t in self.summary.traits:
            if t.name == trait.lower():
                return t.source
        return None

    def trait_reason(self, trait: str) -> Optional[str]:
        """Why a trait-based idea fits, worded by who recorded the trait. None when the trait is not from this profile."""
        return _by_source(self.trait_source(trait), self.label, trait.lower(), "trait")

    def style_reason(self, style: str) -> Optional[str]:
        """Why a style-based result fits, worded by who recorded the style. None when the style did not come from this profile."""
        return _by_source(self.style_sources.get(style.lower()), self.label, style.lower(), "preference")


def _by_source(source: Optional[str], label: str, name: str, noun: str) -> Optional[str]:
    """Wording that matches who recorded something. Only what the person saved is called "saved"; a quiz result or a trait inferred
    from memory is never described as something they saved."""
    if source is None:
        return None
    if source == "user":
        return f"Fits {label}'s saved {name} {noun}" if noun == "preference" else f"Suits {label}'s saved {name} {noun}"
    if source == "quiz":
        return f"Fits the {name} {noun} from {label}'s quiz" if noun == "preference" else f"Suits the {name} {noun} from {label}'s quiz"
    return f"Fits the {name} {noun} inferred from {label}'s saved notes" if noun == "preference" else f"Suits the {name} {noun} inferred from {label}'s saved notes"


def prepare(profile: dict) -> ProfileContext:
    """Build the reviewable summary from `Accounts.discovery_profile(...)`. Pure: it reads nothing else and writes nothing."""
    label = _clean(profile.get("name") or "", 40) or "this recipient"
    mem = profile.get("memory") or {}
    status = ProfileMemoryStatus(consent=bool(mem.get("consent")), recipient_enabled=bool(mem.get("recipient_enabled")), used=bool(mem.get("used")))
    traits: list[ProfileTrait] = []
    styles: list[str] = []
    style_sources: dict[str, str] = {}
    style_memory: set[str] = set()
    for t in profile.get("traits") or []:
        if float(t.get("score", 0)) >= TRAIT_THRESHOLD and t.get("trait") in KNOWN_TRAITS:
            style = TRAIT_STYLE.get(t["trait"])
            traits.append(ProfileTrait(name=t["trait"], source=t.get("source") or "user", used_as=style))
            if style and style not in styles:
                styles.append(style)
                style_sources[style] = t.get("source") or "user"
    interests: list[str] = []
    exclusions: list[ProfileExclusion] = []
    owns: list[str] = []
    not_used: list[ProfileNotUsed] = []
    excluded_seen: set[str] = set()
    for m in profile.get("memories") or []:
        kind, text = m.get("kind"), m.get("text") or ""
        if kind == "likes":
            for piece in _pieces(text):
                if len(piece.split()) > MAX_WORDS:
                    not_used.append(ProfileNotUsed(text=piece, reason="Too long to use as an interest. A short phrase such as “gardening” works."))
                elif piece not in interests:
                    interests.append(piece)
        elif kind in ("dislikes", "allergy"):
            for piece in _pieces(text):
                canon = canonical_exclusion(piece)
                if canon and (piece, canon) not in excluded_seen:
                    excluded_seen.add((piece, canon))
                    exclusions.append(ProfileExclusion(saved_text=_clean(text if len(_pieces(text)) == 1 else piece, 60), kind="allergy" if kind == "allergy" else "dislike", excluded_as=canon))
        elif kind == "owns":
            for piece in _pieces(text):
                if piece not in owns:
                    owns.append(piece)
        elif kind == "style":
            matched = _style_from_text(text)
            if matched:
                for s in matched:
                    if s not in styles:
                        styles.append(s)
                    style_sources[s] = "user"  # a "style" memory is something the person wrote down themselves
                    style_memory.add(s)
            else:
                not_used.append(ProfileNotUsed(text=_clean(text, 60), reason="Not a gift style GiftBro can use yet."))
    # the same exclusion saved twice (for example two phrasings of "fragrance") is shown once
    unique: list[ProfileExclusion] = []
    for e in exclusions:
        if not any(u.excluded_as == e.excluded_as and u.kind == e.kind for u in unique):
            unique.append(e)
    exclusions = unique

    if not status.consent:
        note = f"Saved likes and dislikes are used only when memory is switched on for your account and for {label}. It is off, so only {label}'s relationship and traits are used."
    elif not status.recipient_enabled:
        note = f"Memory is on for your account but switched off for {label}, so {label}'s saved likes and dislikes are not used."
    elif not (interests or exclusions or owns):
        note = f"Memory is on for {label}, but no usable likes, dislikes or other gifting preferences are saved yet."
    else:
        note = ""
    summary = ProfileSummary(
        recipient_id=str(profile["id"]), label=label, relationship=_normal_relationship(profile.get("relationship")),
        traits=traits, interests=interests, exclusions=exclusions, already_owns=owns, styles=styles, not_used=not_used,
        memory=status, memory_note=note)
    wanted = {
        "interests": interests,
        "personality": [t.name.capitalize() for t in traits],
        "gift_style": styles,
        "excluded_categories": [e.excluded_as for e in exclusions],
        "excluded_products": owns,
    }
    return ProfileContext(summary=summary, wanted=wanted, style_sources=style_sources, style_memory=style_memory)


def refresh(old: ProfileContext, profile: dict) -> ProfileContext:
    """The same profile after something was added to it (a preference the person approved): re-read, and keep the record of what this
    conversation has already merged into the brief and set aside, so nothing is applied twice and a removal stays exact."""
    new = prepare(profile)
    new.added, new.relationship_set, new.relationship_before, new.overridden = old.added, old.relationship_set, old.relationship_before, old.overridden
    return new


def override_styles(req: Requirement, ctx: ProfileContext, explicit: set, negated: set) -> Requirement:
    """CURRENT INSTRUCTIONS COME FIRST. A saved style preference is a default, not a rule:
      * a style the person says they do NOT want this time ("even if it isn't handmade") is dropped, whoever recorded it;
      * when they ask for styles of their own ("something modern and minimalist"), a saved style PREFERENCE (from a "style" memory) is set
        aside for this conversation, so a historical preference never competes with what they just asked for.
    Traits (what the person is like), interests and exclusions are not touched. Everything set aside is recorded in `ctx.overridden`
    so the profile card says so; asking for the style again brings it back."""
    drop_style = {s.lower() for s in ctx.added.get("gift_style", [])
                  if s.lower() in negated or (explicit and s.lower() in ctx.style_memory and s.lower() not in explicit)}
    drop_personality = {p.lower() for p in ctx.added.get("personality", []) if p.lower() in negated}
    if not (drop_style or drop_personality):
        return req
    data = req.model_dump(exclude={"preferred_interests", "active_interests", "budget_label"})
    data["gift_style"] = [g for g in data["gift_style"] if g.lower() not in drop_style]
    data["personality"] = [p for p in data["personality"] if p.lower() not in drop_personality]
    for s in sorted(drop_style | drop_personality):
        note = f"style: {s}"
        if note not in ctx.overridden:
            ctx.overridden.append(note)
    return Requirement(**data)


def _merge(current: list[str], wanted: list[str], cap: int) -> tuple[list[str], list[str]]:
    have = {x.lower() for x in current}
    out, added = list(current), []
    for w in wanted:
        if w.lower() in have or len(out) >= cap:
            continue
        out.append(w)
        added.append(w)
        have.add(w.lower())
    return out, added


def apply_to_requirement(req: Requirement, ctx: ProfileContext) -> Requirement:
    """Merge the profile into the brief. Whatever the person already said stays; only genuinely new values are added and recorded."""
    data = req.model_dump(exclude={"preferred_interests", "active_interests", "budget_label"})
    ctx.added = {}
    for field_name, wanted in ctx.wanted.items():
        merged, added = _merge(list(data.get(field_name) or []), wanted, LIMITS[field_name])
        data[field_name] = merged
        ctx.added[field_name] = added
    rel = ctx.summary.relationship
    ctx.relationship_set = ctx.relationship_before = None
    if rel and data.get("relationship") != rel:
        ctx.relationship_before = data.get("relationship")
        data["relationship"] = rel
        ctx.relationship_set = rel
    return Requirement(**data)


def remove_from_requirement(req: Requirement, ctx: ProfileContext) -> Requirement:
    """Take back exactly what this profile added. Anything the person typed or edited in themselves stays."""
    data = req.model_dump(exclude={"preferred_interests", "active_interests", "budget_label"})
    for field_name, added in ctx.added.items():
        gone = {a.lower() for a in added}
        data[field_name] = [v for v in data.get(field_name) or [] if v.lower() not in gone]
    if ctx.relationship_set and data.get("relationship") == ctx.relationship_set:
        data["relationship"] = ctx.relationship_before
    return Requirement(**data)
