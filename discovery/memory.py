"""Preference learning: propose reusable recipient preferences from what the person SAID in a gifting conversation.

Strictly deterministic. This module contains patterns and dictionaries only: it never calls Gemini or any other model, never touches the
network, and imports nothing from `llm.py` (a test enforces this). Recipient memory is the most sensitive data GiftBro holds, so nothing
here is guessed.

What counts as a candidate (all of these, and only these):
  * an EXPLICIT statement ABOUT THE RECIPIENT that names something reusable:
        "she loves gardening"            -> likes     "gardening"
        "she doesn't like strong fragrances" -> dislikes  "strong fragrances"
        "she prefers handmade gifts"     -> style     "handmade"
        "she already has a Kindle"       -> owns      "kindle"
  * a direct ANSWER to the conversation's own questions "What do they enjoy?" (likes) and "How would you describe their style?" (style).

What never becomes a candidate:
  * TEMPORARY instructions for this gift ("under ₹2,000", "nothing in jewellery", "find something modern", "for her birthday");
  * INFERENCES and guesses ("she probably enjoys outdoor activities", "I think she likes tea", "maybe", questions);
  * statements about the person typing ("I love gardening") or about anyone other than the recipient;
  * health, medical and allergy information (never inferred, never proposed: see `accounts.textnorm.is_sensitive`).
When a statement is explicit but its object cannot be reduced to a short, clean phrase, it is offered as a card the person must edit
("needs_edit") rather than being saved as a guess.

Candidates are computed from the conversation's own messages, on request, for the owning account only; nothing is stored beyond the
person's own dismissals (opaque ids) in the conversation. Saving always needs the person's explicit approval of each one.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Optional

from accounts import textnorm

from . import requirements as R

KINDS = ("likes", "dislikes", "style", "owns")
MAX_WORDS = 4
MAX_CHARS = 60

_ADV = r"(?:\s+(?:also|really|absolutely|totally|truly|just|always|still|especially|particularly|very\s+much))*"
_HEDGE = re.compile(
    r"\b(probably|maybe|perhaps|might|possibly|likely|presumably|i\s+think|i\s+guess|i\s+suppose|i\s+believe|i\s+assume|i'?m\s+not\s+sure|"
    r"not\s+sure|seems?|seem\s+to|appears?|sort\s+of|kind\s+of|used\s+to|supposedly|apparently|i\s+hope|hopefully|wonder|"
    r"may\s+(?:like|enjoy|love|be|prefer)|could\s+(?:like|enjoy|love|be)|if\s+(?:she|he|they))\b|\?")
_TEMPORARY = re.compile(
    r"\b(this\s+time|this\s+year|this\s+month|this\s+week|right\s+now|at\s+the\s+moment|currently|lately|these\s+days|today|tonight|"
    r"for\s+now|for\s+this\s+(?:gift|one|occasion|birthday)|for\s+(?:her|his|their)\s+(?:birthday|anniversary|wedding))\b")
_CLAUSE_BREAK = re.compile(r" but | however | and (?=(?:she|he|they)\b)|, ?(?=(?:she|he|they)\b)")
_STYLE_FILLER = re.compile(r"\b(gifts?|presents?|things?|stuff|items?|ones?|that|are|is|to|be|kind|of|types?|sort|something|anything)\b")


@dataclass
class Candidate:
    id: str
    kind: str  # one of KINDS
    text: str  # short, lower-case; this is what would be saved (the person may edit it first)
    source: str  # "said" (an explicit statement) or "answered" (a direct answer to a question GiftBro asked)
    evidence: str  # the person's own words it came from, shown back to them
    needs_edit: bool = False  # explicit, but not reducible to a clean short phrase: the person must write it

    def as_dict(self) -> dict:
        return {"id": self.id, "kind": self.kind, "text": self.text, "source": self.source, "evidence": self.evidence, "needs_edit": self.needs_edit}


def candidate_id(kind: str, text: str) -> str:
    return hashlib.sha256(f"{kind}|{text.strip().lower()}".encode()).hexdigest()[:12]


def _subject(label: str, relationship: Optional[str]) -> str:
    """Who "she" can be: the pronouns, the recipient's label ("Mum"), and the other words for their relationship ("mom", "mother")."""
    names = {label.lower()} if label else set()
    if relationship:
        names |= {k for k, v in R.RELATIONSHIPS.items() if v == relationship.lower()} | {relationship.lower()}
    alts = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True) if n)
    return rf"(?:my\s+)?(?:she|he|they{('|' + alts) if alts else ''})"


