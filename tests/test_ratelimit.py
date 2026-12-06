"""Tests for the rate-limit package: storage, configuration, identity, request limits, the AI budget and the API contract.

Run: python -m unittest discover -s tests -v   (these tests never contact Gemini or any retailer)
"""
import os
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("GIFTBRO_API_KEYS", "test-key-0123456789abcdef")
os.environ.setdefault("GIFTBRO_SESSION_SECRET", "test-session-secret-0123456789abcdef-giftbro")

import database  # noqa: E402

_TMP = tempfile.TemporaryDirectory()
database.DB_FILE = Path(_TMP.name) / "ratelimit_test.db"
database.initialize_database()

import ratelimit  # noqa: E402
from ratelimit import (  # noqa: E402
    AIBudget, ConfigError, LimitConfig, MemoryStore, Quota, RateLimitService, identity_from, sign_session, verify_session)
from ratelimit.identity import resolve_ip  # noqa: E402

SECRET = "0123456789abcdef0123456789abcdef"
SID_A, SID_B, SID_C = "A" * 22, "B" * 22, "C" * 22
# Produced independently with Node's crypto (the Next.js side) so both languages are proven to agree.
NODE_VECTOR = "AAAAAAAAAAAAAAAAAAAAAA.qINTmXDVf-vQrBTLenbfEi7qNPxIdWl1OWKgj8ZNcc0"


def env(**kw):
    base = {"GIFTBRO_ENV": "development", "GIFTBRO_SESSION_SECRET": SECRET}
    base.update({k: str(v) for k, v in kw.items()})
    return base


def cfg(**kw):
    return LimitConfig.from_env(env(**kw))


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    def advance(self, s):
        self.t += s


# ------------------------------------------------------------------------------------------------------------------
class StoreContract:
    """Any RateLimitStore (the future shared one too) must pass these. Subclasses provide make_store() -> (store, clock)."""

    def test_sliding_window_limit_retry_after_and_reset(self):
        s, clock = self.make_store()
        q = [Quota("k", 3, 60)]
        for _ in range(3):
            self.assertTrue(s.try_consume(q).allowed)
        out = s.try_consume(q)
        self.assertFalse(out.allowed)
        self.assertEqual(out.failed_index, 0)
        self.assertGreaterEqual(out.retry_after, 1)
        self.assertLessEqual(out.retry_after, 61)
        clock.advance(out.retry_after)  # exactly when we are told to come back
        self.assertTrue(s.try_consume(q).allowed)

    def test_window_slides_instead_of_resetting_all_at_once(self):
        s, clock = self.make_store()
        q = [Quota("k", 2, 60)]
        s.try_consume(q)
        clock.advance(40)
        s.try_consume(q)
        self.assertFalse(s.try_consume(q).allowed)
        clock.advance(21)  # the first hit (61 s ago) has left the window, the second has not
        self.assertTrue(s.try_consume(q).allowed)
        self.assertFalse(s.try_consume(q).allowed)

    def test_rejected_calls_do_not_extend_the_window(self):
        s, clock = self.make_store()
        q = [Quota("k", 1, 60)]
        s.try_consume(q)
        for _ in range(20):
            clock.advance(2)
            self.assertFalse(s.try_consume(q).allowed)
        clock.advance(25)  # 65 s since the only counted hit
        self.assertTrue(s.try_consume(q).allowed)

    def test_fixed_counter_expires(self):
        s, clock = self.make_store()
        q = [Quota("day", 2, 100, fixed=True)]
        self.assertTrue(s.try_consume(q).allowed)
        self.assertTrue(s.try_consume(q).allowed)
        self.assertFalse(s.try_consume(q).allowed)
        clock.advance(101)
        self.assertTrue(s.try_consume(q).allowed)

    def test_all_or_nothing_across_quotas(self):
        s, _ = self.make_store()
        a, b = Quota("a", 5, 60), Quota("b", 1, 60)
        self.assertTrue(s.try_consume([a, b]).allowed)
        out = s.try_consume([a, b])  # b is full
        self.assertFalse(out.allowed)
        self.assertEqual(out.failed_index, 1)
        # the denied call must not have used up any of a's room: 4 more successes on a alone are still available
        for _ in range(4):
            self.assertTrue(s.try_consume([a]).allowed)
        self.assertFalse(s.try_consume([a]).allowed)

    def test_peek_counts_nothing(self):
        s, _ = self.make_store()
        q = [Quota("k", 1, 60)]
        for _ in range(5):
            self.assertTrue(s.peek(q).allowed)
        self.assertTrue(s.try_consume(q).allowed)
        self.assertFalse(s.peek(q).allowed)

    def test_independent_keys(self):
        s, _ = self.make_store()
        self.assertTrue(s.try_consume([Quota("x", 1, 60)]).allowed)
        self.assertFalse(s.try_consume([Quota("x", 1, 60)]).allowed)
        self.assertTrue(s.try_consume([Quota("y", 1, 60)]).allowed)

    def test_reset_forgets_everything(self):
        s, _ = self.make_store()
        s.try_consume([Quota("k", 1, 60)])
        s.reset()
        self.assertTrue(s.try_consume([Quota("k", 1, 60)]).allowed)

    def test_concurrent_requests_never_exceed_the_limit(self):
        s, _ = self.make_store()
        q = [Quota("hot", 50, 60), Quota("hot2", 80, 60)]
        results = []
        lock = threading.Lock()

        def hit():
            r = s.try_consume(q).allowed
            with lock:
                results.append(r)

        with ThreadPoolExecutor(max_workers=32) as pool:
            for _ in range(400):
                pool.submit(hit)
        self.assertEqual(sum(results), 50)  # exactly the limit: no lost updates, no over-admission
        self.assertEqual(len(results), 400)


