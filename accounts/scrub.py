"""Remove copies of remembered notes from saved wishlist items, Studio concepts, bundles and history.

GiftBro's explanations can repeat a memory ("Matches Mum's saved interest in gardening"). When that memory is withdrawn, forgotten or changed,
or its recipient is deleted, the copies go too.

What is removed or rewritten (text GiftBro GENERATED):
  * explanation lines (reasons, why, materials, steps, presentation, ways to personalise) that mention the memory, and the generated
    "saved interest" / "you saved this" lines;
  * a concept's generated description, title and component names that mention it, and a generated bundle line's category.
What is kept (the person's OWN writing): notes, titles, descriptions and component names they typed or changed, amounts, dates, priorities.
Gift NAMES from ideas and bundles ("Gardening tool set") are kept: they name the thing to buy, and removing them would destroy the item.
Whole items are never deleted here. Matching is by the memory's own words, so an explanation that mentions the same word for another reason is
removed as well: losing an explanation is the safe side of that error.
"""
from __future__ import annotations

import json
import re
from typing import Iterable, Optional

from . import textnorm
from .db import now_iso

EXPLANATIONS = ("reasons", "why", "materials", "steps", "presentation", "personalisation")
# wording that only ever comes from remembered notes (see discovery/ideas.py, studio.py, profile.py)
MEMORY_WORDING = re.compile(r"saved interest in|you saved this about|inferred from .{0,60}saved notes", re.I)
NEUTRAL = "something they love"
REMOVED_CONCEPT = "Gift concept (personal details removed)"
REMOVED_BUNDLE = "Gift bundle (personal details removed)"


class Matcher:
    def __init__(self, texts: Iterable[str], wording: bool):
        terms: set[str] = set()
        for t in texts:
            for part in [t, *textnorm.pieces(t)]:
                part = " ".join((part or "").lower().split()).strip(" .,;:!?")
                if len(part) >= 3:
                    terms.add(part)
        self.terms = sorted(terms, key=len, reverse=True)
        self.pattern = re.compile(r"(?<![a-z0-9])(?:" + "|".join(re.escape(t) for t in self.terms) + r")(?:es|s)?(?![a-z0-9])", re.I) if self.terms else None
        self.wording = wording

    def mentions(self, text) -> bool:
        if not isinstance(text, str) or not text:
            return False
        return bool((self.pattern and self.pattern.search(text)) or (self.wording and MEMORY_WORDING.search(text)))

    def neutral(self, text: str) -> str:
        return self.pattern.sub(NEUTRAL, text) if self.pattern else text


def _names(name: str) -> re.Pattern:
    return re.compile(rf"(?<![a-z0-9]){re.escape(name.strip())}(?![a-z0-9])", re.I)


def _filter(lines: list, drop) -> list:
    return [x for x in lines if not (isinstance(x, str) and drop(x))]


def _wishlist_item(row, m: Matcher, drop, owned: bool) -> Optional[dict]:
    """The columns to change for one wishlist item, or None. `owned`: the item belongs to (or came from) the recipient."""
    payload = json.loads(row["payload"]) if row["payload"] else None
    if not isinstance(payload, dict):
        return None
    before = json.dumps(payload, sort_keys=True)
    changes: dict = {}
    generated = payload.get("generated") if isinstance(payload.get("generated"), dict) else None
    for key in EXPLANATIONS:
        if isinstance(payload.get(key), list):
            payload[key] = _filter(payload[key], drop)
    if owned and row["item_type"] == "concept":
        described = payload.get("description")
        if m.mentions(described):
            del payload["description"]
            if row["description"] == described:  # unchanged generated text; a description the person rewrote differs and stays
                changes["description"] = None
        elif described is None and m.mentions(row["description"]) and generated is None:
            changes["description"] = None
        own_components = set(generated.get("components", [])) if generated else None
        for c in payload.get("components", []) if isinstance(payload.get("components"), list) else []:
            if isinstance(c, dict) and m.mentions(c.get("title")) and (own_components is None or c["title"] in own_components):
                c["title"] = m.neutral(c["title"])
        if m.mentions(row["title"]) and (generated is None or row["title"] == generated.get("title")):
            changes["title"] = REMOVED_CONCEPT
            changes["dedupe_key"] = f"concept|removed {row['id']}"
        if generated and any(m.mentions(x) for x in [generated.get("title"), *generated.get("components", [])]):
            payload.pop("generated")  # the record of what was generated is itself a copy
    if owned and isinstance(payload.get("items"), list):
        for it in payload["items"]:
            if isinstance(it, dict) and m.mentions(it.get("category")):
                it["category"] = None
    if owned and m.mentions(row["source_label"]):
        changes["source_label"] = None
    if json.dumps(payload, sort_keys=True) != before:
        changes["payload"] = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return changes or None


