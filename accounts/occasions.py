"""Gift calendar: occasions, recurring dates and in-app reminders (account database, migration v5).

Rules enforced here:
  * Dates are DATE-ONLY. An occurrence is a calendar date, never a moment in time, so no timezone can move a birthday.
  * A recurring occasion on 29 February is marked on 28 February in years that are not leap years.
  * Every query filters on `user_id`; someone else's occasion or recipient is a 404, exactly like a missing one.
  * A saved birthday is used ONLY when the person asked for it (an occasion with source `recipient_birthday`). It stores no date of its own, so
    changing or removing the birthday on the recipient changes or stops the occasion.
  * Reminders are shown inside the app only, and only while the account's `reminders` consent is on. Nothing is sent anywhere. There is at most
    ONE reminder per occasion per occurrence (its date), whatever number of intervals is selected.
"""
from __future__ import annotations

import calendar
import json
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional

import security

from .db import now_iso
from .errors import AccountError

KINDS = ("birthday", "anniversary", "festival", "milestone", "custom")
INTERVALS = (30, 14, 7, 3, 1)  # days before
ACTIONS = ("handled", "unhandled", "dismiss", "snooze")
MAX_OCCASIONS = 500
MAX_SNOOZE_DAYS = 30


# ------------------------------------------------------------------------------------------------------------ pure date rules
def occurrence_in(year: int, month: int, day: int) -> date:
    if month == 2 and day == 29 and not calendar.isleap(year):
        return date(year, 2, 28)
    return date(year, month, day)


def next_occurrence(month: int, day: int, year: Optional[int], recurring: bool, today: date) -> Optional[date]:
    """The first date on or after `today`. A one-time occasion has only its own date. A recurring one never occurs before its first date."""
    if not recurring:
        if year is None:
            return None
        d = occurrence_in(year, month, day)
        return d if d >= today else None
    base = max(today, occurrence_in(year, month, day)) if year else today
    for y in (base.year, base.year + 1):
        c = occurrence_in(y, month, day)
        if c >= base:
            return c
    return None


def is_occurrence(month: int, day: int, year: Optional[int], recurring: bool, d: date) -> bool:
    if not recurring:
        return year is not None and d == occurrence_in(year, month, day)
    return d == occurrence_in(d.year, month, day) and (year is None or d >= occurrence_in(year, month, day))


def due_stage(days_left: int, intervals: list[int]) -> Optional[int]:
    """The reminder that is current `days_left` days before: the smallest chosen interval that has been reached (on the day itself, the
    smallest of all). None before the first one."""
    reached = [i for i in intervals if i >= days_left >= 0]
    return min(reached) if reached else None


def resolve_today(client: Optional[str], now: Optional[datetime] = None) -> date:
    """The person's own calendar date, as their browser reports it. A local date is never more than a day away from the UTC date, so anything
    further off (or unreadable) is ignored and the server's UTC date is used."""
    utc = (now or datetime.now(timezone.utc)).date()
    if client:
        try:
            d = date.fromisoformat(client)
        except ValueError:
            return utc
        if abs((d - utc).days) <= 1:
            return d
    return utc


# ------------------------------------------------------------------------------------------------------------ storage
def _text(v: Any, limit: int) -> Optional[str]:
    out = security.clean_text(str(v), limit) if v is not None else ""
    return out or None


def _intervals(v: Any) -> list[int]:
    if v is None:
        return []
    if not isinstance(v, list) or any(isinstance(x, bool) or x not in INTERVALS for x in v):
        raise AccountError(422, "invalid_reminder", "Reminders can be 30, 14, 7, 3 or 1 days before.")
    return sorted(set(v), reverse=True)


def _parse_date(v: Any) -> date:
    try:
        d = date.fromisoformat(str(v))
    except ValueError:
        raise AccountError(422, "invalid_date", "Use a real date in the form YYYY-MM-DD.") from None
    if not 1900 <= d.year <= 2200:
        raise AccountError(422, "invalid_date", "Choose a year between 1900 and 2200.")
    return d


