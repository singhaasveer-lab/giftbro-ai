"""Gift history, the unified wishlist and saved bundles (account database, migration v4).

GiftBro holds NO retailer data: no products, prices, links, ratings or availability. So nothing here can be mistaken for a verified listing.

Rules enforced here:
  * Every query filters on `user_id`. A recipient, gift, wishlist item or bundle that belongs to someone else is a 404, exactly like a missing one.
  * A wishlist item is an IDEA, a MANUAL entry, a Gift Studio CONCEPT or a BUNDLE, and says which. Commercial fields cannot be stored at all
    (the table has no such columns, and a payload that tries to carry one is refused).
  * A gift is only ever "purchased" or "given" through an explicit action by the person: moving a wishlist item into the history is a deliberate call.
  * Money appears in exactly two ways and they are never merged: an amount the PERSON typed (a gift's manual amount; a bundle item's own price or
    confirmed amount) and an allocation GiftBro SUGGESTED (a share of a budget). An allocation is never a price. Bundle totals are always
    recomputed here from the stored numbers, never trusted from the client.
"""
from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
import uuid
from datetime import date
from typing import Any, Optional

import security

from .db import now_iso
from .errors import AccountError

GIFT_STATUSES = ("considering", "planned", "purchased", "given")
ITEM_TYPES = ("idea", "manual", "concept", "bundle")
PRIORITIES = ("low", "medium", "high")
MAX_GIFTS_PER_RECIPIENT = 500
MAX_WISHLIST_ITEMS = 500
MAX_BUNDLES = 100
MAX_MONEY_MINOR = 10_000_000 * 100  # ₹1 crore, in paise: a sanity ceiling on anything typed or suggested
PAYLOAD_LIMIT = 20_000
# Keys that would turn an idea, concept or bundle into something that looks like a retailer listing. They are refused anywhere in a payload.
_COMMERCIAL_KEYS = {"price", "price_minor", "verified_price", "url", "product_url", "link", "retailer", "provider", "provider_item_id", "availability",
                    "rating", "reviews", "image_url", "image", "asin", "sku", "affiliate", "affiliate_url", "buy_url"}
SORTS = {
    "newest": "w.created_at DESC",
    "oldest": "w.created_at ASC",
    "title": "w.title COLLATE NOCASE ASC",
    "priority": "CASE w.priority WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, w.created_at DESC",
}


def _id() -> str:
    return uuid.uuid4().hex


def _text(value: Any, limit: int, *, required: bool = False, label: str = "This") -> Optional[str]:
    out = security.clean_text(str(value), limit) if value is not None else ""
    if required and not out:
        raise AccountError(422, "invalid_input", f"{label} must not be blank.")
    return out or None


def _date(value: Any) -> Optional[str]:
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(str(value)).isoformat()
    except ValueError:
        raise AccountError(422, "invalid_date", "Use a real date in the form YYYY-MM-DD.") from None


def _money(value: Any, label: str) -> Optional[int]:
    """An amount in paise that the PERSON typed (or a suggested allocation). Whole, non-negative, bounded."""
    if value is None or value == "":
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0 or value > MAX_MONEY_MINOR:
        raise AccountError(422, "invalid_amount", f"{label} must be a whole, non-negative amount in paise.")
    return value


def _https(value: Any, label: str) -> Optional[str]:
    if value in (None, ""):
        return None
    v = str(value).strip()
    if len(v) > 500 or not v.lower().startswith("https://") or re.search(r"[\s<>\"']", v):
        raise AccountError(422, "invalid_url", f"{label} must be an https link.")
    return v


def _check_payload(node: Any, depth: int = 0) -> None:
    if depth > 6:
        raise AccountError(422, "invalid_payload", "That is nested too deeply.")
    if isinstance(node, dict):
        for k, v in node.items():
            if str(k).lower() in _COMMERCIAL_KEYS:
                raise AccountError(422, "commercial_data_not_allowed", "Gift ideas, concepts and bundles cannot carry retailer prices, links or listings.")
            _check_payload(v, depth + 1)
    elif isinstance(node, list):
        for v in node:
            _check_payload(v, depth + 1)