class MemoryStoreContract(StoreContract, unittest.TestCase):
    def make_store(self):
        clock = Clock()
        return MemoryStore(clock=clock), clock

    def test_memory_is_bounded(self):
        clock = Clock()
        s = MemoryStore(clock=clock, max_keys=50, sweep_every=1)
        for i in range(500):
            s.try_consume([Quota(f"k{i}", 1, 60)])
        self.assertLessEqual(s.size(), 60)


# ------------------------------------------------------------------------------------------------------------------
class ConfigTests(unittest.TestCase):
    def test_defaults_are_the_approved_beta_values(self):
        c = cfg()
        self.assertEqual((c.session_per_min, c.ip_per_min), (60, 120))
        self.assertEqual((c.new_conversations, c.new_conversations_window), (10, 600))
        self.assertEqual((c.ai_per_min, c.ai_per_day, c.global_ai_per_day), (10, 30, 500))
        self.assertEqual(c.new_sessions_per_min, 30)
        self.assertEqual((c.mode, c.backend, c.enabled), ("enforce", "memory", True))
        self.assertEqual(c.trusted_proxies, ())
        self.assertEqual(c.client_ip_header, "")

    def test_every_limit_is_configurable(self):
        c = cfg(GIFTBRO_LIMIT_SESSION_PER_MIN=7, GIFTBRO_LIMIT_IP_PER_MIN=9, GIFTBRO_LIMIT_SESSION_NEW_CONVERSATIONS=2,
                GIFTBRO_LIMIT_SESSION_NEW_CONVERSATIONS_WINDOW_SECONDS=30, GIFTBRO_LIMIT_SESSION_AI_PER_MIN=3,
                GIFTBRO_LIMIT_SESSION_AI_PER_DAY=4, GIFTBRO_LIMIT_GLOBAL_AI_PER_DAY=5, GIFTBRO_LIMIT_NEW_SESSIONS_PER_MIN=6)
        self.assertEqual((c.session_per_min, c.ip_per_min, c.new_conversations, c.new_conversations_window), (7, 9, 2, 30))
        self.assertEqual((c.ai_per_min, c.ai_per_day, c.global_ai_per_day, c.new_sessions_per_min), (3, 4, 5, 6))

    def test_invalid_values_stop_startup(self):
        for bad in ("0", "-1", "abc", "1.5"):
            with self.assertRaises(ConfigError):
                cfg(GIFTBRO_LIMIT_IP_PER_MIN=bad)

    def test_unimplemented_backend_is_refused(self):
        with self.assertRaises(ConfigError) as cm:
            cfg(GIFTBRO_RATELIMIT_BACKEND="redis")
        self.assertIn("not implemented", str(cm.exception))

    def test_bad_mode_is_refused(self):
        with self.assertRaises(ConfigError):
            cfg(GIFTBRO_RATELIMIT_MODE="maybe")

    def test_production_requires_a_strong_secret(self):
        with self.assertRaises(ConfigError):
            LimitConfig.from_env({"GIFTBRO_ENV": "production"})
        with self.assertRaises(ConfigError):
            LimitConfig.from_env({"GIFTBRO_ENV": "production", "GIFTBRO_SESSION_SECRET": "short"})
        from ratelimit.config import DEV_SESSION_SECRET
        with self.assertRaises(ConfigError):
            LimitConfig.from_env({"GIFTBRO_ENV": "production", "GIFTBRO_SESSION_SECRET": DEV_SESSION_SECRET})
        self.assertTrue(LimitConfig.from_env({"GIFTBRO_ENV": "production", "GIFTBRO_SESSION_SECRET": SECRET}).production)

    def test_development_without_secret_uses_the_dev_secret_but_never_production(self):
        from ratelimit.config import DEV_SESSION_SECRET
        with self.assertLogs("giftbro.ratelimit", level="WARNING"):
            c = LimitConfig.from_env({"GIFTBRO_ENV": "development"})
        self.assertEqual(c.session_secret, DEV_SESSION_SECRET)

    def test_bad_trusted_proxy_is_refused(self):
        with self.assertRaises(ConfigError):
            cfg(GIFTBRO_TRUSTED_PROXIES="not-an-ip")