def _rows(conn, user_id: str, oid: Optional[str] = None):
    sql = ("SELECT o.*, r.name AS recipient_name, r.birthday_month_day AS bd FROM occasions o LEFT JOIN recipients r ON r.id = o.recipient_id "
           "WHERE o.user_id = ?")
    args: list = [user_id]
    if oid is not None:
        sql, args = sql + " AND o.id = ?", args + [oid]
    return conn.execute(sql + " ORDER BY o.created_at, o.id", args).fetchall()


def _row(conn, user_id: str, oid: str):
    found = _rows(conn, user_id, oid)
    if not found:
        raise AccountError(404, "not_found", "Not found.")
    return found[0]


def _when(r) -> Optional[tuple[int, int, Optional[int], bool]]:
    """(month, day, year, recurring) for this occasion, or None when a linked birthday is no longer saved."""
    if r["source"] == "recipient_birthday":
        bd = r["bd"]
        return (int(bd[:2]), int(bd[3:]), None, True) if bd else None
    return r["month"], r["day"], r["year"], bool(r["recurring"])


def _states(conn, user_id: str) -> dict[tuple[str, str], Any]:
    return {(s["occasion_id"], s["occurrence_date"]): s for s in conn.execute("SELECT * FROM occasion_states WHERE user_id = ?", (user_id,))}


def _out(r, states: dict, today: date) -> dict:
    w = _when(r)
    nxt = next_occurrence(*w, today) if w else None
    state = states.get((r["id"], nxt.isoformat())) if nxt else None
    return {"id": r["id"], "title": r["title"], "kind": r["kind"], "source": r["source"], "recipient_id": r["recipient_id"], "recipient_name": r["recipient_name"],
            "month": w[0] if w else None, "day": w[1] if w else None, "year": w[2] if w else None, "recurring": w[3] if w else True,
            "needs_date": w is None, "note": r["note"], "remind_days": json.loads(r["remind_days"]), "active": bool(r["active"]),
            "next_date": nxt.isoformat() if nxt else None, "days_left": (nxt - today).days if nxt else None,
            "next_handled": bool(state and state["handled_at"]), "snoozed_until": state["snoozed_until"] if state else None,
            "handled_dates": sorted(d for (oid, d), s in states.items() if oid == r["id"] and s["handled_at"]),
            "created_at": r["created_at"], "updated_at": r["updated_at"]}


def list_occasions(acc, user_id: str, today: date) -> list[dict]:
    with acc._db() as conn:
        states = _states(conn, user_id)
        items = [_out(r, states, today) for r in _rows(conn, user_id)]
    return sorted(items, key=lambda o: (o["next_date"] is None, o["next_date"] or "", o["title"].lower()))


def get_occasion(acc, user_id: str, oid: str, today: date) -> dict:
    with acc._db() as conn:
        return _out(_row(conn, user_id, oid), _states(conn, user_id), today)