def _payload(value: Any) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, (dict, list)):
        raise AccountError(422, "invalid_payload", "The details must be a JSON object.")
    _check_payload(value)
    out = json.dumps(value, sort_keys=True, separators=(",", ":"))
    if len(out) > PAYLOAD_LIMIT:
        raise AccountError(422, "invalid_payload", "That is too large to save.")
    return out


# ------------------------------------------------------------------------------------------------------------ wishlist
def dedupe_key(item_type: str, title: str) -> str:
    """Titles that differ only by case, spacing or punctuation are the same item, in any language: letters, accents/vowel signs and digits
    count. A title made only of symbols (an emoji) is compared as written."""
    text = unicodedata.normalize("NFKC", title).casefold()
    words = "".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in text).split()
    return f"{item_type}|" + (" ".join(words) or " ".join(text.split()))


def _wish(r) -> dict:
    labels = {"idea": "Gift idea", "manual": "Your own entry", "concept": "Gift Studio concept", "bundle": "Gift bundle"}
    payload = json.loads(r["payload"]) if r["payload"] else None
    return {"id": r["id"], "item_type": r["item_type"], "type_label": labels[r["item_type"]], "title": r["title"], "description": r["description"],
            "category": r["category"], "occasion": r["occasion"], "priority": r["priority"], "note": r["note"], "status": r["status"],
            "recipient_id": r["recipient_id"], "source_label": r["source_label"], "payload": payload,
            "created_at": r["created_at"], "updated_at": r["updated_at"]}


def _owned_recipient(acc, conn, user_id: str, rid: Optional[str]) -> Optional[str]:
    if rid in (None, ""):
        return None
    acc._recipient_row(conn, user_id, rid)  # 404 for someone else's recipient
    return rid


def add_wishlist(acc, user_id: str, d: dict, *, origin: Optional[str] = None) -> dict:
    """`origin` (server-side only) is the recipient whose profile produced the content, when that differs from the one it is saved for."""
    kind = d.get("item_type")
    if kind not in ITEM_TYPES:
        raise AccountError(422, "invalid_input", "An item is an idea, your own entry, a Gift Studio concept or a bundle.")
    title = _text(d.get("title"), 160, required=True, label="The title")
    priority = d.get("priority") or "medium"
    if priority not in PRIORITIES:
        raise AccountError(422, "invalid_input", "Priority is low, medium or high.")
    content = d.get("payload")
    if isinstance(content, dict):
        content = {k: v for k, v in content.items() if k != "origin"}  # never client-chosen
    payload = _payload(content)
    with acc._db() as conn:
        rid = _owned_recipient(acc, conn, user_id, d.get("recipient_id"))
        source = _owned_recipient(acc, conn, user_id, origin) or rid
        if payload is not None and source and isinstance(content, dict):
            payload = _payload({**content, "origin": source})
        if conn.execute("SELECT COUNT(*) FROM wishlist_items WHERE user_id = ?", (user_id,)).fetchone()[0] >= MAX_WISHLIST_ITEMS:
            raise AccountError(409, "limit_reached", "Your wishlist is full.")
        wid, now = _id(), now_iso()
        try:
            conn.execute(
                "INSERT INTO wishlist_items(id, user_id, recipient_id, item_type, title, description, category, occasion, priority, note, status, source_label, payload, dedupe_key, created_at, updated_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,'saved',?,?,?,?,?)",
                (wid, user_id, rid, kind, title, _text(d.get("description"), 1000), _text(d.get("category"), 60), _text(d.get("occasion"), 60), priority,
                 _text(d.get("note"), 500), _text(d.get("source_label"), 160), payload, dedupe_key(kind, title), now, now))
        except sqlite3.IntegrityError:
            raise AccountError(409, "duplicate", "That is already on your wishlist.") from None
        acc._audit(conn, user_id, "wishlist_added", "wishlist", wid)
        return _wish(conn.execute("SELECT * FROM wishlist_items WHERE id = ?", (wid,)).fetchone())