# ------------------------------------------------------------------------------------------------------------------
class IdentityTests(unittest.TestCase):
    def test_sign_and_verify_roundtrip(self):
        tok = sign_session(SECRET, SID_A)
        self.assertEqual(verify_session(SECRET, tok), SID_A)

    def test_matches_the_nextjs_implementation(self):
        self.assertEqual(sign_session(SECRET, "AAAAAAAAAAAAAAAAAAAAAA"), NODE_VECTOR)
        self.assertEqual(verify_session(SECRET, NODE_VECTOR), "AAAAAAAAAAAAAAAAAAAAAA")

    def test_tampered_forged_or_malformed_tokens_are_rejected(self):
        tok = sign_session(SECRET, SID_A)
        sid, sig = tok.split(".")
        for bad in (None, "", "x", sid, sid + ".", "." + sig, f"{SID_B}.{sig}", f"{sid}.{sig[:-1]}A", tok + "x", tok + ".y",
                    f"short.{sig}", "A" * 300, f"{sid} .{sig}"):
            self.assertIsNone(verify_session(SECRET, bad), bad)
        self.assertIsNone(verify_session("another-secret-another-secret-12345", tok))

    def test_a_browser_cannot_choose_its_identity(self):
        c = cfg()
        ident = identity_from({"x-giftbro-session": SID_A}, "10.0.0.1", c)  # unsigned id
        self.assertIsNone(ident.session_id)
        self.assertEqual(ident.session_key, "nosession:10.0.0.1")
        self.assertFalse(identity_from({"x-giftbro-session": sign_session("wrong-secret-wrong-secret-12345678", SID_A),
                                        "x-giftbro-new-session": "1"}, "10.0.0.1", c).new_session)

    def test_new_session_flag_needs_a_valid_session(self):
        c = cfg()
        tok = sign_session(SECRET, SID_A)
        self.assertTrue(identity_from({"x-giftbro-session": tok, "x-giftbro-new-session": "1"}, "1.1.1.1", c).new_session)
        self.assertFalse(identity_from({"x-giftbro-session": tok}, "1.1.1.1", c).new_session)
        self.assertFalse(identity_from({"x-giftbro-new-session": "1"}, "1.1.1.1", c).new_session)

    def test_forwarded_ip_headers_are_ignored_by_default(self):
        c = cfg()
        for h in ({"x-forwarded-for": "9.9.9.9"}, {"x-real-ip": "9.9.9.9"}, {"forwarded": "for=9.9.9.9"}):
            self.assertEqual(identity_from(h, "10.0.0.1", c).ip, "10.0.0.1")

    def test_header_ignored_when_the_peer_is_not_a_trusted_proxy(self):
        c = cfg(GIFTBRO_TRUSTED_PROXIES="10.0.0.0/8", GIFTBRO_CLIENT_IP_HEADER="x-forwarded-for")
        self.assertEqual(resolve_ip("203.0.113.5", "9.9.9.9", c), "203.0.113.5")  # attacker talking to us directly

    def test_header_used_only_for_a_trusted_peer_and_read_from_the_right(self):
        c = cfg(GIFTBRO_TRUSTED_PROXIES="10.0.0.0/8, 127.0.0.1", GIFTBRO_CLIENT_IP_HEADER="x-forwarded-for")
        self.assertEqual(resolve_ip("10.1.1.1", "198.51.100.7", c), "198.51.100.7")
        # a spoofed leftmost entry is ignored; the rightmost non-proxy entry is what OUR proxy saw
        self.assertEqual(resolve_ip("10.1.1.1", "6.6.6.6, 198.51.100.7", c), "198.51.100.7")
        self.assertEqual(resolve_ip("10.1.1.1", "6.6.6.6, 198.51.100.7, 10.2.2.2", c), "198.51.100.7")

    def test_malformed_forwarded_entries_fall_back_to_the_peer(self):
        c = cfg(GIFTBRO_TRUSTED_PROXIES="10.0.0.0/8", GIFTBRO_CLIENT_IP_HEADER="x-forwarded-for")
        for bad in ("garbage", "198.51.100.7, not-an-ip", "', DROP TABLE", ""):
            self.assertEqual(resolve_ip("10.1.1.1", bad, c), "10.1.1.1")

    def test_ipv6_peers(self):
        c = cfg(GIFTBRO_TRUSTED_PROXIES="::1", GIFTBRO_CLIENT_IP_HEADER="x-forwarded-for")
        self.assertEqual(resolve_ip("::1", "2001:db8::5", c), "2001:db8::5")


# ------------------------------------------------------------------------------------------------------------------
def ident(sid=None, ip="10.0.0.1", new=False):
    from ratelimit import Identity
    return Identity(ip=ip, session_id=sid, new_session=new)