def _patterns(subject: str) -> list[tuple[str, re.Pattern]]:
    s, a = subject, _ADV
    return [(kind, re.compile(rx)) for kind, rx in [
        ("dislikes", rf"\b{s}{a}\s+(?:dislikes?|hates?|can'?t\s+stand|can'?t\s+bear|doesn'?t\s+(?:like|enjoy|care\s+for)|does\s+not\s+(?:like|enjoy)|"
                     rf"isn'?t\s+(?:a\s+fan\s+of|into)|is\s+not\s+(?:a\s+fan\s+of|into)|avoids?)\s+(.+)$"),
        ("owns", rf"\b{s}{a}\s+already\s+(?:has|have|owns?|got)\s+(?:an?\s+|the\s+|one\s+)?(.+)$"),
        ("owns", rf"\b{s}{a}\s+owns?\s+(?:an?\s+|the\s+)?(.+)$"),
        ("owns", rf"\b{s}{a}\s+(?:has|have)\s+(?:an?\s+|the\s+)?(.+?)\s+already$"),
        ("prefers", rf"\b{s}{a}\s+(?:prefers?|would\s+rather\s+have)\s+(.+)$"),
        ("likes", rf"\b{s}{a}\s+(?:loves?|likes?|enjoys?|adores?|is\s+(?:really\s+|very\s+)?into|is\s+passionate\s+about|is\s+obsessed\s+with|"
                  rf"is\s+a\s+(?:big\s+)?fan\s+of|collects?)\s+(.+)$"),
    ]]


def _sentences(text: str) -> list[str]:
    """Whole sentences, keeping their punctuation (a question mark matters)."""
    return [s.strip() for s in re.split(r"(?<=[.!?;])\s+|\n+", text) if s and s.strip()]


def _clauses(sentence: str) -> list[str]:
    """A sentence can state several things ("she loves gardening and she dislikes perfume")."""
    # Whitespace is collapsed first, so each separator is a fixed string with one space on each side. `\s+but\s+` rescans a long run of
    # spaces from every position in it (quadratic: about 5 s for 40,000 spaces). extract() already collapses whitespace before it gets
    # here, so this makes the function safe for any caller instead of relying on that.
    parts = _CLAUSE_BREAK.split(" ".join(sentence.split()))
    return [p.strip(" .!?;,") for p in parts if p and p.strip(" .!?;,")]


def _style_words(chunk: str) -> list[str]:
    low = chunk.lower()
    found = []
    for cue, style in R.STYLE_CUES.items():
        if re.search(rf"(?<![a-z]){re.escape(cue)}", low) and style not in found:
            found.append(style)
    return found


def _trim(chunk: str) -> str:
    return textnorm.clean(chunk, MAX_CHARS).lower()


def _expecting(previous_assistant: str) -> Optional[str]:
    """The question GiftBro had just asked, if the previous assistant message ended with one of its standard questions."""
    prev = (previous_assistant or "").strip()
    for field, question, _chips in R.QUESTIONS:
        if prev.endswith(question):
            return field
    return None


def _from_sentence(sentence: str, patterns: list[tuple[str, re.Pattern]]) -> list[tuple[str, str, bool]]:
    """(kind, text, needs_edit) for each preference one explicit sentence states about the recipient."""
    out: list[tuple[str, str, bool]] = []
    low = sentence.lower().strip()
    low = re.sub(r"^(?:and|also|oh|so|well|plus|yes)\s+", "", low)
    for kind, rx in patterns:
        m = rx.search(low)
        if not m:
            continue
        chunk = m.group(1).strip()
        if kind in ("prefers", "likes"):
            styles = _style_words(chunk)
            rest = _STYLE_FILLER.sub("", re.sub("|".join(re.escape(c) for c in R.STYLE_CUES), "", chunk)).strip(" ,.&")
            if styles and not rest:  # "prefers handmade gifts": a gift STYLE
                out += [("style", s, False) for s in styles]
                break
            kind = "likes"
        items = R._split_items(chunk)
        if items:
            out += [(kind, i, False) for i in items]
        else:  # explicit, but not a clean short phrase: the person has to write it, we do not guess it
            out.append((kind, _trim(chunk), True))
        break  # one statement per sentence
    return out