def list_wishlist(acc, user_id: str, *, recipient_id: Optional[str] = None, item_type: Optional[str] = None, occasion: Optional[str] = None,
                  category: Optional[str] = None, priority: Optional[str] = None, status: Optional[str] = None, q: Optional[str] = None,
                  sort: str = "newest") -> list[dict]:
    where, args = ["w.user_id = ?"], [user_id]
    if recipient_id == "none":
        where.append("w.recipient_id IS NULL")
    elif recipient_id:
        where.append("w.recipient_id = ?")
        args.append(recipient_id)
    for col, val, allowed in (("item_type", item_type, ITEM_TYPES), ("priority", priority, PRIORITIES), ("status", status, ("saved", "purchased"))):
        if val in allowed:
            where.append(f"w.{col} = ?")
            args.append(val)
    for col, val in (("occasion", occasion), ("category", category)):
        if val:
            where.append(f"w.{col} = ? COLLATE NOCASE")
            args.append(val)
    if q:
        like = "%" + re.sub(r"([\\%_])", r"\\\1", q.strip().lower()[:80]) + "%"
        where.append("(" + " OR ".join(f"lower(COALESCE(w.{c},'')) LIKE ? ESCAPE '\\'" for c in ("title", "note", "category", "description", "occasion")) + ")")
        args += [like] * 5
    with acc._db() as conn:
        return [_wish(r) for r in conn.execute(f"SELECT w.* FROM wishlist_items w WHERE {' AND '.join(where)} ORDER BY {SORTS.get(sort, SORTS['newest'])}", args)]


def get_wishlist_item(acc, user_id: str, wid: str) -> dict:
    with acc._db() as conn:
        r = conn.execute("SELECT * FROM wishlist_items WHERE id = ? AND user_id = ?", (wid, user_id)).fetchone()
        if not r:
            raise AccountError(404, "not_found", "Not found.")
        return _wish(r)


def update_wishlist(acc, user_id: str, wid: str, d: dict) -> dict:
    with acc._db() as conn:
        row = conn.execute("SELECT * FROM wishlist_items WHERE id = ? AND user_id = ?", (wid, user_id)).fetchone()
        if not row:
            raise AccountError(404, "not_found", "Not found.")
        fields: dict[str, Any] = {}
        if "title" in d:
            fields["title"] = _text(d["title"], 160, required=True, label="The title")
            fields["dedupe_key"] = dedupe_key(row["item_type"], fields["title"])
        for k, n in (("description", 1000), ("category", 60), ("occasion", 60), ("note", 500)):
            if k in d:
                fields[k] = _text(d[k], n)
        if "priority" in d:
            if d["priority"] not in PRIORITIES:
                raise AccountError(422, "invalid_input", "Priority is low, medium or high.")
            fields["priority"] = d["priority"]
        if "recipient_id" in d:
            fields["recipient_id"] = _owned_recipient(acc, conn, user_id, d["recipient_id"])
        if "status" in d:
            if d["status"] not in ("saved", "purchased"):
                raise AccountError(422, "invalid_input", "Status is saved or purchased.")
            fields["status"] = d["status"]
        if fields:
            try:
                conn.execute(f"UPDATE wishlist_items SET {', '.join(f'{k} = ?' for k in fields)}, updated_at = ? WHERE id = ?", (*fields.values(), now_iso(), wid))
            except sqlite3.IntegrityError:
                raise AccountError(409, "duplicate", "That is already on your wishlist for this recipient.") from None
        return _wish(conn.execute("SELECT * FROM wishlist_items WHERE id = ?", (wid,)).fetchone())


def delete_wishlist(acc, user_id: str, wid: str) -> None:
    with acc._db() as conn:
        if not conn.execute("DELETE FROM wishlist_items WHERE id = ? AND user_id = ?", (wid, user_id)).rowcount:
            raise AccountError(404, "not_found", "Not found.")


# ------------------------------------------------------------------------------------------------------------ gift history
def _gift(r) -> dict:
    return {"id": r["id"], "recipient_id": r["recipient_id"], "title": r["title"], "category": r["category"], "status": r["status"],
            "occasion": r["occasion"], "event_date": r["event_date"], "note": r["note"], "amount_minor": r["amount_minor"],
            "amount_label": "Entered by you" if r["amount_minor"] is not None else None, "image_url": r["image_url"],
            "wishlist_item_id": r["wishlist_item_id"], "created_at": r["created_at"], "updated_at": r["updated_at"]}