class PolicyTests(unittest.TestCase):
    def svc(self, mode="enforce", **kw):
        clock = Clock()
        c = cfg(GIFTBRO_RATELIMIT_MODE=mode, **kw)
        return RateLimitService(c, MemoryStore(clock=clock)), clock

    def test_two_sessions_are_independent(self):
        s, _ = self.svc(GIFTBRO_LIMIT_SESSION_PER_MIN=3)
        for _ in range(3):
            self.assertIsNone(s.check(ident(SID_A)))
        self.assertIsNotNone(s.check(ident(SID_A)))  # A is out
        self.assertIsNone(s.check(ident(SID_B)))  # B is untouched

    def test_session_limit_resets_after_the_window(self):
        s, clock = self.svc(GIFTBRO_LIMIT_SESSION_PER_MIN=2)
        s.check(ident(SID_A)), s.check(ident(SID_A))
        v = s.check(ident(SID_A))
        self.assertEqual(v.scope, "session")
        clock.advance(v.retry_after)
        self.assertIsNone(s.check(ident(SID_A)))

    def test_ip_limit_covers_many_sessions_from_one_address(self):
        s, _ = self.svc(GIFTBRO_LIMIT_IP_PER_MIN=5)
        tokens = [chr(65 + i) * 22 for i in range(10)]
        ok = [s.check(ident(t)) is None for t in tokens]
        self.assertEqual(ok.count(True), 5)  # a fresh session each time does not escape the per-IP cap
        self.assertEqual(s.check(ident("Z" * 22)).scope, "ip")
        self.assertIsNone(s.check(ident("Y" * 22, ip="10.0.0.2")))  # another address is unaffected

    def test_requests_without_a_session_share_one_bucket_per_ip(self):
        s, _ = self.svc(GIFTBRO_LIMIT_SESSION_PER_MIN=2)
        s.check(ident(None)), s.check(ident(None))
        self.assertEqual(s.check(ident(None)).scope, "session")
        self.assertIsNone(s.check(ident(None, ip="10.0.0.9")))

    def test_new_conversation_limit_is_per_session_and_windowed(self):
        s, clock = self.svc(GIFTBRO_LIMIT_SESSION_NEW_CONVERSATIONS=3, GIFTBRO_LIMIT_SESSION_NEW_CONVERSATIONS_WINDOW_SECONDS=600)
        for _ in range(3):
            self.assertIsNone(s.check(ident(SID_A), new_conversation=True))
        v = s.check(ident(SID_A), new_conversation=True)
        self.assertEqual(v.scope, "new_conversation")
        self.assertGreater(v.retry_after, 500)
        self.assertIsNone(s.check(ident(SID_A)))  # ordinary turns in existing conversations are still fine
        self.assertIsNone(s.check(ident(SID_B), new_conversation=True))
        clock.advance(601)
        self.assertIsNone(s.check(ident(SID_A), new_conversation=True))

    def test_only_newly_created_sessions_consume_the_new_session_allowance(self):
        s, _ = self.svc(GIFTBRO_LIMIT_NEW_SESSIONS_PER_MIN=3, GIFTBRO_LIMIT_SESSION_PER_MIN=1000, GIFTBRO_LIMIT_IP_PER_MIN=1000)
        for _ in range(50):  # a valid existing session used again and again
            self.assertIsNone(s.check(ident(SID_A, new=False)))
        for i in range(3):  # three brand-new sessions
            self.assertIsNone(s.check(ident(chr(70 + i) * 22, new=True)))
        v = s.check(ident("K" * 22, new=True))
        self.assertEqual(v.scope, "new_session")
        self.assertIsNone(s.check(ident(SID_A, new=False)))  # reuse still works while minting is blocked

    def test_new_session_cap_is_per_ip(self):
        s, _ = self.svc(GIFTBRO_LIMIT_NEW_SESSIONS_PER_MIN=1)
        self.assertIsNone(s.check(ident(SID_A, ip="1.1.1.1", new=True)))
        self.assertIsNotNone(s.check(ident(SID_B, ip="1.1.1.1", new=True)))
        self.assertIsNone(s.check(ident(SID_C, ip="2.2.2.2", new=True)))

    def test_a_rejected_request_consumes_nothing_at_any_tier(self):
        s, _ = self.svc(GIFTBRO_LIMIT_SESSION_NEW_CONVERSATIONS=1, GIFTBRO_LIMIT_SESSION_PER_MIN=5, GIFTBRO_LIMIT_IP_PER_MIN=1000)
        self.assertIsNone(s.check(ident(SID_A), new_conversation=True))
        for _ in range(50):
            self.assertIsNotNone(s.check(ident(SID_A), new_conversation=True))
        # only the first new conversation used session room: 4 ordinary requests remain (5 - 1)
        ok = sum(1 for _ in range(10) if s.check(ident(SID_A)) is None)
        self.assertEqual(ok, 4)

    def test_log_only_mode_never_blocks(self):
        s, _ = self.svc(mode="log_only", GIFTBRO_LIMIT_SESSION_PER_MIN=1)
        with self.assertLogs("giftbro.ratelimit", level="WARNING") as logs:
            for _ in range(5):
                self.assertIsNone(s.check(ident(SID_A)))
        self.assertTrue(any("WOULD BLOCK" in m for m in logs.output))

    def test_disabled_never_blocks(self):
        s, _ = self.svc(GIFTBRO_RATELIMIT_ENABLED=0, GIFTBRO_LIMIT_SESSION_PER_MIN=1)
        for _ in range(5):
            self.assertIsNone(s.check(ident(SID_A)))

    def test_logs_contain_no_raw_ip_or_session_id(self):
        s, _ = self.svc(GIFTBRO_LIMIT_SESSION_PER_MIN=1)
        s.check(ident(SID_A, ip="203.0.113.77"))
        with self.assertLogs("giftbro.ratelimit", level="WARNING") as logs:
            s.check(ident(SID_A, ip="203.0.113.77"))
        text = " ".join(logs.output)
        self.assertNotIn("203.0.113.77", text)
        self.assertNotIn(SID_A, text)


