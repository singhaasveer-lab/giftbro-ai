"""Controlled-clock tests of the DAILY RESET BOUNDARY of the AI budget.

IMPORTANT: these use a simulated clock. They prove the logic at the boundary, deterministically, but they are NOT an
observation of a real wall-clock midnight rollover; that is a separate test and is tracked separately.

The reset instant is 00:00:00 UTC. It is not configurable (there is no timezone setting); 00:00 UTC is 05:30 in India
(IST, UTC+05:30). Counters are keyed by the UTC calendar date, so "resetting" is just the date changing: nothing is cleared
by a timer, which is why a reset can neither happen early nor twice.

Run: python -m unittest tests.test_ratelimit_clock -v   (never contacts Gemini or any retailer)
"""
import dataclasses
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("GIFTBRO_API_KEYS", "test-key-0123456789abcdef")
os.environ.setdefault("GIFTBRO_SESSION_SECRET", "test-session-secret-0123456789abcdef-giftbro")

import database  # noqa: E402

_TMP = tempfile.TemporaryDirectory()
database.DB_FILE = Path(_TMP.name) / "ratelimit_clock_test.db"
database.initialize_database()

import ratelimit  # noqa: E402
from ratelimit import AIBudget, LimitConfig, MemoryStore, sign_session  # noqa: E402

SECRET = "0123456789abcdef0123456789abcdef"
SID_A, SID_B = "A" * 22, "B" * 22
UTC = timezone.utc
IST = timezone(timedelta(hours=5, minutes=30))
D = datetime(2026, 5, 1, tzinfo=UTC)  # "day D"; its reset is 2026-05-02T00:00:00Z


def at(day_offset=0, h=0, m=0, s=0, us=0):
    return (D + timedelta(days=day_offset)).replace(hour=h, minute=m, second=s, microsecond=us)


def cfg(**kw):
    e = {"GIFTBRO_ENV": "development", "GIFTBRO_SESSION_SECRET": SECRET}
    e.update({k: str(v) for k, v in kw.items()})
    return LimitConfig.from_env(e)


class Mono:
    """The store's own (monotonic) clock, used only by the sliding per-minute windows."""

    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class Rig:
    def __init__(self, start, **kw):
        self.now = start
        self.mono = Mono()
        # roomy defaults so only the cap under test can trip
        base = dict(GIFTBRO_LIMIT_GLOBAL_AI_PER_DAY=1000, GIFTBRO_LIMIT_SESSION_AI_PER_DAY=1000, GIFTBRO_LIMIT_SESSION_AI_PER_MIN=1000)
        base.update(kw)
        self.b = AIBudget(cfg(**base), MemoryStore(clock=self.mono), utcnow=lambda: self.now)

    def take(self, sid=SID_A):
        return self.b.try_consume(sid)

    def drain(self, sid=SID_A, limit=50):
        """Consume until refused; returns how many were allowed."""
        n = 0
        while n < limit and self.take(sid).allowed:
            n += 1
        return n