def _owned_wishlist(conn, user_id: str, wid: Optional[str]) -> Optional[str]:
    if wid in (None, ""):
        return None
    if not conn.execute("SELECT 1 FROM wishlist_items WHERE id = ? AND user_id = ?", (wid, user_id)).fetchone():
        raise AccountError(404, "not_found", "Not found.")
    return wid


def list_gifts(acc, user_id: str, rid: Optional[str] = None, *, status: Optional[str] = None, occasion: Optional[str] = None, q: Optional[str] = None) -> list[dict]:
    """The gift history, newest first (undated entries last). Optionally one recipient's, or filtered. Ownership enforced on every row."""
    where, args = ["g.user_id = ?"], [user_id]
    with acc._db() as conn:
        if rid:
            acc._recipient_row(conn, user_id, rid)
            where.append("g.recipient_id = ?")
            args.append(rid)
        if status in GIFT_STATUSES:
            where.append("g.status = ?")
            args.append(status)
        if occasion:
            where.append("g.occasion = ? COLLATE NOCASE")
            args.append(occasion)
        if q:
            like = "%" + re.sub(r"([\\%_])", r"\\\1", q.strip().lower()[:80]) + "%"
            where.append("(" + " OR ".join(f"lower(COALESCE(g.{c},'')) LIKE ? ESCAPE '\\'" for c in ("title", "note", "category", "occasion")) + ")")
            args += [like] * 4
        return [_gift(r) for r in conn.execute(
            f"SELECT g.* FROM gift_history g WHERE {' AND '.join(where)} ORDER BY (g.event_date IS NULL), g.event_date DESC, g.created_at DESC", args)]


def add_gift(acc, user_id: str, rid: str, d: dict) -> dict:
    title = _text(d.get("title"), 120, required=True, label="The gift")
    status = d.get("status", "considering")
    if status not in GIFT_STATUSES:
        raise AccountError(422, "invalid_status", "Status must be considering, planned, purchased or given.")
    with acc._db() as conn:
        acc._recipient_row(conn, user_id, rid)
        if conn.execute("SELECT COUNT(*) FROM gift_history WHERE recipient_id = ?", (rid,)).fetchone()[0] >= MAX_GIFTS_PER_RECIPIENT:
            raise AccountError(409, "limit_reached", "This recipient has the maximum number of recorded gifts.")
        gid, now = _id(), now_iso()
        conn.execute(
            "INSERT INTO gift_history(id, user_id, recipient_id, title, category, status, occasion, event_date, note, amount_minor, image_url, wishlist_item_id, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (gid, user_id, rid, title, _text(d.get("category"), 60), status, _text(d.get("occasion"), 60), _date(d.get("event_date")), _text(d.get("note"), 500),
             _money(d.get("amount_minor"), "The amount"), _https(d.get("image_url"), "The image"), _owned_wishlist(conn, user_id, d.get("wishlist_item_id")), now, now))
        acc._audit(conn, user_id, "gift_recorded", "recipient", rid)  # an action, never the content
        return _gift(conn.execute("SELECT * FROM gift_history WHERE id = ?", (gid,)).fetchone())


def update_gift(acc, user_id: str, gid: str, d: dict) -> dict:
    with acc._db() as conn:
        row = conn.execute("SELECT * FROM gift_history WHERE id = ? AND user_id = ?", (gid, user_id)).fetchone()
        if not row:
            raise AccountError(404, "not_found", "Not found.")
        fields: dict[str, Any] = {}
        if "title" in d:
            fields["title"] = _text(d["title"], 120, required=True, label="The gift")
        if "status" in d:
            if d["status"] not in GIFT_STATUSES:
                raise AccountError(422, "invalid_status", "Status must be considering, planned, purchased or given.")
            fields["status"] = d["status"]
        if "event_date" in d:
            fields["event_date"] = _date(d["event_date"])
        if "amount_minor" in d:
            fields["amount_minor"] = _money(d["amount_minor"], "The amount")
        if "image_url" in d:
            fields["image_url"] = _https(d["image_url"], "The image")
        if "wishlist_item_id" in d:
            fields["wishlist_item_id"] = _owned_wishlist(conn, user_id, d["wishlist_item_id"])
        for k, n in (("category", 60), ("occasion", 60), ("note", 500)):
            if k in d:
                fields[k] = _text(d[k], n)
        if fields:
            conn.execute(f"UPDATE gift_history SET {', '.join(f'{k} = ?' for k in fields)}, updated_at = ? WHERE id = ?", (*fields.values(), now_iso(), gid))
        return _gift(conn.execute("SELECT * FROM gift_history WHERE id = ?", (gid,)).fetchone())