# ------------------------------------------------------------------------------------------------------------------
class BudgetTests(unittest.TestCase):
    def make(self, **kw):
        clock = Clock()
        now = {"t": datetime(2026, 5, 1, 12, 0, 0, tzinfo=timezone.utc)}
        b = AIBudget(cfg(**kw), MemoryStore(clock=clock), utcnow=lambda: now["t"])
        return b, clock, now

    def test_global_cap_counts_every_attempt_across_sessions(self):
        b, _, _ = self.make(GIFTBRO_LIMIT_GLOBAL_AI_PER_DAY=5, GIFTBRO_LIMIT_SESSION_AI_PER_DAY=100, GIFTBRO_LIMIT_SESSION_AI_PER_MIN=100)
        results = [b.try_consume(sid).allowed for sid in (SID_A, SID_B, SID_C, SID_A, SID_B, SID_C, SID_A)]
        self.assertEqual(results.count(True), 5)
        d = b.try_consume(SID_C)
        self.assertEqual(d.reason, "global_day")

    def test_session_daily_cap(self):
        b, _, _ = self.make(GIFTBRO_LIMIT_SESSION_AI_PER_DAY=3, GIFTBRO_LIMIT_SESSION_AI_PER_MIN=100)
        for _ in range(3):
            self.assertTrue(b.try_consume(SID_A).allowed)
        d = b.try_consume(SID_A)
        self.assertEqual(d.reason, "session_day")
        self.assertTrue(b.try_consume(SID_B).allowed)  # another session still has its own allowance

    def test_session_per_minute_cap_and_retry_after(self):
        b, clock, _ = self.make(GIFTBRO_LIMIT_SESSION_AI_PER_MIN=2)
        b.try_consume(SID_A), b.try_consume(SID_A)
        d = b.try_consume(SID_A)
        self.assertEqual(d.reason, "session_min")
        self.assertTrue(1 <= d.retry_after <= 61)
        clock.advance(d.retry_after)
        self.assertTrue(b.try_consume(SID_A).allowed)

    def test_day_rolls_over_at_utc_midnight(self):
        b, _, now = self.make(GIFTBRO_LIMIT_GLOBAL_AI_PER_DAY=2, GIFTBRO_LIMIT_SESSION_AI_PER_MIN=100)
        b.try_consume(SID_A), b.try_consume(SID_B)
        d = b.try_consume(SID_C)
        self.assertFalse(d.allowed)
        self.assertEqual(d.retry_after, 12 * 3600 + 1)  # 12:00 to the next midnight
        now["t"] = datetime(2026, 5, 2, 0, 0, 1, tzinfo=timezone.utc)
        self.assertTrue(b.try_consume(SID_C).allowed)

    def test_next_reset_is_the_next_utc_midnight(self):
        b, _, now = self.make()
        self.assertEqual(b.next_reset_iso(), "2026-05-02T00:00:00Z")
        now["t"] = datetime(2026, 5, 31, 23, 59, 59, tzinfo=timezone.utc)
        self.assertEqual(b.next_reset_iso(), "2026-06-01T00:00:00Z")
        self.assertEqual(b.seconds_until_reset(), 2)

    def test_a_denied_attempt_consumes_nothing(self):
        b, _, _ = self.make(GIFTBRO_LIMIT_SESSION_AI_PER_MIN=1, GIFTBRO_LIMIT_GLOBAL_AI_PER_DAY=3)
        self.assertTrue(b.try_consume(SID_A).allowed)
        for _ in range(20):
            self.assertFalse(b.try_consume(SID_A).allowed)  # session per-minute full
        self.assertTrue(b.try_consume(SID_B).allowed)  # the global cap only saw ONE attempt from A, not 21
        self.assertTrue(b.try_consume(SID_C).allowed)
        self.assertFalse(b.try_consume("D" * 22).allowed)  # now 3 of 3 are used

    def test_check_counts_nothing(self):
        b, _, _ = self.make(GIFTBRO_LIMIT_GLOBAL_AI_PER_DAY=1)
        for _ in range(10):
            self.assertTrue(b.check(SID_A).allowed)
        self.assertTrue(b.try_consume(SID_A).allowed)
        self.assertFalse(b.check(SID_A).allowed)

    def test_legacy_calls_without_a_session_only_use_the_global_cap(self):
        b, _, _ = self.make(GIFTBRO_LIMIT_GLOBAL_AI_PER_DAY=3, GIFTBRO_LIMIT_SESSION_AI_PER_MIN=1)
        self.assertEqual([b.try_consume(None).allowed for _ in range(4)], [True, True, True, False])

    def test_concurrent_attempts_never_exceed_the_global_cap(self):
        b, _, _ = self.make(GIFTBRO_LIMIT_GLOBAL_AI_PER_DAY=40, GIFTBRO_LIMIT_SESSION_AI_PER_DAY=1000, GIFTBRO_LIMIT_SESSION_AI_PER_MIN=1000)
        out = []
        lock = threading.Lock()

        def go(i):
            d = b.try_consume(chr(65 + i % 20) * 22).allowed
            with lock:
                out.append(d)

        with ThreadPoolExecutor(max_workers=32) as pool:
            for i in range(300):
                pool.submit(go, i)
        self.assertEqual(sum(out), 40)

    def test_disabled_budget_allows_everything(self):
        b, _, _ = self.make(GIFTBRO_RATELIMIT_ENABLED=0, GIFTBRO_LIMIT_GLOBAL_AI_PER_DAY=1)
        self.assertTrue(all(b.try_consume(SID_A).allowed for _ in range(5)))

    def test_log_only_mode_does_not_relax_the_spending_cap(self):
        b, _, _ = self.make(GIFTBRO_RATELIMIT_MODE="log_only", GIFTBRO_LIMIT_GLOBAL_AI_PER_DAY=1)
        self.assertTrue(b.try_consume(SID_A).allowed)
        self.assertFalse(b.try_consume(SID_A).allowed)


# ------------------------------------------------------------------------------------------------------------------
class FakeGemini:
    """Stands in for the Gemini client: counts EVERY outbound attempt and fails them all (no network, no cost)."""

    def __init__(self):
        self.calls = []
        self.models = self

    def generate_content(self, model, **kw):
        self.calls.append(model)
        raise RuntimeError("upstream failure")


