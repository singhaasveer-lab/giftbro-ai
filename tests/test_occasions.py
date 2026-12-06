"""Tests for the gift calendar: date-only rules (including 29 February), occasions, explicit use of saved birthdays, in-app reminders (consent,
one per occurrence, dismiss, snooze, handled), ownership, CSRF, privacy, and planning a gift from an occasion in discovery.
Temporary databases only; no model, no network, no notification service. Run: python -m unittest discover -s tests -v
"""
import ast
import json
import sys
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_recipient_intelligence import A_SID, B_SID, MARKER, HttpBase, NotConnected, setUpModule, tearDownModule  # noqa: E402,F401

from accounts import AccountError, gifting, occasions as O  # noqa: E402
from discovery.service import DiscoveryService  # noqa: E402

D = date


class DateRules(unittest.TestCase):
    def test_29_february_is_marked_on_the_28th_outside_leap_years(self):
        self.assertEqual(O.occurrence_in(2027, 2, 29), D(2027, 2, 28))
        self.assertEqual(O.occurrence_in(2028, 2, 29), D(2028, 2, 29))
        self.assertEqual(O.occurrence_in(2100, 2, 29), D(2100, 2, 28))  # a century that is not a leap year
        self.assertEqual(O.next_occurrence(2, 29, None, True, D(2027, 1, 1)), D(2027, 2, 28))
        self.assertEqual(O.next_occurrence(2, 29, None, True, D(2027, 3, 1)), D(2028, 2, 29))
        self.assertEqual(O.next_occurrence(2, 29, 2024, False, D(2024, 1, 1)), D(2024, 2, 29))

    def test_recurring_rolls_over_the_year_and_includes_today(self):
        self.assertEqual(O.next_occurrence(3, 14, None, True, D(2026, 3, 14)), D(2026, 3, 14))
        self.assertEqual(O.next_occurrence(3, 14, None, True, D(2026, 3, 15)), D(2027, 3, 14))
        self.assertEqual(O.next_occurrence(12, 31, None, True, D(2026, 12, 31)), D(2026, 12, 31))
        self.assertEqual(O.next_occurrence(1, 1, None, True, D(2026, 12, 31)), D(2027, 1, 1))

    def test_recurring_never_occurs_before_its_first_date_and_one_time_ends(self):
        self.assertEqual(O.next_occurrence(5, 1, 2029, True, D(2026, 1, 1)), D(2029, 5, 1))
        self.assertIsNone(O.next_occurrence(5, 1, 2025, False, D(2026, 1, 1)))
        self.assertEqual(O.next_occurrence(5, 1, 2026, False, D(2026, 1, 1)), D(2026, 5, 1))

    def test_is_occurrence(self):
        self.assertTrue(O.is_occurrence(2, 29, None, True, D(2027, 2, 28)))
        self.assertFalse(O.is_occurrence(2, 29, None, True, D(2028, 2, 28)))
        self.assertFalse(O.is_occurrence(5, 1, 2029, True, D(2026, 5, 1)))
        self.assertFalse(O.is_occurrence(5, 1, 2026, False, D(2027, 5, 1)))

    def test_one_current_reminder_stage(self):
        all5 = [30, 14, 7, 3, 1]
        expected = {45: None, 30: 30, 15: 30, 14: 14, 8: 14, 7: 7, 4: 7, 3: 3, 2: 3, 1: 1, 0: 1}
        for left, stage in expected.items():
            self.assertEqual(O.due_stage(left, all5), stage, left)
        self.assertEqual(O.due_stage(0, [30]), 30)
        self.assertIsNone(O.due_stage(10, [7, 1]))
        self.assertIsNone(O.due_stage(-1, all5))

    def test_the_persons_date_is_used_only_when_plausible(self):
        now = datetime(2026, 3, 14, 20, 0, tzinfo=timezone.utc)  # already 15 March in India
        self.assertEqual(O.resolve_today("2026-03-15", now), D(2026, 3, 15))
        self.assertEqual(O.resolve_today("2026-03-13", now), D(2026, 3, 13))
        for bad in ("2026-03-20", "2020-01-01", "nonsense", "", None):
            self.assertEqual(O.resolve_today(bad, now), D(2026, 3, 14), bad)

    def test_no_model_or_network_imports(self):
        tree = ast.parse((ROOT / "accounts" / "occasions.py").read_text(encoding="utf8"))
        names = {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)} | {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        for bad in ("llm", "gemini", "requests", "httpx", "urllib", "socket", "smtp", "google"):
            self.assertFalse([n for n in names if bad in n.lower()], bad)


class Base(HttpBase):
    def setUp(self):
        super().setUp()
        self.routes.service = DiscoveryService(providers=[NotConnected()], llm_extract=self.llm, llm_plan=self.llm)
        self.u = self.user()
        self.rec = self.recipient(self.u["id"])
        self.rid = self.rec["id"]
        self.today = datetime.now(timezone.utc).date()

    def llm(self, *a, **k):
        self.llm_calls.append(a)
        return None

    llm_calls: list = []

    def req(self, method, path, user=None, **kw):
        return self.c.request(method, path, headers=self.H(user=user or self.u, **{k: kw.pop(k) for k in ("csrf",) if k in kw}), **kw)

    def in_days(self, n):
        return (self.today + timedelta(days=n)).isoformat()

    def add(self, days=10, **over):
        body = {"title": "Anniversary dinner", "kind": "anniversary", "date": self.in_days(days), "recipient_id": self.rid, "remind_days": [14, 7, 1], **over}
        r = self.req("POST", "/occasions", json=body)
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()

    def consent(self, on=True):
        self.acc.set_consent(self.u["id"], "reminders", on)

    def due(self, today=None, user=None):
        r = self.req("GET", "/reminders" + (f"?today={today}" if today else ""), user=user)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def act(self, o, action, **kw):
        return self.req("POST", f"/occasions/{o['id']}/reminder", json={"action": action, "occurrence_date": kw.pop("on", o["next_date"]), **kw})


class OccasionTests(Base):
    def test_create_edit_list_delete_every_kind(self):
        for kind in O.KINDS:
            o = self.add(kind=kind, title=f"A {kind}", note="n", recurring=False)
            self.assertEqual((o["kind"], o["days_left"], o["next_date"], o["recurring"]), (kind, 10, self.in_days(10), False))
        got = self.req("GET", "/occasions").json()["occasions"]
        self.assertEqual(len(got), 5)
        oid = got[0]["id"]
        r = self.req("PATCH", f"/occasions/{oid}", json={"title": "Renamed", "date": self.in_days(3), "recurring": True, "active": False, "remind_days": [3], "note": None, "recipient_id": None})
        d = r.json()
        self.assertEqual((d["title"], d["days_left"], d["recurring"], d["active"], d["remind_days"], d["note"], d["recipient_id"]), ("Renamed", 3, True, False, [3], None, None))
        self.assertEqual(self.req("DELETE", f"/occasions/{oid}").status_code, 204)
        self.assertEqual(self.req("GET", f"/occasions/{oid}").status_code, 404)

    def test_defaults_choose_no_reminders(self):
        r = self.req("POST", "/occasions", json={"title": "x", "date": self.in_days(5)}).json()
        self.assertEqual((r["remind_days"], r["recurring"], r["kind"]), ([], True, "custom"))

    def test_validation(self):
        for bad in ({"title": ""}, {"title": "x"}, {"title": "x", "date": "2026-02-30"}, {"title": "x", "date": "14/03/2026"}, {"title": "x", "date": self.in_days(1), "remind_days": [2]},
                    {"title": "x", "date": self.in_days(1), "kind": "party"}, {"title": "x", "date": self.in_days(1), "extra": 1}, {"title": "x", "date": "1800-01-01"}):
            self.assertEqual(self.req("POST", "/occasions", json=bad).status_code, 422, bad)

    def test_a_saved_birthday_is_never_used_until_asked(self):
        self.acc.update_recipient(self.u["id"], self.rid, {"birthday_month_day": "02-29"})
        self.consent()
        self.assertEqual(self.req("GET", "/occasions").json()["occasions"], [])  # nothing is created from the stored date
        self.assertEqual(self.due()["reminders"], [])
        r = self.req("POST", "/occasions", json={"source": "recipient_birthday", "recipient_id": self.rid})
        self.assertEqual(r.status_code, 201, r.text)
        o = r.json()
        self.assertEqual((o["source"], o["kind"], o["month"], o["day"], o["remind_days"], o["title"]), ("recipient_birthday", "birthday", 2, 29, [], "Mum's birthday"))
        self.assertEqual(self.sql("SELECT month, day, year FROM occasions")[0], (None, None, None))  # the date is not copied
        again = self.req("POST", "/occasions", json={"source": "recipient_birthday", "recipient_id": self.rid})
        self.assertEqual((again.status_code, again.json()["code"]), (409, "duplicate"))
        self.assertEqual(self.req("PATCH", f"/occasions/{o['id']}", json={"date": self.in_days(1)}).json()["code"], "linked_birthday")
        self.acc.update_recipient(self.u["id"], self.rid, {"birthday_month_day": "07-04"})
        self.assertEqual(self.req("GET", f"/occasions/{o['id']}").json()["month"], 7)  # follows the recipient
        self.acc.update_recipient(self.u["id"], self.rid, {"birthday_month_day": None})
        gone = self.req("GET", f"/occasions/{o['id']}").json()
        self.assertEqual((gone["needs_date"], gone["next_date"]), (True, None))

    def test_birthday_needs_a_recipient_with_a_saved_birthday(self):
        self.assertEqual(self.req("POST", "/occasions", json={"source": "recipient_birthday"}).json()["code"], "recipient_required")
        self.assertEqual(self.req("POST", "/occasions", json={"source": "recipient_birthday", "recipient_id": self.rid}).json()["code"], "no_birthday")

    def test_ownership_everywhere_is_the_same_404(self):
        o = self.add()
        other = self.user("o@example.com")
        missing = self.req("GET", "/occasions/nope", user=other)
        theirs = self.req("GET", f"/occasions/{o['id']}", user=other)
        self.assertEqual((theirs.status_code, theirs.json()), (404, missing.json()))
        self.assertEqual(self.req("PATCH", f"/occasions/{o['id']}", user=other, json={"title": "x"}).status_code, 404)
        self.assertEqual(self.req("DELETE", f"/occasions/{o['id']}", user=other).status_code, 404)
        self.assertEqual(self.req("POST", f"/occasions/{o['id']}/reminder", user=other, json={"action": "handled", "occurrence_date": o["next_date"]}).status_code, 404)
        self.assertEqual(self.req("POST", "/occasions", user=other, json={"title": "x", "date": self.in_days(1), "recipient_id": self.rid}).status_code, 404)
        self.assertEqual(self.req("POST", "/occasions", user=other, json={"source": "recipient_birthday", "recipient_id": self.rid}).status_code, 404)
        self.assertEqual(self.req("GET", "/occasions", user=other).json()["occasions"], [])
        mine = self.req("POST", "/occasions", user=other, json={"title": "mine", "date": self.in_days(2)}).json()
        self.assertEqual(self.req("PATCH", f"/occasions/{mine['id']}", user=other, json={"recipient_id": self.rid}).status_code, 404)

    def test_login_and_csrf_are_required(self):
        o = self.add()
        for path in ("/occasions", "/reminders", f"/occasions/{o['id']}"):
            self.assertEqual(self.c.get(path, headers=self.H()).status_code, 401, path)
        body = {"title": "x", "date": self.in_days(1)}
        self.assertEqual(self.c.post("/occasions", json=body, headers=self.H(user=self.u, csrf=False)).status_code, 403)
        self.assertEqual(self.c.patch(f"/occasions/{o['id']}", json={"title": "y"}, headers=self.H(user=self.u, csrf="bad")).status_code, 403)
        self.assertEqual(self.c.delete(f"/occasions/{o['id']}", headers=self.H(user=self.u, csrf=False)).status_code, 403)
        self.assertEqual(self.c.post(f"/occasions/{o['id']}/reminder", json={"action": "handled", "occurrence_date": o["next_date"]}, headers=self.H(user=self.u, csrf=False)).status_code, 403)

    def test_recipient_and_account_deletion_erase_occasions(self):
        o = self.add()
        self.act(o, "handled")
        self.acc.delete_recipient(self.u["id"], self.rid)
        self.assertEqual((self.sql("SELECT COUNT(*) FROM occasions")[0][0], self.sql("SELECT COUNT(*) FROM occasion_states")[0][0]), (0, 0))
        self.add(recipient_id=None)
        self.acc.delete_account(self.u["id"], "Correct-Horse-9x", "10.0.0.1")
        self.assertEqual(self.sql("SELECT COUNT(*) FROM occasions")[0][0], 0)

    def test_export_includes_them_and_audit_holds_no_content(self):
        o = self.add(title=f"{MARKER} day", note=MARKER)
        self.act(o, "handled")
        data = self.req("GET", "/account/export").json()
        self.assertEqual(data["occasions"][0]["title"], f"{MARKER} day")
        self.assertEqual(len(data["reminder_actions"]), 1)
        self.assertNotIn(MARKER, json.dumps(self.sql("SELECT * FROM audit_log")))


class ReminderTests(Base):
    def test_nothing_is_shown_without_the_reminders_consent_and_it_is_off_by_default(self):
        self.add(days=5)
        out = self.due()
        self.assertEqual((out["enabled"], out["reminders"]), (False, []))
        self.consent()
        self.assertEqual(len(self.due()["reminders"]), 1)
        self.consent(False)
        self.assertEqual(self.due()["reminders"], [])
        self.assertEqual(len(self.req("GET", "/occasions").json()["occasions"]), 1)  # turning reminders off deletes nothing

    def test_the_memory_consent_does_not_turn_reminders_on(self):
        self.add(days=5)  # the base recipient already granted memory
        self.assertFalse(self.due()["enabled"])

    def test_only_one_reminder_per_occurrence_at_the_current_stage(self):
        self.consent()
        self.add(days=2, remind_days=[30, 14, 7, 3, 1])
        got = self.due()["reminders"]
        self.assertEqual([(r["stage"], r["days_left"]) for r in got], [(3, 2)])

    def test_not_due_yet_inactive_or_without_intervals(self):
        self.consent()
        self.add(days=40)
        self.add(days=3, active=False)
        self.add(days=3, remind_days=[])
        self.assertEqual(self.due()["reminders"], [])

    def test_dismiss_hides_this_stage_and_the_next_one_still_comes(self):
        self.consent()
        o = self.add(days=10, remind_days=[14, 1])
        self.assertEqual(self.act(o, "dismiss").status_code, 200)
        self.assertEqual(self.due()["reminders"], [])
        later = O.reminders(self.acc, self.u["id"], self.today + timedelta(days=9))["reminders"]
        self.assertEqual([r["stage"] for r in later], [1])

    def test_snooze_returns_and_never_past_the_day_itself(self):
        self.consent()
        o = self.add(days=5, remind_days=[7])
        r = self.act(o, "snooze", days=2)
        self.assertEqual(r.json()["snoozed_until"], self.in_days(2))
        self.assertEqual(self.due()["reminders"], [])
        self.assertEqual(len(O.reminders(self.acc, self.u["id"], self.today + timedelta(days=2))["reminders"]), 1)
        long = self.act(o, "snooze", days=30)
        self.assertEqual(long.json()["snoozed_until"], o["next_date"])  # capped, so it comes back on the day
        self.assertEqual(len(O.reminders(self.acc, self.u["id"], self.today + timedelta(days=5))["reminders"]), 1)
        today_one = self.add(days=0, remind_days=[1], title="Today")
        self.assertEqual(self.act(today_one, "snooze", days=1).json()["code"], "cannot_snooze")
        self.assertEqual(self.act(o, "snooze").status_code, 422)
        self.assertEqual(self.act(o, "snooze", days=31).status_code, 422)

    def test_handled_covers_that_year_only_and_can_be_undone(self):
        self.consent()
        o = self.add(days=5, remind_days=[7])
        self.assertEqual(self.act(o, "handled").status_code, 200)
        self.assertEqual(self.due()["reminders"], [])
        got = self.req("GET", f"/occasions/{o['id']}").json()
        self.assertTrue(got["next_handled"])
        self.assertIn(o["next_date"], got["handled_dates"])
        next_year = O.next_occurrence(got["month"], got["day"], got["year"], True, D.fromisoformat(o["next_date"]) + timedelta(days=1))
        self.assertEqual(len(O.reminders(self.acc, self.u["id"], next_year - timedelta(days=3))["reminders"]), 1)  # it returns next year
        self.act(o, "unhandled")
        self.assertEqual(len(self.due()["reminders"]), 1)

    def test_actions_are_checked(self):
        o = self.add(days=5, remind_days=[7])
        self.assertEqual(self.act(o, "dismiss").json()["code"], "consent_required")
        self.assertEqual(self.act(o, "snooze", days=1).json()["code"], "consent_required")
        self.assertEqual(self.act(o, "handled").status_code, 200)  # the person's own record needs no reminder consent
        self.consent()
        self.assertEqual(self.act(o, "dismiss", on=self.in_days(6)).json()["code"], "invalid_occurrence")
        far = self.add(days=60, remind_days=[7])
        self.assertEqual(self.act(far, "dismiss").json()["code"], "nothing_due")

    def test_the_persons_date_decides_what_is_due(self):
        self.consent()
        self.add(days=8, remind_days=[7])
        self.assertEqual(self.due()["reminders"], [])
        self.assertEqual(len(self.due(today=self.in_days(1))["reminders"]), 1)  # already tomorrow where the person is
        self.assertEqual(self.due(today=self.in_days(30))["reminders"], [])  # implausible: ignored


class PrivacyStatementTests(Base):
    """What the privacy page says about withdrawal, checked against the behaviour. Deletion and memory clean-up are in tests/test_privacy.py."""

    def test_withdrawing_reminders_keeps_occasions_and_choices(self):
        self.consent()
        o = self.add(days=5, remind_days=[7])
        self.act(o, "snooze", days=1)
        self.consent(False)
        self.assertEqual((self.sql("SELECT COUNT(*) FROM occasions")[0][0], self.sql("SELECT COUNT(*) FROM occasion_states")[0][0]), (1, 1))
        self.assertEqual(self.due()["reminders"], [])

    def test_new_consents_record_the_current_draft_wording_version(self):
        self.consent()
        self.assertEqual(self.sql("SELECT text_version FROM consents WHERE kind = 'reminders'")[0][0], "draft-2026-11-29")


class PlanningTests(Base):
    def plan(self, cid, oid, user="u", anon=A_SID, csrf=True, **body):
        return self.c.post(f"/discover/conversations/{cid}/occasion", json={"occasion_id": oid, **body}, headers=self.H(anon, self.u if user == "u" else user, csrf=csrf))

    def setUp(self):
        super().setUp()
        self.llm_calls = []
        self.o = self.add(days=20, kind="birthday", title="Mum's birthday")
        self.cid = self.start(user=self.u)["conversation_id"]

    def test_prefills_occasion_budget_and_profile_without_searching(self):
        r = self.plan(self.cid, self.o["id"], use_profile=True, budget=3000)
        self.assertEqual(r.status_code, 200, r.text)
        t = r.json()
        self.assertEqual((t["requirement"]["occasion"], t["requirement"]["budget_max"]), ("birthday", 3000))
        self.assertEqual((t["profile"]["label"], t["plan"]["title"], t["plan"]["recipient_name"]), ("Mum", "Mum's birthday", "Mum"))
        self.assertIn("gardening", t["requirement"]["interests"])
        self.assertIn("scents", t["requirement"]["excluded_categories"])
        self.assertEqual((t["ideas"], t["recommendations"], t["searched"]), ([], [], False))
        self.assertIn("Nothing has been searched yet", t["reply"])

    def test_without_the_profile_nothing_saved_about_the_person_is_read(self):
        t = self.plan(self.cid, self.o["id"]).json()
        self.assertIsNone(t["profile"])
        self.assertEqual((t["requirement"]["interests"], t["requirement"]["excluded_categories"], t["requirement"]["relationship"], t["requirement"]["budget_max"]), ([], [], None, None))
        self.assertEqual(self.sql("SELECT COUNT(*) FROM audit_log WHERE action = 'recipient_used_in_discovery'")[0][0], 0)

    def test_history_is_considered_when_the_profile_is_used(self):
        self.plan(self.cid, self.o["id"], use_profile=True, budget=3000)
        turn = self.c.post(f"/discover/conversations/{self.cid}/actions", json={"action": "search"}, headers=self.H(user=self.u)).json()
        self.assertTrue(turn["ideas"])
        gifting.add_gift(self.acc, self.u["id"], self.rid, {"title": turn["ideas"][0]["title"], "status": "given"})
        again = self.resume(self.cid, user=self.u).json()["turn"]
        self.assertIsNotNone(again["ideas"][0]["repeat"])
        self.assertEqual(again["plan"]["occasion_id"], self.o["id"])

    def test_the_conversation_belongs_to_the_account_and_browser_afterwards(self):
        self.plan(self.cid, self.o["id"])
        self.assertEqual(self.resume(self.cid).status_code, 404)  # signed out
        self.assertEqual(self.resume(self.cid, user=self.user("o@example.com")).status_code, 404)
        self.assertEqual(self.resume(self.cid, anon=B_SID, user=self.u).status_code, 404)
        self.assertEqual(self.resume(self.cid, user=self.u).status_code, 200)

    def test_needs_login_csrf_and_ownership(self):
        self.assertEqual(self.plan(self.cid, self.o["id"], user=None).status_code, 401)
        self.assertEqual(self.plan(self.cid, self.o["id"], csrf=False).status_code, 403)
        other = self.user("o@example.com")
        theirs = self.c.post("/discover/conversations", json={}, headers=self.H(B_SID, other)).json()["conversation_id"]
        self.assertEqual(self.plan(theirs, self.o["id"], user=other, anon=B_SID, use_profile=True).status_code, 404)
        self.assertEqual(self.plan(self.cid, "nope").status_code, 404)
        loose = self.add(recipient_id=None, title="Housewarming")
        self.assertEqual(self.plan(self.cid, loose["id"], use_profile=True).json()["code"], "no_recipient")
        self.assertEqual(self.plan(self.cid, self.o["id"], budget=5).status_code, 422)
        self.assertEqual(self.c.post(f"/discover/conversations/{self.cid}/occasion", json={"occasion_id": self.o["id"], "recipient_id": "x"}, headers=self.H(user=self.u)).status_code, 422)

    def test_no_model_ever_sees_a_planned_occasion(self):
        custom = self.add(recipient_id=None, kind="custom", title=f"{MARKER} party")
        self.plan(self.cid, custom["id"])
        self.llm_calls.clear()
        for text in ("something thoughtful and a little unexpected please, I really cannot decide at all", "search"):
            self.c.post(f"/discover/conversations/{self.cid}/messages", json={"message": text}, headers=self.H(user=self.u))
        self.assertEqual(self.llm_calls, [])

    def test_deleting_the_recipient_forgets_the_conversation_and_reset_clears_the_plan(self):
        self.plan(self.cid, self.o["id"])
        t = self.c.post(f"/discover/conversations/{self.cid}/actions", json={"action": "reset"}, headers=self.H(user=self.u)).json()
        self.assertIsNone(t["plan"])
        cid = self.start(user=self.u)["conversation_id"]
        self.plan(cid, self.o["id"])
        self.acc.delete_recipient(self.u["id"], self.rid)
        self.assertEqual(self.resume(cid, user=self.u).status_code, 404)

    def test_anonymous_discovery_is_unchanged_and_carries_no_calendar_data(self):
        t = self.start(message="a birthday gift for my friend", anon=B_SID)
        self.assertIsNone(t["plan"])
        self.assertNotIn("Mum's birthday", json.dumps(t))

    def test_no_occasion_text_in_logs(self):
        o = self.add(title=f"{MARKER} fete", note=MARKER)
        with self.assertLogs("giftbro", level="DEBUG") as logged:
            import logging
            logging.getLogger("giftbro").debug("probe")
            self.req("GET", "/occasions")
            self.req("GET", "/reminders")
            self.plan(self.cid, o["id"])
        self.assertNotIn(MARKER, "\n".join(r.getMessage() for r in logged.records))


if __name__ == "__main__":
    unittest.main()