def delete_gift(acc, user_id: str, gid: str) -> None:
    with acc._db() as conn:
        if not conn.execute("DELETE FROM gift_history WHERE id = ? AND user_id = ?", (gid, user_id)).rowcount:
            raise AccountError(404, "not_found", "Not found.")


def wishlist_to_history(acc, user_id: str, wid: str, d: dict) -> dict:
    """The explicit "I bought it / I gave it" action: record a wishlist item in the gift history. Nothing else ever does this."""
    status = d.get("status")
    if status not in GIFT_STATUSES:
        raise AccountError(422, "invalid_status", "Choose whether it is planned, purchased or given.")
    with acc._db() as conn:
        item = conn.execute("SELECT * FROM wishlist_items WHERE id = ? AND user_id = ?", (wid, user_id)).fetchone()
        if not item:
            raise AccountError(404, "not_found", "Not found.")
        rid = d.get("recipient_id") or item["recipient_id"]
        if not rid:
            raise AccountError(422, "recipient_required", "Choose which recipient this gift is for.")
        acc._recipient_row(conn, user_id, rid)
        gid, now = _id(), now_iso()
        conn.execute(
            "INSERT INTO gift_history(id, user_id, recipient_id, title, category, status, occasion, event_date, note, amount_minor, image_url, wishlist_item_id, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (gid, user_id, rid, item["title"], item["category"], status, _text(d.get("occasion"), 60) or item["occasion"], _date(d.get("event_date")),
             _text(d.get("note"), 500) or item["note"], _money(d.get("amount_minor"), "The amount"), None, wid, now, now))
        if status in ("purchased", "given"):
            conn.execute("UPDATE wishlist_items SET status = 'purchased', updated_at = ? WHERE id = ?", (now, wid))
        acc._audit(conn, user_id, "gift_recorded", "recipient", rid)
        return _gift(conn.execute("SELECT * FROM gift_history WHERE id = ?", (gid,)).fetchone())


def history_for_discovery(acc, user_id: str, rid: str) -> list[dict]:
    """What discovery may use to notice a repeat: title, status and date of gifts the person recorded as planned, purchased or given (never merely
    "considering"). Ownership enforced; someone else's recipient is a 404."""
    with acc._db() as conn:
        acc._recipient_row(conn, user_id, rid)
        return [{"title": r["title"], "category": r["category"], "status": r["status"], "event_date": r["event_date"]} for r in conn.execute(
            "SELECT title, category, status, event_date FROM gift_history WHERE recipient_id = ? AND user_id = ? AND status IN ('planned','purchased','given') "
            "ORDER BY (event_date IS NULL), event_date DESC, created_at DESC LIMIT 200", (rid, user_id))]