class AttemptCountingTests(unittest.TestCase):
    """Every outbound provider attempt is counted, including failed ones, retries and fallback models."""

    def setUp(self):
        from discovery import llm as llm_mod
        self.llm = llm_mod
        self.orig_client = llm_mod._make_client
        self.orig_key = os.environ.get("GEMINI_API_KEY")
        os.environ["GEMINI_API_KEY"] = "fixture-key-not-real"
        llm_mod.reset_model_cooldowns()
        self.fake = FakeGemini()
        llm_mod._make_client = lambda timeout_s: self.fake

    def tearDown(self):
        self.llm._make_client = self.orig_client
        if self.orig_key is None:
            os.environ.pop("GEMINI_API_KEY", None)
        else:
            os.environ["GEMINI_API_KEY"] = self.orig_key
        self.llm.reset_model_cooldowns()
        ratelimit.configure()

    def test_failed_fallback_attempts_all_count(self):
        ratelimit.configure(env(GIFTBRO_LIMIT_GLOBAL_AI_PER_DAY=50))
        with ratelimit.ai_scope(SID_A):
            self.assertIsNone(self.llm.generate_json("x", {}, "conv-count-1"))
        self.assertEqual(len(self.fake.calls), 3)  # primary + two fallbacks, all failed
        # prove they were charged: with a cap of exactly 3 a second call gets nothing
        ratelimit.configure(env(GIFTBRO_LIMIT_GLOBAL_AI_PER_DAY=3))
        self.fake.calls.clear()
        self.llm.reset_model_cooldowns()
        with ratelimit.ai_scope(SID_A) as sc1:
            self.llm.generate_json("x", {}, "conv-count-2")
        self.assertEqual(len(self.fake.calls), 3)
        self.assertIsNone(sc1.denied)
        self.fake.calls.clear()
        self.llm.reset_model_cooldowns()
        with ratelimit.ai_scope(SID_A) as sc2:
            self.assertIsNone(self.llm.generate_json("x", {}, "conv-count-3"))
        self.assertEqual(self.fake.calls, [])  # refused BEFORE any outbound call
        self.assertEqual(sc2.denied.reason, "global_day")

    def test_budget_running_out_mid_turn_stops_further_attempts(self):
        ratelimit.configure(env(GIFTBRO_LIMIT_GLOBAL_AI_PER_DAY=2))
        with ratelimit.ai_scope(SID_A) as sc:
            self.assertIsNone(self.llm.generate_json("x", {}, "conv-mid"))
        self.assertEqual(len(self.fake.calls), 2)  # the third model was never tried
        self.assertEqual(sc.denied.reason, "global_day")

    def test_session_per_minute_budget_counts_attempts_not_questions(self):
        ratelimit.configure(env(GIFTBRO_LIMIT_SESSION_AI_PER_MIN=2))
        with ratelimit.ai_scope(SID_A) as sc:
            self.llm.generate_json("x", {}, "conv-min")
        self.assertEqual(len(self.fake.calls), 2)
        self.assertEqual(sc.denied.reason, "session_min")

    def test_a_skipped_cooled_down_model_is_not_counted(self):
        import time as _t
        import gemini_service as g
        ratelimit.configure(env(GIFTBRO_LIMIT_GLOBAL_AI_PER_DAY=10))
        self.llm._cooldown[g.MODEL_NAME] = _t.time() + 600
        with ratelimit.ai_scope(SID_A):
            self.llm.generate_json("x", {}, "conv-cd")
        self.assertNotIn(g.MODEL_NAME, self.fake.calls)
        self.assertEqual(len(self.fake.calls), len(set(g.FALLBACK_MODELS)))

    def test_legacy_gemini_service_attempts_are_counted_and_refused(self):
        import gemini_service as g
        ratelimit.configure(env(GIFTBRO_LIMIT_GLOBAL_AI_PER_DAY=2))
        client = FakeGemini()
        orig = g._get_client
        g._get_client = lambda: client
        try:
            import pandas as pd
            recs = pd.DataFrame([{"name": "Gift", "category": "c", "price": 100.0, "description": "d", "match_score": 0.5}])
            r = g.generate_gemini_advice(recipient="A", age=20, relationship="Friend", occasion="Birthday", interests="x",
                                         personality="Fun", budget=1000, gift_style="", personalization_level="",
                                         avoid_items="", recommendation_mode="", occasion_importance="", recommendations=recs)
        finally:
            g._get_client = orig
        self.assertIsNone(r)
        self.assertEqual(len(client.calls), 2)  # 3 models would be tried; the third was refused before it left the process