def _bundle(row, m: Matcher, drop, owned: bool) -> Optional[dict]:
    items = json.loads(row["items"])
    before = json.dumps(items, sort_keys=True)
    changes: dict = {}
    from_concept = any(f"“{row['name']}”" in w or f"“{row['name'][:80]}" in w for i in items if i.get("kind") == "studio" for w in i.get("why", []))
    for it in items:
        it["why"] = _filter(it.get("why", []), drop)
        if not owned:
            continue
        if m.mentions(it.get("category")):
            it["category"] = None
        generated = it.get("generated_title")
        if m.mentions(generated):
            if it.get("title") == generated:
                it["title"] = m.neutral(generated)
            it.pop("generated_title")
    if owned and from_concept and m.mentions(row["name"]):
        changes["name"] = REMOVED_BUNDLE
    if json.dumps(items, sort_keys=True) != before:
        changes["items"] = json.dumps(items, sort_keys=True)
    return changes or None


def scrub(conn, user_id: str, rid: str, recipient_name: str, memory_texts: Iterable[str], *, wording: bool) -> int:
    """Remove copies of `memory_texts` (about recipient `rid`) from this account's saved items. `wording=True` also removes every
    memory-worded explanation (used when ALL of a recipient's memory goes). Returns how many records changed. Runs in the caller's transaction.

    Items that belong to the recipient, or were made from their profile (`origin`), are cleaned fully. Any other item loses only lines that name
    the recipient and mention the memory."""
    m = Matcher(memory_texts, wording)
    if m.pattern is None and not wording:
        return 0
    named = _names(recipient_name) if recipient_name.strip() else None
    changed = 0

    def dropper(owned: bool):
        if owned:
            return m.mentions
        return lambda text: bool(named and named.search(text) and m.mentions(text))

    def apply(table: str, row, changes: Optional[dict]):
        nonlocal changed
        if changes:
            conn.execute(f"UPDATE {table} SET {', '.join(f'{k} = ?' for k in changes)}, updated_at = ? WHERE id = ? AND user_id = ?",
                         (*changes.values(), now_iso(), row["id"], user_id))
            changed += 1

    renamed: dict[str, tuple[str, str]] = {}  # wishlist id -> (generated title that went, what replaced it)
    for row in conn.execute("SELECT * FROM wishlist_items WHERE user_id = ?", (user_id,)).fetchall():
        payload = json.loads(row["payload"]) if row["payload"] else {}
        owned = row["recipient_id"] == rid or (isinstance(payload, dict) and payload.get("origin") == rid)
        changes = _wishlist_item(row, m, dropper(owned), owned)
        apply("wishlist_items", row, changes)
        if changes and "title" in changes:  # a history entry copied from this item carries the same generated title
            renamed[row["id"]] = (row["title"], changes["title"])
            changed += conn.execute("UPDATE gift_history SET title = ?, updated_at = ? WHERE user_id = ? AND wishlist_item_id = ? AND title = ?",
                                    (changes["title"], now_iso(), user_id, row["id"], row["title"][:120])).rowcount
    for row in conn.execute("SELECT * FROM bundles WHERE user_id = ?", (user_id,)).fetchall():
        owned = row["recipient_id"] == rid or any(i.get("origin") == rid for i in json.loads(row["items"]))
        apply("bundles", row, _bundle(row, m, dropper(owned), owned))
    return changed + _follow_renames(conn, user_id, renamed)


def _follow_renames(conn, user_id: str, renamed: dict) -> int:
    """A generated title that was removed may have been copied into bundles (a bundle can include a wishlist item) and into saved bundle ideas:
    those copies take the new title too. Only exact copies change; a title the person edited is left as they wrote it."""
    if not renamed:
        return 0
    by_title = {old.lower(): new for old, new in renamed.values()}
    changed = 0
    for table, column, query in (("bundles", "items", "SELECT id, items AS body FROM bundles WHERE user_id = ?"),
                                 ("wishlist_items", "payload", "SELECT id, payload AS body FROM wishlist_items WHERE user_id = ? AND item_type = 'bundle' AND payload IS NOT NULL")):
        for row in conn.execute(query, (user_id,)).fetchall():
            body = json.loads(row["body"])
            items = body if isinstance(body, list) else body.get("items") if isinstance(body, dict) else None
            dirty = False
            for it in items if isinstance(items, list) else []:
                if isinstance(it, dict) and isinstance(it.get("title"), str) and it["title"].lower() in by_title:
                    it["title"], dirty = by_title[it["title"].lower()], True
            if dirty:
                conn.execute(f"UPDATE {table} SET {column} = ?, updated_at = ? WHERE id = ? AND user_id = ?",
                             (json.dumps(body, sort_keys=True), now_iso(), row["id"], user_id))
                changed += 1
    return changed