# ------------------------------------------------------------------------------------------------------------ bundles
def clean_bundle_items(items: Any, size: int) -> list[dict]:
    """Validate a bundle's items. Each has a kind (idea, wishlist, custom or studio), a title, why, and THREE separate amounts, none a price:
    `allocation_minor` (what GiftBro suggested setting aside), `own_price_minor` (what the person entered) and `confirmed_minor` (what they
    say they actually paid). Anything else, in particular a link or a retailer, is refused."""
    if not isinstance(items, list) or not 1 <= len(items) <= 12:
        raise AccountError(422, "invalid_input", "A bundle has between 1 and 12 gifts.")
    out = []
    for it in items:
        if not isinstance(it, dict):
            raise AccountError(422, "invalid_input", "Each gift needs a title and an amount.")
        _check_payload(it)
        kind = it.get("kind", "idea")
        if kind not in ("idea", "wishlist", "custom", "studio"):
            raise AccountError(422, "invalid_input", "Unknown kind of gift.")
        reasons = it.get("why") or []
        if not isinstance(reasons, list):
            raise AccountError(422, "invalid_input", "The reasons for a gift must be a list.")
        why = [t for t in (_text(w, 200) for w in reasons[:4]) if t]
        extra = {}
        generated = _text(it.get("generated_title"), 120)
        if generated:
            extra["generated_title"] = generated  # what GiftBro wrote, so a later privacy clean-up leaves the person's own wording alone
        out.append({**extra, "kind": kind, "title": _text(it.get("title"), 120, required=True, label="Each gift"), "category": _text(it.get("category"), 60), "why": why,
                    "allocation_minor": _money(it.get("allocation_minor"), "The suggested amount") or 0, "own_price_minor": _money(it.get("own_price_minor"), "The price"),
                    "confirmed_minor": _money(it.get("confirmed_minor"), "The confirmed amount"),
                    "wishlist_item_id": it.get("wishlist_item_id") if isinstance(it.get("wishlist_item_id"), str) and len(it["wishlist_item_id"]) <= 64 else None})
    return out


def bundle_totals(items: list[dict], budget_minor: int) -> dict:
    """The arithmetic, always recomputed. Each gift is counted at the MOST specific amount that exists: what the person confirmed paying, else
    the price they entered, else GiftBro's suggested allocation. The three are also totalled separately so they are never confused."""
    def effective(i):
        for k in ("confirmed_minor", "own_price_minor", "allocation_minor"):
            if i.get(k) is not None:
                return i[k], {"confirmed_minor": "confirmed", "own_price_minor": "your price", "allocation_minor": "suggested"}[k]
        return 0, "suggested"
    total, basis = 0, []
    for i in items:
        v, b = effective(i)
        total += v
        basis.append(b)
    suggested = sum(i["allocation_minor"] for i in items)
    own = sum(i["own_price_minor"] for i in items if i.get("own_price_minor") is not None)
    confirmed = sum(i["confirmed_minor"] for i in items if i.get("confirmed_minor") is not None)
    over = max(0, total - budget_minor)
    return {"budget_minor": budget_minor, "total_minor": total, "suggested_total_minor": suggested, "own_prices_total_minor": own,
            "confirmed_total_minor": confirmed, "basis": basis, "within_budget": total <= budget_minor, "over_by_minor": over,
            "remaining_minor": max(0, budget_minor - total),
            "note": ("The total counts each gift at the amount you confirmed, else the price you entered, else GiftBro's suggested share of your budget. "
                     "Suggested amounts are estimates, not prices.")}


def _bundle(r, with_items: bool = True) -> dict:
    items = json.loads(r["items"])
    out = {"id": r["id"], "recipient_id": r["recipient_id"], "name": r["name"], "occasion": r["occasion"], "budget_minor": r["budget_minor"], "size": r["size"],
           "item_count": len(items), "created_at": r["created_at"], "updated_at": r["updated_at"]}
    if with_items:
        out["items"] = items
        out["totals"] = bundle_totals(items, r["budget_minor"])
    return out