# ------------------------------------------------------------------------------------------------------------------
class ApiContractTests(unittest.TestCase):
    """HTTP behaviour end to end through FastAPI: 429/503 contract, Retry-After, session and IP behaviour."""

    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient

        import api
        from discovery import api_routes
        from discovery import llm as llm_mod
        from discovery.providers.dev_mock import make_dev_mocks
        from discovery.service import DiscoveryService
        cls.api, cls.routes, cls.llm = api, api_routes, llm_mod
        cls.orig_service = api_routes.service
        cls.TestClient = TestClient
        cls.make_service = staticmethod(lambda **kw: DiscoveryService(providers=make_dev_mocks(), **kw))
        cls.KEY = os.environ["GIFTBRO_API_KEYS"].split(",")[0]
        cls.orig_gemini_key = os.environ.get("GEMINI_API_KEY")

    @classmethod
    def tearDownClass(cls):
        cls.routes.service = cls.orig_service
        if cls.orig_gemini_key is None:
            os.environ.pop("GEMINI_API_KEY", None)
        else:
            os.environ["GEMINI_API_KEY"] = cls.orig_gemini_key
        ratelimit.configure()

    def setUp(self):
        self.api.limiter.reset()
        self.routes.service = self.make_service(llm_extract=lambda *a: None, llm_plan=lambda *a: None)
        self.client = self.TestClient(self.api.app)
        self._orig_client = self.llm._make_client
        self.addCleanup(lambda: setattr(self.llm, "_make_client", self._orig_client))
        self.addCleanup(self.llm.reset_model_cooldowns)

    def configure(self, **kw):
        ratelimit.configure(env(**kw))

    def H(self, sid=None, new=False, extra=None):
        h = {"X-API-Key": self.KEY}
        if sid:
            h["X-GiftBro-Session"] = sign_session(SECRET, sid)
        if new:
            h["X-GiftBro-New-Session"] = "1"
        h.update(extra or {})
        return h

    def start(self, **kw):
        return self.client.post("/discover/conversations", json={}, headers=self.H(**kw))

    # --- 429 contract ---
    def test_429_has_retry_after_json_contract_and_leaks_no_numbers(self):
        self.configure(GIFTBRO_LIMIT_SESSION_PER_MIN=2, GIFTBRO_LIMIT_SESSION_NEW_CONVERSATIONS=99)
        for _ in range(2):
            self.assertEqual(self.start(sid=SID_A).status_code, 200)
        r = self.start(sid=SID_A)
        self.assertEqual(r.status_code, 429)
        body = r.json()
        self.assertEqual(set(body), {"detail", "code", "retry_after"})
        self.assertEqual(body["code"], "rate_limited")
        self.assertEqual(body["detail"], "You're making requests a little too quickly. Please wait before trying again.")
        self.assertTrue(1 <= body["retry_after"] <= 61)
        self.assertEqual(r.headers["Retry-After"], str(body["retry_after"]))
        self.assertNotRegex(body["detail"], r"\d")  # no limit, window or budget number in the customer-facing text
        self.assertNotIn("budget", r.text.lower())

    def test_two_independent_sessions(self):
        self.configure(GIFTBRO_LIMIT_SESSION_PER_MIN=3, GIFTBRO_LIMIT_SESSION_NEW_CONVERSATIONS=99)
        codes_a = [self.start(sid=SID_A).status_code for _ in range(5)]
        codes_b = [self.start(sid=SID_B).status_code for _ in range(3)]
        self.assertEqual(codes_a, [200, 200, 200, 429, 429])
        self.assertEqual(codes_b, [200, 200, 200])  # one session exhausting its limit does not affect another

    def test_ip_level_limit_applies_across_sessions(self):
        self.configure(GIFTBRO_LIMIT_IP_PER_MIN=4, GIFTBRO_LIMIT_SESSION_PER_MIN=100)
        codes = [self.start(sid=chr(65 + i) * 22).status_code for i in range(7)]
        self.assertEqual(codes, [200, 200, 200, 200, 429, 429, 429])

    def test_spoofed_forwarded_headers_do_not_change_the_ip_bucket(self):
        self.configure(GIFTBRO_LIMIT_IP_PER_MIN=3, GIFTBRO_LIMIT_SESSION_PER_MIN=100)
        codes = []
        for i in range(5):
            codes.append(self.start(sid=chr(65 + i) * 22, extra={"X-Forwarded-For": f"9.9.9.{i}", "X-Real-IP": f"8.8.8.{i}"}).status_code)
        self.assertEqual(codes, [200, 200, 200, 429, 429])

    def test_forged_session_cannot_pick_its_own_bucket(self):
        self.configure(GIFTBRO_LIMIT_SESSION_PER_MIN=2, GIFTBRO_LIMIT_IP_PER_MIN=100)
        codes = []
        for i in range(4):  # unsigned ids: all land in the shared "no session" bucket for this IP
            h = {"X-API-Key": self.KEY, "X-GiftBro-Session": chr(65 + i) * 22}
            codes.append(self.client.post("/discover/conversations", json={}, headers=h).status_code)
        self.assertEqual(codes, [200, 200, 429, 429])

    def test_new_conversation_limit(self):
        self.configure(GIFTBRO_LIMIT_SESSION_NEW_CONVERSATIONS=2)
        self.assertEqual([self.start(sid=SID_A).status_code for _ in range(3)], [200, 200, 429])
        r = self.start(sid=SID_A)
        self.assertGreater(r.json()["retry_after"], 500)
        self.assertEqual(self.start(sid=SID_B).status_code, 200)

    def test_new_session_creation_limit_counts_only_new_sessions(self):
        self.configure(GIFTBRO_LIMIT_NEW_SESSIONS_PER_MIN=2, GIFTBRO_LIMIT_SESSION_NEW_CONVERSATIONS=99, GIFTBRO_LIMIT_IP_PER_MIN=1000)
        for _ in range(10):  # an existing session used repeatedly does not touch the allowance
            self.assertEqual(self.start(sid=SID_A).status_code, 200)
        codes = [self.start(sid=chr(70 + i) * 22, new=True).status_code for i in range(4)]
        self.assertEqual(codes, [200, 200, 429, 429])
        self.assertEqual(self.start(sid=SID_A).status_code, 200)  # reuse still allowed while minting is blocked

    def test_retry_after_then_reset(self):
        self.configure(GIFTBRO_LIMIT_SESSION_PER_MIN=1, GIFTBRO_LIMIT_SESSION_NEW_CONVERSATIONS=99)
        self.assertEqual(self.start(sid=SID_A).status_code, 200)
        r = self.start(sid=SID_A)
        self.assertEqual(r.status_code, 429)
        # advance the store's clock by the advertised delay
        store = ratelimit.get_service().store
        clock = Clock()
        clock.t = store._clock() + int(r.headers["Retry-After"])
        store._clock = clock
        self.assertEqual(self.start(sid=SID_A).status_code, 200)

    def test_every_discovery_route_is_limited_but_health_is_not(self):
        self.configure(GIFTBRO_LIMIT_SESSION_PER_MIN=3, GIFTBRO_LIMIT_SESSION_NEW_CONVERSATIONS=99)
        cid = self.start(sid=SID_A).json()["conversation_id"]
        self.assertEqual(self.client.get(f"/discover/conversations/{cid}", headers=self.H(SID_A)).status_code, 200)
        self.assertEqual(self.client.get("/discover/providers", headers=self.H(SID_A)).status_code, 200)
        self.assertEqual(self.client.get("/discover/providers", headers=self.H(SID_A)).status_code, 429)
        self.assertEqual(self.client.delete(f"/discover/conversations/{cid}", headers=self.H(SID_A)).status_code, 429)
        self.assertEqual(self.client.get("/health").status_code, 200)  # health is never throttled

    def test_concurrent_requests_admit_exactly_the_limit(self):
        self.configure(GIFTBRO_LIMIT_SESSION_PER_MIN=25, GIFTBRO_LIMIT_SESSION_NEW_CONVERSATIONS=1000, GIFTBRO_LIMIT_IP_PER_MIN=1000)
        headers = self.H(sid=SID_A)

        def one(_):
            c = self.TestClient(self.api.app)
            return c.post("/discover/conversations", json={}, headers=headers).status_code

        with ThreadPoolExecutor(max_workers=16) as pool:
            codes = list(pool.map(one, range(80)))
        self.assertEqual(codes.count(200), 25)
        self.assertEqual(codes.count(429), 55)

    def test_requests_without_the_new_headers_still_work(self):
        self.configure()
        r = self.client.post("/discover/conversations", json={}, headers={"X-API-Key": self.KEY})
        self.assertEqual(r.status_code, 200)
        self.assertIn("conversation_id", r.json())

    def test_missing_or_wrong_api_key_is_still_rejected_first(self):
        self.configure()
        self.assertEqual(self.client.post("/discover/conversations", json={}).status_code, 401)
        self.assertEqual(self.client.post("/discover/conversations", json={}, headers={"X-API-Key": "nope"}).status_code, 401)

    # --- AI budget over HTTP ---
    def with_ai(self, fake=None):
        os.environ["GEMINI_API_KEY"] = "fixture-key-not-real"
        self.llm.reset_model_cooldowns()
        fake = fake or FakeGemini()
        self.llm._make_client = lambda t: fake
        return fake

    def test_global_budget_exhausted_returns_503_before_any_state_change(self):
        self.configure(GIFTBRO_LIMIT_GLOBAL_AI_PER_DAY=1)
        fake = self.with_ai()
        ratelimit.get_budget().try_consume(None)  # spend the single global attempt
        before = len(self.routes.store)
        r = self.client.post("/discover/conversations", json={"message": "a gift for my mum"}, headers=self.H(SID_A))
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json()["code"], "service_unavailable")
        self.assertEqual(r.json()["detail"], "GiftBro's assistant is temporarily unavailable. Please try again later.")
        self.assertEqual(fake.calls, [])  # no outbound attempt was made
        self.assertEqual(len(self.routes.store), before)  # no conversation was created
        self.assertIn("Retry-After", r.headers)

    def test_session_daily_cap_is_429_not_503(self):
        self.configure(GIFTBRO_LIMIT_SESSION_AI_PER_DAY=1, GIFTBRO_LIMIT_SESSION_AI_PER_MIN=50)
        self.with_ai()
        ratelimit.get_budget().try_consume(SID_A)
        r = self.client.post("/discover/conversations", json={"message": "hello there"}, headers=self.H(SID_A))
        self.assertEqual(r.status_code, 429)
        body = r.json()
        self.assertEqual(body["code"], "daily_limit")
        self.assertEqual(body["detail"], "You've reached your daily GiftBro AI limit. Your allowance will reset at the displayed time.")
        self.assertEqual(set(body), {"detail", "code", "retry_after", "reset_at"})
        self.assertGreater(body["retry_after"], 0)
        # the advertised instant is the next 00:00 UTC, and agrees with retry_after (so no misleading time can be shown)
        reset = datetime.strptime(body["reset_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        self.assertEqual((reset.hour, reset.minute, reset.second), (0, 0, 0))
        left = (reset - datetime.now(timezone.utc)).total_seconds()
        self.assertLessEqual(abs(left - body["retry_after"]), 3)
        self.assertGreater(left, 0)
        self.assertLessEqual(left, 86_401)
        other = self.client.post("/discover/conversations", json={"message": "hello there"}, headers=self.H(SID_B))
        self.assertEqual(other.status_code, 200)  # another session is unaffected

    def test_session_per_minute_ai_cap_is_429(self):
        self.configure(GIFTBRO_LIMIT_SESSION_AI_PER_MIN=1)
        self.with_ai()
        ratelimit.get_budget().try_consume(SID_A)
        r = self.client.post("/discover/conversations", json={"message": "hello there"}, headers=self.H(SID_A))
        self.assertEqual(r.status_code, 429)
        self.assertEqual(r.json()["code"], "rate_limited")

    def test_turns_that_never_use_the_ai_are_not_blocked_by_an_exhausted_budget(self):
        self.configure(GIFTBRO_LIMIT_GLOBAL_AI_PER_DAY=1)
        self.with_ai()
        cid = self.start(sid=SID_A).json()["conversation_id"]  # no message: no AI
        ratelimit.get_budget().try_consume(None)
        r = self.client.post(f"/discover/conversations/{cid}/actions", json={"action": "skip"}, headers=self.H(SID_A))
        self.assertEqual(r.status_code, 200)

    def test_budget_exhausted_mid_turn_degrades_that_turn_visibly(self):
        from discovery import llm as llm_mod
        self.configure(GIFTBRO_LIMIT_GLOBAL_AI_PER_DAY=2)
        fake = self.with_ai()
        self.routes.service = self.make_service(llm_extract=lambda m, cur, cid: llm_mod.generate_json("x", {}, cid) and None,
                                                llm_plan=lambda *a: None)
        r = self.client.post("/discover/conversations", json={"message": "hmm let me think about this one now"}, headers=self.H(SID_A))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(fake.calls), 2)  # exactly the budget; the third attempt was never made
        self.assertTrue(any("basic matching" in n for n in r.json()["notices"]))

    def test_responses_never_expose_budget_numbers_or_infrastructure(self):
        self.configure(GIFTBRO_LIMIT_GLOBAL_AI_PER_DAY=1, GIFTBRO_LIMIT_SESSION_AI_PER_DAY=7)
        self.with_ai()
        ratelimit.get_budget().try_consume(None)
        r = self.client.post("/discover/conversations", json={"message": "hello there"}, headers=self.H(SID_A))
        body = r.json()
        self.assertEqual(set(body), {"detail", "code", "retry_after"})
        visible = f'{body["detail"]} {body["code"]}'.lower()  # everything except the countdown seconds
        for word in ("memory", "redis", "budget", "store", "500", "30", "10", "7"):
            self.assertNotIn(word, visible, word)
        self.assertNotRegex(visible, r"\d")

    def test_startup_configuration_failure_is_loud(self):
        with self.assertRaises(ConfigError):
            ratelimit.configure({"GIFTBRO_ENV": "production"})
        ratelimit.configure()


if __name__ == "__main__":
    unittest.main()