def _check_item(text: str) -> bool:
    return bool(text) and len(text) <= MAX_CHARS and len(text.split()) <= MAX_WORDS


def extract(messages: list[tuple[str, str]], label: str, relationship: Optional[str]) -> tuple[list[Candidate], int]:
    """Candidates from the conversation's (role, text) messages, and how many sensitive statements were deliberately skipped."""
    subject = _subject(label, relationship)
    patterns = _patterns(subject)
    about_recipient = re.compile(rf"\b{subject}\b")
    found: dict[str, Candidate] = {}
    skipped_sensitive = 0

    def add(kind: str, text: str, source: str, evidence: str, needs_edit: bool = False) -> None:
        text = text.strip().lower()
        if not text:
            return
        cid = candidate_id(kind, text)
        if cid not in found:
            found[cid] = Candidate(cid, kind, text, source, evidence[:140], needs_edit or not _check_item(text))

    previous_assistant = ""
    for role, text in messages:
        if role != "user":
            previous_assistant = text
            continue
        text = " ".join(text.split())[:1000]
        # 1) a direct answer to a question GiftBro asked about the recipient (only the message right after the question)
        field = _expecting(previous_assistant)
        previous_assistant = ""
        if field in ("interests", "personality") and not R.SKIP_WORDS.match(text) and not _HEDGE.search(text.lower()):
            ex = R.extract(text, field)
            if textnorm.is_sensitive(text):
                skipped_sensitive += 1
            elif field == "interests":
                for i in ex.updates.get("interests", []):
                    add("likes", i, "answered", f"You answered “{text[:60]}” to “What do they enjoy?”")
            else:
                styles = list(ex.updates.get("gift_style", []))
                for w in ex.updates.get("personality", []):
                    s = R._find_word(w, R.STYLE_CUES)
                    if s and s not in styles:
                        styles.append(s)
                for s in styles:
                    add("style", s, "answered", f"You answered “{text[:60]}” to “How would you describe their style?”")
        # 2) explicit statements about the recipient, sentence by sentence
        for sentence in _sentences(text):
            low = sentence.lower()
            # A question, a guess ("I think", "probably", "I'm not sure but ...") or something for THIS time is judged on the WHOLE
            # sentence, so a hedge can never be split away from the claim it qualifies.
            if _HEDGE.search(low) or _TEMPORARY.search(low):
                continue
            sensitive = textnorm.is_sensitive(sentence)
            clause_hits = [(c, _from_sentence(c, patterns)) for c in _clauses(sentence)]
            if sensitive:
                # Health, medical and allergy details are never proposed. If the sentence reads as a statement about the recipient it is
                # COUNTED, so the person can be told something was deliberately held back.
                if any(hits for _, hits in clause_hits) or about_recipient.search(low):
                    skipped_sensitive += 1
                continue
            for clause, hits in clause_hits:
                for kind, item, needs_edit in hits:
                    add(kind, item, "said", clause, needs_edit)
    return list(found.values()), skipped_sensitive


def normalize_for_save(kind: str, text: str) -> str:
    """What may be saved. Raises ValueError(code, message) with a person-readable message. Used by the approval endpoint, so a candidate
    the person EDITED is held to exactly the same rules as one they accepted as proposed."""
    if kind not in KINDS:
        raise ValueError("invalid_memory", "That kind of detail can't be saved from a conversation.")
    cleaned = textnorm.clean(text, 120).lower()
    if not cleaned:
        raise ValueError("invalid_text", "Write what to remember.")
    if textnorm.is_sensitive(cleaned):
        raise ValueError("sensitive", "Health and allergy details are never saved from a conversation. You can add them in your dashboard yourself.")
    if kind == "style":
        styles = _style_words(cleaned)
        if not styles:
            raise ValueError("invalid_style", "That isn't a gift style GiftBro understands yet. Try one like handmade, practical, minimalist or romantic.")
        return styles[0]
    if not _check_item(cleaned):
        raise ValueError("too_long", f"Keep it to a few words (at most {MAX_WORDS}), for example “gardening” or “strong fragrances”.")
    return cleaned