class ResetInstantTests(unittest.TestCase):
    def test_configured_reset_is_00_00_utc_which_is_05_30_ist(self):
        r = Rig(at(0, 12))
        nxt = r.b.next_reset()
        self.assertEqual(nxt, at(1))
        self.assertEqual(nxt.utcoffset(), timedelta(0))
        self.assertEqual(r.b.next_reset_iso(), "2026-05-02T00:00:00Z")
        local = nxt.astimezone(IST)
        self.assertEqual((local.hour, local.minute), (5, 30))

    def test_there_is_no_timezone_setting_to_misconfigure(self):
        names = {f.name.lower() for f in dataclasses.fields(LimitConfig)}
        self.assertFalse([n for n in names if "tz" in n or "zone" in n], names)

    def test_reset_is_the_next_midnight_for_every_time_of_day_including_month_and_year_ends(self):
        for now, want in [
            (datetime(2026, 5, 1, 0, 0, 0, tzinfo=UTC), "2026-05-02T00:00:00Z"),       # exactly at a reset: the NEXT one
            (datetime(2026, 5, 1, 0, 0, 0, 1, tzinfo=UTC), "2026-05-02T00:00:00Z"),
            (datetime(2026, 5, 1, 23, 59, 59, 999999, tzinfo=UTC), "2026-05-02T00:00:00Z"),
            (datetime(2026, 12, 31, 23, 59, 59, tzinfo=UTC), "2027-01-01T00:00:00Z"),
            (datetime(2028, 2, 28, 12, 0, 0, tzinfo=UTC), "2028-02-29T00:00:00Z"),      # leap day exists
            (datetime(2028, 2, 29, 12, 0, 0, tzinfo=UTC), "2028-03-01T00:00:00Z"),
            (datetime(2026, 5, 1, 18, 30, 0, tzinfo=UTC), "2026-05-02T00:00:00Z"),     # India's own midnight (18:30Z) is NOT a reset
        ]:
            self.assertEqual(Rig(now).b.next_reset_iso(), want, now)

    def test_seconds_until_reset_is_always_positive_and_never_zero(self):
        self.assertEqual(Rig(at(0, 23, 59, 59, 999999)).b.seconds_until_reset(), 1)
        self.assertEqual(Rig(at(1)).b.seconds_until_reset(), 86_401)  # exactly at a reset: a full day away, not 0
        self.assertEqual(Rig(at(0, 23, 59, 59)).b.seconds_until_reset(), 2)

    def test_the_real_default_clock_is_utc(self):
        # the production clock is datetime.now(timezone.utc): the reset instant can never depend on the server's local zone
        b = AIBudget(cfg(), MemoryStore(clock=Mono()))
        self.assertEqual(b.next_reset().utcoffset(), timedelta(0))
        self.assertEqual((b.next_reset().hour, b.next_reset().minute, b.next_reset().second), (0, 0, 0))
        self.assertGreater(b.seconds_until_reset(), 0)
        self.assertLessEqual(b.seconds_until_reset(), 86_401)


