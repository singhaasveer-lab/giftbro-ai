"""Deferred per-address limits (project decision, 2026-11-22).

While every visitor reaches the API from the same address (loopback: local development, or our own Next.js server before hosting is
chosen) per-address counters would be ONE counter for everyone, so one visitor could lock all the others out. They are therefore
not applied to shared addresses. Per-session limits, the global AI budget, the service-wide emergency ceilings and the per-account lockout still apply.
The per-address machinery stays in place and is exercised here for real client addresses and with enforcement forced on.
Forwarded headers are never trusted blindly. Run: python -m unittest tests.test_shared_address -v
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("GIFTBRO_API_KEYS", "test-key-0123456789abcdef")
os.environ.setdefault("GIFTBRO_SESSION_SECRET", "test-session-secret-0123456789abcdef-giftbro")

import database  # noqa: E402

_TMP = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
database.DB_FILE = Path(_TMP.name) / "shared_address_unused.db"
database.initialize_database()

import security  # noqa: E402
from argon2 import PasswordHasher  # noqa: E402

import accounts  # noqa: E402
import ratelimit  # noqa: E402
from ratelimit.errors import RateLimitError  # noqa: E402
from ratelimit import Identity, LimitConfig, MemoryStore, RateLimitService, identity_from, is_shared_address, sign_session  # noqa: E402

SECRET = "0123456789abcdef0123456789abcdef"
PW = "Correct-Horse-9x"
_REAL = security._hasher


def setUpModule():
    security._hasher = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)  # tests only


def tearDownModule():
    security._hasher = _REAL


def cfg(**kw):
    e = {"GIFTBRO_ENV": "development", "GIFTBRO_SESSION_SECRET": SECRET}
    e.update({k: str(v) for k, v in kw.items()})
    return LimitConfig.from_env(e)


class ClassificationTests(unittest.TestCase):
    def test_only_loopback_unspecified_or_missing_addresses_are_shared(self):
        for shared in ("127.0.0.1", "127.5.5.5", "::1", "0.0.0.0", "unknown", ""):
            self.assertTrue(is_shared_address(shared), shared)
        for real in ("203.0.113.9", "198.51.100.7", "2001:db8::1", "10.0.0.5", "192.168.1.20"):
            self.assertFalse(is_shared_address(real), real)

    def test_identity_marks_loopback_peers_shared_and_real_peers_not(self):
        h = {}
        self.assertTrue(identity_from(h, "127.0.0.1", cfg()).ip_shared)
        self.assertTrue(identity_from(h, None, cfg()).ip_shared)
        self.assertFalse(identity_from(h, "203.0.113.9", cfg()).ip_shared)

    def test_forwarded_headers_are_never_trusted_blindly(self):
        spoof = {"x-forwarded-for": "198.51.100.77", "x-real-ip": "198.51.100.77"}
        # no trusted proxies configured: the claim is ignored, the address stays loopback and shared
        i = identity_from(spoof, "127.0.0.1", cfg(GIFTBRO_CLIENT_IP_HEADER="x-forwarded-for"))
        self.assertEqual((i.ip, i.ip_shared), ("127.0.0.1", True))
        # trusted proxies configured, but the SENDER is not one of them: still ignored
        c = cfg(GIFTBRO_TRUSTED_PROXIES="10.0.0.0/8", GIFTBRO_CLIENT_IP_HEADER="x-forwarded-for")
        i = identity_from(spoof, "127.0.0.1", c)
        self.assertEqual((i.ip, i.ip_shared), ("127.0.0.1", True))
        # only a configured proxy may vouch for a real client address; then per-address limits apply to that client
        i = identity_from(spoof, "10.1.2.3", c)
        self.assertEqual((i.ip, i.ip_shared), ("198.51.100.77", False))
        loop = cfg(GIFTBRO_TRUSTED_PROXIES="127.0.0.1/32", GIFTBRO_CLIENT_IP_HEADER="x-forwarded-for")
        i = identity_from(spoof, "127.0.0.1", loop)
        self.assertEqual((i.ip, i.ip_shared), ("198.51.100.77", False))

    def test_the_opt_in_setting_forces_per_address_limits_on(self):
        self.assertFalse(identity_from({}, "127.0.0.1", cfg(GIFTBRO_ENFORCE_SHARED_IP_LIMITS="1")).ip_shared)
        self.assertTrue(identity_from({}, "127.0.0.1", cfg(GIFTBRO_ENFORCE_SHARED_IP_LIMITS="0")).ip_shared)


class PolicyTests(unittest.TestCase):
    def svc(self, **kw):
        c = cfg(GIFTBRO_LIMIT_IP_PER_MIN=5, GIFTBRO_LIMIT_SESSION_PER_MIN=1000, GIFTBRO_LIMIT_NEW_SESSIONS_PER_MIN=1000, **kw)
        return RateLimitService(c, MemoryStore())

    def ident(self, ip, i, shared, new=False):
        return Identity(ip=ip, session_id=f"{i:022d}", new_session=new, ip_shared=shared)

    def test_a_shared_address_is_not_limited_per_address_even_with_many_visitors(self):
        s = self.svc()
        for i in range(200):  # 200 different visitors behind one loopback address
            self.assertIsNone(s.check(self.ident("127.0.0.1", i, True)), i)

    def test_a_real_client_address_is_still_limited_per_address(self):
        s = self.svc()
        out = [s.check(self.ident("203.0.113.9", i, False)) for i in range(8)]
        self.assertEqual([o is None for o in out], [True] * 5 + [False] * 3)

    def test_per_session_limits_still_apply_on_a_shared_address(self):
        c = cfg(GIFTBRO_LIMIT_IP_PER_MIN=5, GIFTBRO_LIMIT_SESSION_PER_MIN=3)
        s = RateLimitService(c, MemoryStore())
        same = self.ident("127.0.0.1", 1, True)
        self.assertEqual([s.check(same) is None for _ in range(5)], [True, True, True, False, False])
        self.assertIsNone(s.check(self.ident("127.0.0.1", 2, True)))  # another visitor is unaffected

    def test_on_a_shared_address_visitors_do_not_share_the_per_address_new_session_limit(self):
        c = cfg(GIFTBRO_LIMIT_NEW_SESSIONS_PER_MIN=3, GIFTBRO_LIMIT_SESSION_PER_MIN=1000)
        s = RateLimitService(c, MemoryStore())
        out = [s.check(self.ident("127.0.0.1", i, True, new=True), new_conversation=True) for i in range(150)]
        self.assertEqual([o for o in out if o is not None], [])

    def test_the_service_wide_ceilings_still_stop_a_flood_and_consume_nothing_when_refused(self):
        for setting, scope in (("GIFTBRO_LIMIT_GLOBAL_NEW_SESSIONS_PER_MIN", "global_new_session"),
                               ("GIFTBRO_LIMIT_GLOBAL_NEW_CONVERSATIONS_PER_MIN", "global_new_conversation")):
            s = RateLimitService(cfg(**{setting: 3, "GIFTBRO_LIMIT_SESSION_PER_MIN": 2}), MemoryStore())
            out = [s.check(self.ident("127.0.0.1", i, True, new=True), new_conversation=True) for i in range(5)]
            self.assertEqual([o is None for o in out], [True, True, True, False, False])
            self.assertEqual(out[3].scope, scope)
            # the refused visitor kept their own allowance, and someone already here carries on
            again = self.ident("127.0.0.1", 4, True)
            self.assertEqual([s.check(again) is None for _ in range(3)], [True, True, False])
            self.assertIsNone(s.check(self.ident("127.0.0.1", 0, True)))
            with self.assertRaises(RateLimitError) as busy:
                s.enforce(self.ident("127.0.0.1", 9, True, new=True), new_conversation=True)
            self.assertEqual((busy.exception.status, busy.exception.code), (503, "service_unavailable"))

    def test_a_real_client_address_keeps_its_own_new_session_limit(self):
        s = RateLimitService(cfg(GIFTBRO_LIMIT_NEW_SESSIONS_PER_MIN=3, GIFTBRO_LIMIT_SESSION_PER_MIN=1000), MemoryStore())
        out = [s.check(self.ident("203.0.113.7", i, False, new=True)) for i in range(5)]
        self.assertEqual([o is None for o in out], [True, True, True, False, False])
        self.assertEqual(out[3].scope, "new_session")
        self.assertIsNone(s.check(self.ident("203.0.113.8", 9, False, new=True)))

    def test_the_global_ai_budget_does_not_depend_on_the_address(self):
        from ratelimit import AIBudget
        b = AIBudget(cfg(GIFTBRO_LIMIT_GLOBAL_AI_PER_DAY=2, GIFTBRO_LIMIT_SESSION_AI_PER_MIN=100), MemoryStore())
        self.assertEqual([b.try_consume(f"{i:022d}").allowed for i in range(4)], [True, True, False, False])


class AccountsHttpTests(unittest.TestCase):
    """Through the real HTTP layer with the client address the API actually sees."""

    @classmethod
    def setUpClass(cls):
        import api
        from fastapi.testclient import TestClient
        cls.api, cls.TC = api, TestClient
        cls.KEY = os.environ["GIFTBRO_API_KEYS"].split(",")[0]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(lambda: ratelimit.configure())

    def stack(self, peer, **limits):
        e = {"GIFTBRO_ENV": "development", "GIFTBRO_SESSION_SECRET": SECRET, "GIFTBRO_LIMIT_IP_PER_MIN": "5000",
             "GIFTBRO_LIMIT_SESSION_PER_MIN": "5000", "GIFTBRO_LIMIT_NEW_SESSIONS_PER_MIN": "5000", "GIFTBRO_LIMIT_SESSION_NEW_CONVERSATIONS": "5000"}
        e.update({k: str(v) for k, v in limits.items() if k.startswith("GIFTBRO_LIMIT") or k.startswith("GIFTBRO_ENFORCE")})
        ratelimit.configure(e)
        self.api.limiter.reset()
        accounts.configure({"GIFTBRO_ACCOUNTS_DB": str(Path(self.tmp.name) / "a.db"), "GIFTBRO_LEGACY_DB": str(Path(self.tmp.name) / "none.db"),
                            **{k: str(v) for k, v in limits.items() if not k.startswith(("GIFTBRO_LIMIT", "GIFTBRO_ENFORCE"))}}, secret=SECRET)
        return self.TC(self.api.app, client=(peer, 50000))

    def post(self, c, path, **json):
        return c.post(path, json=json, headers={"X-API-Key": self.KEY})

    def test_on_loopback_one_visitors_failed_logins_do_not_lock_other_users_out(self):
        c = self.stack("127.0.0.1")
        self.assertEqual(self.post(c, "/auth/register", email="victim@example.com", password=PW).status_code, 201)
        codes = [self.post(c, "/auth/login", email=f"nobody{i}@example.com", password="Wrong-Pass-123").status_code for i in range(60)]
        self.assertEqual(set(codes), {401})  # sixty failures across accounts: never a lockout from the address scopes
        self.assertEqual(self.post(c, "/auth/login", email="victim@example.com", password=PW).status_code, 200)

    def test_on_loopback_the_per_account_lockout_still_protects_each_account(self):
        c = self.stack("127.0.0.1", GIFTBRO_AUTH_FAILS_PER_ACCOUNT=6)
        self.post(c, "/auth/register", email="target@example.com", password=PW)
        codes = [self.post(c, "/auth/login", email="target@example.com", password="Wrong-Pass-123").status_code for _ in range(6)]
        self.assertEqual(codes, [401] * 6)
        r = self.post(c, "/auth/login", email="target@example.com", password=PW)  # the right password is refused while locked
        self.assertEqual((r.status_code, r.json()["code"]), (429, "login_locked"))
        self.assertIn("Retry-After", r.headers)
        self.assertEqual(self.post(c, "/auth/register", email="other@example.com", password=PW).status_code, 201)  # others unaffected

    def test_on_loopback_signups_are_not_capped_per_address(self):
        c = self.stack("127.0.0.1", GIFTBRO_REGISTER_PER_HOUR=2)
        codes = [self.post(c, "/auth/register", email=f"u{i}@example.com", password=PW).status_code for i in range(6)]
        self.assertEqual(codes, [201] * 6)

    def test_for_a_real_client_address_the_per_address_limits_still_work(self):
        c = self.stack("203.0.113.9", GIFTBRO_AUTH_FAILS_PER_IP=7, GIFTBRO_REGISTER_PER_HOUR=2)
        self.post(c, "/auth/register", email="a@example.com", password=PW)
        self.post(c, "/auth/register", email="b@example.com", password=PW)
        self.assertEqual(self.post(c, "/auth/register", email="c@example.com", password=PW).status_code, 429)  # per-address sign-up cap
        for i in range(7):
            self.post(c, "/auth/login", email=f"nobody{i}@example.com", password="Wrong-Pass-123")
        r = self.post(c, "/auth/login", email="a@example.com", password=PW)
        self.assertEqual((r.status_code, r.json()["code"]), (429, "login_locked"))  # per-address failure scope

    def test_enforcement_can_be_forced_on_for_a_loopback_deployment(self):
        c = self.stack("127.0.0.1", GIFTBRO_ENFORCE_SHARED_IP_LIMITS=1, GIFTBRO_REGISTER_PER_HOUR=2)
        codes = [self.post(c, "/auth/register", email=f"f{i}@example.com", password=PW).status_code for i in range(3)]
        self.assertEqual(codes, [201, 201, 429])

    def test_a_forged_forwarded_header_cannot_dodge_or_aim_the_limits(self):
        c = self.stack("127.0.0.1", GIFTBRO_REGISTER_PER_HOUR=2)
        for i in range(5):  # claiming a different address each time changes nothing: it is ignored and the address stays shared
            r = c.post("/auth/register", json={"email": f"s{i}@example.com", "password": PW},
                       headers={"X-API-Key": self.KEY, "X-Forwarded-For": f"198.51.100.{i}"})
            self.assertEqual(r.status_code, 201)

    def test_discovery_on_loopback_is_limited_per_session_not_per_address(self):
        c = self.stack("127.0.0.1", GIFTBRO_LIMIT_IP_PER_MIN=3, GIFTBRO_LIMIT_SESSION_PER_MIN=4)
        ok = 0
        for i in range(12):  # 12 different visitors from one loopback address; per-address cap of 3 would have refused 9 of them
            h = {"X-API-Key": self.KEY, "X-GiftBro-Session": sign_session(SECRET, f"{i:022d}")}
            ok += c.post("/discover/conversations", json={}, headers=h).status_code == 200
        self.assertEqual(ok, 12)
        h = {"X-API-Key": self.KEY, "X-GiftBro-Session": sign_session(SECRET, "Z" * 22)}
        codes = [c.get("/discover/providers", headers=h).status_code for _ in range(6)]
        self.assertEqual(codes, [200] * 4 + [429] * 2)  # one visitor going too fast is still limited

    def test_a_real_client_address_still_gets_the_per_address_discovery_limit(self):
        c = self.stack("203.0.113.9", GIFTBRO_LIMIT_IP_PER_MIN=3)
        codes = []
        for i in range(6):
            h = {"X-API-Key": self.KEY, "X-GiftBro-Session": sign_session(SECRET, f"{i:022d}")}
            codes.append(c.get("/discover/providers", headers=h).status_code)
        self.assertEqual(codes, [200] * 3 + [429] * 3)


if __name__ == "__main__":
    unittest.main()