def add_occasion(acc, user_id: str, d: dict, today: date) -> dict:
    source = d.get("source") or "manual"
    if source not in ("manual", "recipient_birthday"):
        raise AccountError(422, "invalid_input", "Unknown kind of occasion.")
    with acc._db() as conn:
        rid = d.get("recipient_id") or None
        rec = acc._recipient_row(conn, user_id, rid) if rid else None
        if conn.execute("SELECT COUNT(*) FROM occasions WHERE user_id = ?", (user_id,)).fetchone()[0] >= MAX_OCCASIONS:
            raise AccountError(409, "limit_reached", "You have the maximum number of occasions.")
        remind = _intervals(d.get("remind_days"))
        if source == "recipient_birthday":
            # The explicit "use this saved birthday" action. Nothing about the date is copied.
            if rec is None:
                raise AccountError(422, "recipient_required", "Choose whose saved birthday to use.")
            if not rec["birthday_month_day"]:
                raise AccountError(422, "no_birthday", "No birthday is saved for this recipient.")
            if conn.execute("SELECT 1 FROM occasions WHERE user_id = ? AND recipient_id = ? AND source = 'recipient_birthday'", (user_id, rid)).fetchone():
                raise AccountError(409, "duplicate", "Their saved birthday is already in your calendar.")
            title = _text(d.get("title"), 80) or security.clean_text(f"{rec['name']}'s birthday", 80)
            kind, month, day, year, recurring = "birthday", None, None, None, 1
        else:
            title = _text(d.get("title"), 80)
            if not title:
                raise AccountError(422, "invalid_input", "Give the occasion a name.")
            kind = d.get("kind") or "custom"
            if kind not in KINDS:
                raise AccountError(422, "invalid_input", "Choose a kind of occasion.")
            if not d.get("date"):
                raise AccountError(422, "invalid_date", "Choose a date.")
            when = _parse_date(d["date"])
            month, day, year, recurring = when.month, when.day, when.year, 1 if d.get("recurring", True) else 0
        oid, now = uuid.uuid4().hex, now_iso()
        conn.execute("INSERT INTO occasions(id, user_id, recipient_id, title, kind, source, month, day, year, recurring, note, remind_days, active, created_at, updated_at)"
                     " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     (oid, user_id, rid, title, kind, source, month, day, year, recurring, _text(d.get("note"), 500), json.dumps(remind),
                      1 if d.get("active", True) else 0, now, now))
        acc._audit(conn, user_id, "occasion_saved", "occasion", oid)  # an action, never the content
        return _out(_row(conn, user_id, oid), {}, today)


def update_occasion(acc, user_id: str, oid: str, d: dict, today: date) -> dict:
    with acc._db() as conn:
        r = _row(conn, user_id, oid)
        linked = r["source"] == "recipient_birthday"
        if linked and any(k in d for k in ("date", "recurring", "kind", "recipient_id")):
            raise AccountError(422, "linked_birthday", "This date comes from the recipient's saved birthday. Change it there.")
        fields: dict[str, Any] = {}
        if "title" in d:
            fields["title"] = _text(d["title"], 80)
            if not fields["title"]:
                raise AccountError(422, "invalid_input", "Give the occasion a name.")
        if "kind" in d:
            if d["kind"] not in KINDS:
                raise AccountError(422, "invalid_input", "Choose a kind of occasion.")
            fields["kind"] = d["kind"]
        if "recipient_id" in d:
            rid = d["recipient_id"] or None
            if rid:
                acc._recipient_row(conn, user_id, rid)
            fields["recipient_id"] = rid
        if d.get("date") is not None:
            when = _parse_date(d["date"])
            fields.update(month=when.month, day=when.day, year=when.year)
        if d.get("recurring") is not None:
            fields["recurring"] = 1 if d["recurring"] else 0
        if "note" in d:
            fields["note"] = _text(d["note"], 500)
        if "remind_days" in d:
            fields["remind_days"] = json.dumps(_intervals(d["remind_days"]))
        if d.get("active") is not None:
            fields["active"] = 1 if d["active"] else 0
        if fields:
            conn.execute(f"UPDATE occasions SET {', '.join(f'{k} = ?' for k in fields)}, updated_at = ? WHERE id = ? AND user_id = ?", (*fields.values(), now_iso(), oid, user_id))
        return _out(_row(conn, user_id, oid), _states(conn, user_id), today)


def delete_occasion(acc, user_id: str, oid: str) -> None:
    with acc._db() as conn:
        if not conn.execute("DELETE FROM occasions WHERE id = ? AND user_id = ?", (oid, user_id)).rowcount:
            raise AccountError(404, "not_found", "Not found.")