class BoundaryTests(unittest.TestCase):
    def test_just_before_exactly_at_and_just_after_the_reset(self):
        r = Rig(at(0, 23, 59, 59, 999999), GIFTBRO_LIMIT_GLOBAL_AI_PER_DAY=2)
        self.assertTrue(r.take(SID_A).allowed)
        self.assertTrue(r.take(SID_B).allowed)
        d = r.take(SID_A)  # 1 microsecond before the reset: still exhausted (no premature reset)
        self.assertFalse(d.allowed)
        self.assertEqual((d.reason, d.retry_after), ("global_day", 1))
        self.assertEqual(r.b.next_reset_iso(), "2026-05-02T00:00:00Z")

        r.now = at(1)  # exactly at the reset
        self.assertTrue(r.b.check(SID_A).allowed)  # the new day is open...
        self.assertEqual(r.b.next_reset_iso(), "2026-05-03T00:00:00Z")  # ...and the next reset is a full day away
        self.assertTrue(r.take(SID_A).allowed)
        self.assertTrue(r.take(SID_B).allowed)

        r.now = at(1, 0, 0, 0, 1)  # 1 microsecond after: the new day's allowance is spent, it did NOT refill (no double reset)
        d = r.take(SID_A)
        self.assertFalse(d.allowed)
        self.assertEqual(d.retry_after, 86_400)  # 23:59:59.999999 left, plus the 1 s margin
        self.assertEqual(r.b.next_reset_iso(), "2026-05-03T00:00:00Z")

    def test_no_premature_reset_at_any_minute_of_the_day_including_other_countries_midnights(self):
        r = Rig(at(0, 0, 0, 0), GIFTBRO_LIMIT_GLOBAL_AI_PER_DAY=3)
        self.assertEqual(r.drain(), 3)
        local_midnights = {"IST 00:00 = 18:30Z", "US Pacific 00:00 = 08:00Z", "UTC+14 00:00 = 10:00Z", "UTC-12 00:00 = 12:00Z"}
        checked = 0
        for minute in range(1, 24 * 60):  # 00:01 ... 23:59
            r.now = at(0, minute // 60, minute % 60)
            self.assertFalse(r.b.check(SID_A).allowed, f"refilled early at {r.now:%H:%M}Z")
            checked += 1
        r.now = at(0, 23, 59, 59, 999999)
        self.assertFalse(r.take().allowed)
        self.assertEqual(checked, 1439)
        self.assertEqual(len(local_midnights), 4)  # all of those instants were inside the loop above
        r.now = at(1)
        self.assertEqual(r.drain(), 3)  # and the reset did happen at 00:00:00Z

    def test_each_day_gets_exactly_its_allowance_no_more_across_consecutive_rollovers(self):
        r = Rig(at(0), GIFTBRO_LIMIT_GLOBAL_AI_PER_DAY=4, GIFTBRO_LIMIT_SESSION_AI_PER_DAY=4)
        for day in range(4):
            allowed = 0
            for hour in range(24):  # hammer the budget every hour of the day
                r.now = at(day, hour, 30)
                allowed += r.drain()
            self.assertEqual(allowed, 4, f"day {day}")

    def test_checking_at_the_boundary_has_no_side_effects(self):
        r = Rig(at(1), GIFTBRO_LIMIT_GLOBAL_AI_PER_DAY=2)
        for _ in range(200):
            self.assertTrue(r.b.check(SID_A).allowed)
            r.b.next_reset(), r.b.seconds_until_reset(), r.b.next_reset_iso()
        self.assertEqual(r.drain(), 2)  # 200 checks consumed nothing and refilled nothing

    def test_clock_going_backwards_does_not_hand_out_a_second_allowance(self):
        r = Rig(at(0, 23, 0), GIFTBRO_LIMIT_GLOBAL_AI_PER_DAY=2)
        self.assertEqual(r.drain(), 2)
        r.now = at(1, 0, 5)
        self.assertEqual(r.drain(), 2)
        r.now = at(0, 23, 59)  # a clock step back across midnight: day D is still exhausted, not reset again
        self.assertEqual(r.drain(), 0)


class SessionAndGlobalResetTests(unittest.TestCase):
    def test_session_and_global_budgets_both_reset_together_and_independently_per_session(self):
        r = Rig(at(0, 23, 59, 59, 900000), GIFTBRO_LIMIT_GLOBAL_AI_PER_DAY=3, GIFTBRO_LIMIT_SESSION_AI_PER_DAY=2)
        self.assertEqual(r.drain(SID_A), 2)  # A spends its whole day allowance
        self.assertEqual(r.take(SID_B).allowed, True)  # B spends 1; global is now 3 of 3
        self.assertEqual(r.take(SID_B).reason, "global_day")
        self.assertFalse(r.take(SID_A).allowed)  # A is out on both counts (the global one is reported first)
        r.now = at(1)
        self.assertTrue(r.b.check(SID_A).allowed and r.b.check(SID_B).allowed)  # both session budgets are fresh
        a, b = r.drain(SID_A), r.drain(SID_B)
        self.assertEqual(a, 2)  # session cap: A gets exactly its 2, not 2 + leftovers
        self.assertEqual(b, 1)  # B is stopped by the GLOBAL cap (3 - 2 = 1): the global counter also reset, exactly once
        self.assertEqual(r.take(SID_B).reason, "global_day")

    def test_a_session_that_did_not_use_its_allowance_does_not_bank_it(self):
        r = Rig(at(0, 12), GIFTBRO_LIMIT_SESSION_AI_PER_DAY=2)
        r.now = at(1, 12)
        self.assertEqual(r.drain(), 2)

    def test_the_per_minute_window_is_sliding_and_is_not_reset_by_midnight(self):
        r = Rig(at(0, 23, 59, 59), GIFTBRO_LIMIT_SESSION_AI_PER_MIN=2)
        self.assertEqual(r.drain(), 2)
        r.now, r.mono.t = at(1, 0, 0, 1), r.mono.t + 2  # midnight passed, but only 2 s of the 60 s window
        d = r.take()
        self.assertFalse(d.allowed)
        self.assertEqual(d.reason, "session_min")
        r.mono.t += 60
        self.assertTrue(r.take().allowed)


class CrossingTheBoundaryTests(unittest.TestCase):
    def test_a_turn_whose_attempts_straddle_midnight_charges_each_attempt_to_the_day_it_was_made_on(self):
        r = Rig(at(0, 23, 59, 59, 900000), GIFTBRO_LIMIT_GLOBAL_AI_PER_DAY=3)
        self.assertTrue(r.take().allowed)  # attempt 1 at 23:59:59.9 -> day D
        r.now = at(1, 0, 0, 0, 100000)
        self.assertTrue(r.take().allowed)  # attempt 2 at 00:00:00.1 -> day D+1
        self.assertTrue(r.take().allowed)  # attempt 3 at 00:00:00.1 -> day D+1
        self.assertEqual(r.drain(), 1)  # D+1 had 3, 2 used: exactly one left
        r.now = at(0, 23, 59, 59, 950000)  # step back: day D recorded only ONE attempt
        self.assertEqual(r.drain(), 2)

    def test_budget_exhausted_by_attempt_one_is_available_again_for_attempt_two_after_midnight(self):
        r = Rig(at(0, 23, 59, 59, 900000), GIFTBRO_LIMIT_GLOBAL_AI_PER_DAY=1)
        self.assertTrue(r.take().allowed)
        self.assertFalse(r.take().allowed)  # same instant: refused
        r.now = at(1, 0, 0, 0, 100000)
        self.assertTrue(r.take().allowed)  # documented behaviour: the retry in the new day is charged to the new day
        self.assertFalse(r.take().allowed)


def ist(day, h, m, s=0, us=0):
    """An instant written as India Standard Time (UTC+05:30, no DST) on 2026-05-<day>, converted to the UTC the budget reads."""
    return datetime(2026, 5, day, h, m, s, us, tzinfo=IST).astimezone(UTC)


class IstBoundaryTests(unittest.TestCase):
    """The approved acceptance view: the reset as seen in India. The ACTUAL configured reset timezone is UTC (not Asia/Kolkata);
    00:00 UTC happens to be exactly 05:30 IST, so every IST instant below maps to the UTC boundary the code really uses."""

    def test_reported_configuration_is_utc_and_equals_0530_ist(self):
        r = Rig(ist(2, 3, 0))
        self.assertEqual(r.b.next_reset(), ist(2, 5, 30))
        self.assertEqual(r.b.next_reset().utcoffset(), timedelta(0))  # UTC, not +05:30
        self.assertEqual(r.b.next_reset_iso(), "2026-05-02T00:00:00Z")

    def test_immediately_before_exactly_at_and_immediately_after_0530_ist(self):
        r = Rig(ist(2, 5, 29, 59, 999999), GIFTBRO_LIMIT_GLOBAL_AI_PER_DAY=2)
        self.assertEqual(r.drain(), 2)
        d = r.take()
        self.assertEqual((d.allowed, d.reason, d.retry_after), (False, "global_day", 1))  # 05:29:59.999999 IST: no premature reset
        r.now = ist(2, 5, 30)  # exactly 05:30:00 IST
        self.assertEqual(r.drain(), 2)  # reset happened, once
        self.assertEqual(r.b.next_reset(), ist(3, 5, 30))  # the next one is a full day later
        r.now = ist(2, 5, 30, 0, 1)  # 05:30:00.000001 IST
        self.assertFalse(r.take().allowed)  # no duplicate reset: the new day's allowance is still spent

    def test_india_midnight_and_every_other_minute_before_0530_do_not_reset(self):
        r = Rig(ist(1, 5, 30), GIFTBRO_LIMIT_GLOBAL_AI_PER_DAY=2, GIFTBRO_LIMIT_SESSION_AI_PER_DAY=2)
        self.assertEqual(r.drain(), 2)
        t, end, seen_midnight = ist(1, 5, 31), ist(2, 5, 29, 59), False
        while t <= end:
            r.now = t
            if t.astimezone(IST).hour == 0 and t.astimezone(IST).minute == 0:
                seen_midnight = True  # 00:00 IST was inside the loop
            self.assertFalse(r.b.check(SID_A).allowed, f"refilled early at {t.astimezone(IST):%H:%M} IST")
            t += timedelta(minutes=1)
        self.assertTrue(seen_midnight)
        r.now = ist(2, 5, 30)
        self.assertEqual(r.drain(), 2)

    def test_a_turn_crossing_0530_ist_and_both_budgets_reset_exactly_once(self):
        r = Rig(ist(2, 5, 29, 59, 900000), GIFTBRO_LIMIT_GLOBAL_AI_PER_DAY=3, GIFTBRO_LIMIT_SESSION_AI_PER_DAY=2)
        self.assertTrue(r.take(SID_A).allowed)  # attempt 1, before 05:30 IST
        r.now = ist(2, 5, 30, 0, 100000)
        self.assertTrue(r.take(SID_A).allowed)  # attempt 2 of the same turn, after: charged to the new day
        self.assertTrue(r.take(SID_A).allowed)  # new-day session count 2 of 2
        self.assertFalse(r.take(SID_A).allowed)  # session budget of the NEW day is now spent
        self.assertTrue(r.take(SID_B).allowed)  # global new-day count 3 of 3
        self.assertFalse(r.take(SID_B).allowed)
        r.now = ist(2, 5, 29, 59, 950000)  # the old day recorded only ONE attempt from A: it still has 2 global and 1 session left
        self.assertEqual(r.drain(SID_A), 1)
        self.assertEqual(r.drain(SID_B), 1)

    def test_with_the_real_asia_kolkata_zone_database(self):
        try:
            from zoneinfo import ZoneInfo
            kolkata = ZoneInfo("Asia/Kolkata")
        except Exception as exc:  # no IANA database installed on this machine (common on Windows without the tzdata package)
            self.skipTest(f"Asia/Kolkata zone data unavailable: {type(exc).__name__}")
        r = Rig(datetime(2026, 5, 2, 5, 29, 59, 999999, tzinfo=kolkata).astimezone(UTC), GIFTBRO_LIMIT_GLOBAL_AI_PER_DAY=1)
        self.assertEqual(r.drain(), 1)
        self.assertFalse(r.take().allowed)
        r.now = datetime(2026, 5, 2, 5, 30, 0, tzinfo=kolkata).astimezone(UTC)
        self.assertTrue(r.take().allowed)


class ApiBoundaryTests(unittest.TestCase):
    """The same boundary through the real HTTP layer: 503 (global), 429 daily_limit (session) and reset_at."""

    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient

        import api
        from discovery import api_routes
        from discovery.providers.dev_mock import make_dev_mocks
        from discovery.service import DiscoveryService
        cls.api, cls.routes, cls.TestClient = api, api_routes, TestClient
        cls.orig_service = api_routes.service
        cls.service = staticmethod(lambda: DiscoveryService(providers=make_dev_mocks(), llm_extract=lambda *a: None, llm_plan=lambda *a: None))
        cls.KEY = os.environ["GIFTBRO_API_KEYS"].split(",")[0]

    @classmethod
    def tearDownClass(cls):
        cls.routes.service = cls.orig_service
        ratelimit.configure()

    def setUp(self):
        from discovery import llm as llm_mod
        self.api.limiter.reset()
        self.routes.service = self.service()
        self.client = self.TestClient(self.api.app)
        self.addCleanup(ratelimit.configure)
        # The budget pre-flight only applies when AI is enabled, so enable it with a throw-away key (never a real one) and a
        # client that fails the test if anything ever tries to make an outbound call.
        old_key, old_make = os.environ.get("GEMINI_API_KEY"), llm_mod._make_client
        os.environ["GEMINI_API_KEY"] = "fixture-key-not-real"

        def no_outbound(timeout_s):
            raise AssertionError("an outbound Gemini call was attempted in a clock test")

        llm_mod._make_client = no_outbound

        def restore():
            llm_mod._make_client = old_make
            if old_key is None:
                os.environ.pop("GEMINI_API_KEY", None)
            else:
                os.environ["GEMINI_API_KEY"] = old_key

        self.addCleanup(restore)
        self.now = at(0, 23, 59, 59, 500000)

    def arm(self, **kw):
        e = {"GIFTBRO_ENV": "development", "GIFTBRO_SESSION_SECRET": SECRET, "GIFTBRO_LIMIT_IP_PER_MIN": "1000",
             "GIFTBRO_LIMIT_SESSION_PER_MIN": "1000", "GIFTBRO_LIMIT_NEW_SESSIONS_PER_MIN": "1000",
             "GIFTBRO_LIMIT_SESSION_NEW_CONVERSATIONS": "1000"}
        e.update({k: str(v) for k, v in kw.items()})
        ratelimit.configure(e)
        ratelimit.get_budget()._utcnow = lambda: self.now  # the clock under test

    def post(self, sid):
        h = {"X-API-Key": self.KEY, "X-GiftBro-Session": sign_session(SECRET, sid)}
        return self.client.post("/discover/conversations", json={"message": "a gift for my mum"}, headers=h)

    def test_global_budget_503_just_before_midnight_and_service_resumes_exactly_at_midnight(self):
        self.arm(GIFTBRO_LIMIT_GLOBAL_AI_PER_DAY=1)
        ratelimit.get_budget().try_consume(None)  # the single global attempt of day D is spent
        r = self.post(SID_A)
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json()["code"], "service_unavailable")
        self.now = at(0, 23, 59, 59, 999999)
        self.assertEqual(self.post(SID_A).status_code, 503)  # 1 microsecond early: still unavailable
        self.now = at(1)
        r = self.post(SID_A)
        self.assertEqual(r.status_code, 200, r.text)  # exactly at midnight: available again, with no restart

    def test_session_daily_limit_reports_the_exact_reset_and_clears_at_it(self):
        self.arm(GIFTBRO_LIMIT_SESSION_AI_PER_DAY=1)
        ratelimit.get_budget().try_consume(SID_A)
        r = self.post(SID_A)
        self.assertEqual(r.status_code, 429)
        body = r.json()
        self.assertEqual((body["code"], body["reset_at"], body["retry_after"]), ("daily_limit", "2026-05-02T00:00:00Z", 1))
        self.assertEqual(self.post(SID_B).status_code, 200)  # another session was never limited
        self.now = at(1)
        self.assertEqual(self.post(SID_A).status_code, 200)  # reset exactly at the boundary
        self.assertEqual(ratelimit.get_budget().next_reset_iso(), "2026-05-03T00:00:00Z")  # the advertised time moved a full day on

    def test_over_http_at_0530_ist_the_503_ends_and_the_429_reset_at_is_the_same_instant(self):
        self.arm(GIFTBRO_LIMIT_GLOBAL_AI_PER_DAY=1, GIFTBRO_LIMIT_SESSION_AI_PER_DAY=1)
        self.now = ist(2, 5, 29, 59, 500000)
        ratelimit.get_budget().try_consume(SID_A)  # spends the single global attempt and A's single daily attempt
        self.assertEqual(self.post(SID_A).status_code, 503)  # global is reported before the session cap
        self.assertEqual(self.post(SID_B).status_code, 503)
        self.now = ist(2, 5, 30)  # exactly 05:30:00 IST
        self.assertEqual(self.post(SID_A).status_code, 200)
        self.assertEqual(ratelimit.get_budget().next_reset().astimezone(IST).strftime("%H:%M"), "05:30")

        # the session-only case: the 429 advertises the instant that 05:30 IST corresponds to
        self.arm(GIFTBRO_LIMIT_SESSION_AI_PER_DAY=1)
        self.now = ist(2, 5, 29, 59, 500000)
        ratelimit.get_budget().try_consume(SID_A)
        body = self.post(SID_A).json()
        self.assertEqual((body["code"], body["reset_at"]), ("daily_limit", "2026-05-02T00:00:00Z"))
        self.assertEqual(datetime.strptime(body["reset_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC).astimezone(IST).strftime("%H:%M"), "05:30")


if __name__ == "__main__":
    unittest.main()