def add_bundle(acc, user_id: str, *, recipient_id: Optional[str], name: str, occasion: Optional[str], budget_minor: int, items: Any) -> dict:
    name = _text(name, 80, required=True, label="The name")
    budget = _money(budget_minor, "The budget")
    if budget is None:
        raise AccountError(422, "invalid_amount", "Set a budget.")
    clean = clean_bundle_items(items, len(items) if isinstance(items, list) else 0)
    with acc._db() as conn:
        rid = _owned_recipient(acc, conn, user_id, recipient_id)
        if conn.execute("SELECT COUNT(*) FROM bundles WHERE user_id = ?", (user_id,)).fetchone()[0] >= MAX_BUNDLES:
            raise AccountError(409, "limit_reached", "You have the maximum number of saved bundles.")
        bid, now = _id(), now_iso()
        for it in clean:
            if rid:
                it["origin"] = rid
        conn.execute("INSERT INTO bundles(id, user_id, recipient_id, name, occasion, budget_minor, size, items, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                     (bid, user_id, rid, name, _text(occasion, 60), budget, len(clean), json.dumps(clean, sort_keys=True), now, now))
        acc._audit(conn, user_id, "bundle_saved", "bundle", bid)
        return _bundle(conn.execute("SELECT * FROM bundles WHERE id = ?", (bid,)).fetchone())


def list_bundles(acc, user_id: str) -> list[dict]:
    with acc._db() as conn:
        return [_bundle(r, with_items=False) for r in conn.execute("SELECT * FROM bundles WHERE user_id = ? ORDER BY created_at DESC", (user_id,))]


def get_bundle(acc, user_id: str, bid: str) -> dict:
    with acc._db() as conn:
        r = conn.execute("SELECT * FROM bundles WHERE id = ? AND user_id = ?", (bid, user_id)).fetchone()
        if not r:
            raise AccountError(404, "not_found", "Not found.")
        return _bundle(r)


def update_bundle(acc, user_id: str, bid: str, d: dict) -> dict:
    """Rename, change the budget, or replace the gifts of a saved bundle. Totals are recomputed from what is stored."""
    with acc._db() as conn:
        r = conn.execute("SELECT * FROM bundles WHERE id = ? AND user_id = ?", (bid, user_id)).fetchone()
        if not r:
            raise AccountError(404, "not_found", "Not found.")
        fields: dict[str, Any] = {}
        if "name" in d:
            fields["name"] = _text(d["name"], 80, required=True, label="The name")
        if "occasion" in d:
            fields["occasion"] = _text(d["occasion"], 60)
        if "budget_minor" in d:
            fields["budget_minor"] = _money(d["budget_minor"], "The budget")
            if fields["budget_minor"] is None:
                raise AccountError(422, "invalid_amount", "Set a budget.")
        if "items" in d:
            clean = clean_bundle_items(d["items"], r["size"])
            before = {i["title"]: i.get("origin") for i in json.loads(r["items"])}
            for it in clean:
                source = before.get(it["title"]) or r["recipient_id"]
                if source:
                    it["origin"] = source
            fields["items"], fields["size"] = json.dumps(clean, sort_keys=True), len(clean)
        if "recipient_id" in d:
            fields["recipient_id"] = _owned_recipient(acc, conn, user_id, d["recipient_id"])
        if fields:
            conn.execute(f"UPDATE bundles SET {', '.join(f'{k} = ?' for k in fields)}, updated_at = ? WHERE id = ?", (*fields.values(), now_iso(), bid))
        return _bundle(conn.execute("SELECT * FROM bundles WHERE id = ?", (bid,)).fetchone())


def duplicate_bundle(acc, user_id: str, bid: str, name: Optional[str] = None) -> dict:
    """A copy to modify, leaving the original untouched."""
    src = get_bundle(acc, user_id, bid)
    return add_bundle(acc, user_id, recipient_id=src["recipient_id"], name=(name or f"{src['name']} (copy)")[:80], occasion=src["occasion"],
                      budget_minor=src["budget_minor"], items=src["items"])


def delete_bundle(acc, user_id: str, bid: str) -> None:
    with acc._db() as conn:
        if not conn.execute("DELETE FROM bundles WHERE id = ? AND user_id = ?", (bid, user_id)).rowcount:
            raise AccountError(404, "not_found", "Not found.")


def export_all(acc, user_id: str) -> dict:
    """Everything gifting-related for the account export. Read-only."""
    with acc._db() as conn:
        return {
            "gift_history": [_gift(r) for r in conn.execute("SELECT * FROM gift_history WHERE user_id = ? ORDER BY created_at", (user_id,))],
            "wishlist": [_wish(r) for r in conn.execute("SELECT * FROM wishlist_items WHERE user_id = ? ORDER BY created_at", (user_id,))],
            "bundles": [_bundle(r) for r in conn.execute("SELECT * FROM bundles WHERE user_id = ? ORDER BY created_at", (user_id,))],
        }