# ------------------------------------------------------------------------------------------------------------ reminders
def reminders(acc, user_id: str, today: date) -> dict:
    """What to show right now. Empty, and saying why, when the `reminders` consent is off. At most one entry per occasion occurrence."""
    with acc._db() as conn:
        if not acc._has_consent(conn, user_id, "reminders"):
            return {"enabled": False, "today": today.isoformat(), "reminders": []}
        states, out = _states(conn, user_id), []
        for r in _rows(conn, user_id):
            w = _when(r)
            intervals = json.loads(r["remind_days"])
            if not r["active"] or not w or not intervals:
                continue
            nxt = next_occurrence(*w, today)
            if nxt is None:
                continue
            left = (nxt - today).days
            stage = due_stage(left, intervals)
            if stage is None:
                continue
            s = states.get((r["id"], nxt.isoformat()))
            if s and (s["handled_at"] or (s["dismissed_stage"] is not None and stage >= s["dismissed_stage"]) or (s["snoozed_until"] and s["snoozed_until"] > today.isoformat())):
                continue
            out.append({"occasion_id": r["id"], "occurrence_date": nxt.isoformat(), "days_left": left, "stage": stage, "title": r["title"], "kind": r["kind"],
                        "recipient_id": r["recipient_id"], "recipient_name": r["recipient_name"], "from_saved_birthday": r["source"] == "recipient_birthday"})
    return {"enabled": True, "today": today.isoformat(), "reminders": sorted(out, key=lambda x: (x["days_left"], x["title"].lower()))}


def act(acc, user_id: str, oid: str, d: dict, today: date) -> dict:
    """Handled / unhandled / dismiss / snooze for ONE occurrence. Handled works without the reminders consent (it is the person's own record);
    dismiss and snooze act on reminders, so they need it."""
    action = d.get("action")
    if action not in ACTIONS:
        raise AccountError(422, "invalid_input", "Unknown reminder action.")
    when = _parse_date(d.get("occurrence_date"))
    with acc._db() as conn:
        r = _row(conn, user_id, oid)
        w = _when(r)
        if not w or not is_occurrence(*w, when):
            raise AccountError(422, "invalid_occurrence", "That is not a date of this occasion.")
        if action in ("dismiss", "snooze") and not acc._has_consent(conn, user_id, "reminders"):
            raise AccountError(409, "consent_required", "Reminders are turned off. Turn them on under Privacy first.")
        key = (oid, when.isoformat())
        conn.execute("INSERT OR IGNORE INTO occasion_states(occasion_id, user_id, occurrence_date, updated_at) VALUES (?,?,?,?)", (oid, user_id, key[1], now_iso()))
        fields: dict[str, Any] = {}
        result: dict[str, Any] = {"action": action, "occurrence_date": key[1]}
        if action == "handled":
            fields["handled_at"] = now_iso()
        elif action == "unhandled":
            fields.update(handled_at=None, dismissed_stage=None, snoozed_until=None)
        elif action == "dismiss":
            stage = due_stage((when - today).days, json.loads(r["remind_days"]))
            if stage is None:
                raise AccountError(422, "nothing_due", "There is no reminder to dismiss.")
            fields.update(dismissed_stage=stage, snoozed_until=None)
        else:
            days = d.get("days")
            if isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= MAX_SNOOZE_DAYS:
                raise AccountError(422, "invalid_input", "Snooze for 1 to 30 days.")
            until = min(today + timedelta(days=days), when)  # never past the day itself, so it cannot silently disappear
            if until <= today:
                raise AccountError(422, "cannot_snooze", "The occasion is today. Mark it handled or dismiss it instead.")
            fields["snoozed_until"] = until.isoformat()
            result["snoozed_until"] = until.isoformat()
        conn.execute(f"UPDATE occasion_states SET {', '.join(f'{k} = ?' for k in fields)}, updated_at = ? WHERE occasion_id = ? AND occurrence_date = ? AND user_id = ?",
                     (*fields.values(), now_iso(), *key, user_id))
        return result


def export_all(acc, user_id: str, today: date) -> dict:
    with acc._db() as conn:
        states = [dict(s) for s in conn.execute("SELECT occasion_id, occurrence_date, handled_at, dismissed_stage, snoozed_until FROM occasion_states WHERE user_id = ?", (user_id,))]
    return {"occasions": list_occasions(acc, user_id, today), "reminder_actions": states}