def temporary_items(req, profile=None) -> list[str]:
    """What this conversation asks for THIS time. Shown so the person can see it is not what gets remembered. Nothing in this list is ever
    a candidate: a budget, an occasion, a retailer, a price preference or something said for this gift only belongs to this gift."""
    out: list[str] = []
    if req.budget_label:
        out.append(f"Budget: {req.budget_label}")
    if req.occasion:
        out.append(f"Occasion: {req.occasion}")
    from_profile = {k: {v.lower() for v in profile.added.get(k, [])} for k in ("excluded_categories", "gift_style")} if profile else {}
    out += [f"Avoiding for now: {e}" for e in req.excluded_categories if e.lower() not in from_profile.get("excluded_categories", set())]
    out += [f"Avoiding brand: {b}" for b in req.excluded_brands]
    out += [f"Style asked for: {s}" for s in req.gift_style if s.lower() not in from_profile.get("gift_style", set())]
    if req.novelty == "unusual":
        out.append("Something unusual")
    if req.price_preference != "any":
        out.append(f"Price: {req.price_preference}")
    if req.only_retailers:
        out.append("Only on: " + ", ".join(req.only_retailers))
    return out


def payload(state, raw: dict) -> dict:
    """Everything the review card needs, for the conversation's chosen recipient. `raw` is `Accounts.discovery_profile(...)`, read fresh
    for THIS account (ownership enforced there), so consent and what is already saved are never stale."""
    from . import profile as profile_mod  # local: profile imports accounts, memory must stay importable on its own

    ctx = profile_mod.prepare(raw)
    mem = raw["memory"]
    enabled = bool(mem["used"])  # BOTH the account-level consent and this recipient's own switch
    saved = list(raw["memories"])  # empty unless memory is enabled
    out = {
        "available": True,
        "label": ctx.label,
        "memory": {"consent": bool(mem["consent"]), "recipient_enabled": bool(mem["recipient_enabled"]), "enabled": enabled},
        "note": "" if enabled else ctx.summary.memory_note,
        "dismissed": state.memory_section_dismissed,
        "already_saved": [{"kind": m["kind"], "text": m["text"]} for m in saved],
        "temporary": temporary_items(state.requirement, state.profile),
        "candidates": [], "conflicts": [], "skipped_sensitive": 0,
    }
    if enabled:
        out.update(review([(m.role, m.text) for m in state.messages], label=ctx.label, relationship=ctx.summary.relationship,
                          saved=saved, dismissed=state.memory_dismissed, section_dismissed=state.memory_section_dismissed))
    return out


def review(messages: list[tuple[str, str]], *, label: str, relationship: Optional[str], saved: list[dict], dismissed: set[str],
           section_dismissed: bool) -> dict:
    """The reviewable proposal: new candidates, what is already saved, and anything held back. Pure; reads nothing else."""
    cands, skipped = extract(messages, label, relationship)
    have: dict[str, set[str]] = {k: set() for k in ("likes", "dislikes", "style", "owns", "allergy")}
    for m in saved:
        have.setdefault(m["kind"], set()).update(textnorm.pieces(m["text"]))
        if m["kind"] == "style":  # "Practical and minimalist" names two styles
            have["style"].update(_style_words(m["text"]))
    fresh: list[Candidate] = []
    conflicts: list[dict] = []
    for c in cands:
        if c.id in dismissed:
            continue
        if c.text in have.get(c.kind, set()):
            continue  # already saved: never proposed again
        opposite = {"likes": "dislikes", "dislikes": "likes"}.get(c.kind)
        if opposite and c.text in have.get(opposite, set()):
            conflicts.append({"text": c.text, "kind": c.kind, "saved_kind": opposite})
            continue  # contradicts something saved: held back, never overwrites it
        fresh.append(c)
    return {
        "candidates": [] if section_dismissed else [c.as_dict() for c in fresh],
        "conflicts": [] if section_dismissed else conflicts,
        "skipped_sensitive": 0 if section_dismissed else skipped,
    }
