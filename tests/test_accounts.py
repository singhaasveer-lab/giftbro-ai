"""Phase 5 tests: accounts, sessions, lockout, CSRF, IDOR, consents, recipients/memories, preferences, export, deletion, admin, legacy claim.

Each test gets its own temporary account database. Nothing here contacts Gemini or any retailer, and the real giftbro.db is never opened.
Run: python -m unittest tests.test_accounts -v
"""
import hashlib
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("GIFTBRO_API_KEYS", "test-key-0123456789abcdef")
os.environ.setdefault("GIFTBRO_SESSION_SECRET", "test-session-secret-0123456789abcdef-giftbro")

import database  # noqa: E402

_TMP = tempfile.TemporaryDirectory()
database.DB_FILE = Path(_TMP.name) / "accounts_test_legacy_unused.db"
database.initialize_database()

import security  # noqa: E402
from argon2 import PasswordHasher  # noqa: E402

import accounts  # noqa: E402
import ratelimit  # noqa: E402
from accounts import AccountError, Accounts, AccountsConfig  # noqa: E402
from accounts import db as adb  # noqa: E402
from accounts import service as account_service  # noqa: E402  (its _sha256 is the session-token digest: tokens are 256-bit random values)

def q(path, sql, *args):
    """One-off read/write against a database file that always closes its connection (Windows will not delete an open file)."""
    c = sqlite3.connect(str(path))
    try:
        cur = c.execute(sql, args)
        c.commit()
        return cur.fetchall()
    finally:
        c.close()


def tmpdir():
    return tempfile.TemporaryDirectory(ignore_cleanup_errors=True)


SECRET = "0123456789abcdef0123456789abcdef"
PW = "Correct-Horse-9x"
PW2 = "Another-Horse-42y"
_FAST = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)  # tests only: keeps hashing fast; production uses the real defaults
_REAL_HASHER = security._hasher


def setUpModule():
    security._hasher = _FAST


def tearDownModule():
    security._hasher = _REAL_HASHER


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tmpdir()
        self.addCleanup(self.tmp.cleanup)
        self.dbpath = Path(self.tmp.name) / "acc.db"
        self.legacy = Path(self.tmp.name) / "legacy.db"
        self.acc = self.make()

    def make(self, **env):
        e = {"GIFTBRO_ACCOUNTS_DB": str(self.dbpath), "GIFTBRO_LEGACY_DB": str(self.legacy)}
        e.update({k: str(v) for k, v in env.items()})
        return Accounts(AccountsConfig.from_env(e), SECRET)

    def reg(self, email="ann@example.com", pw=PW, ip="10.0.0.1", name="Ann"):
        return self.acc.register(email, pw, name, ip, "pytest")

    def raw(self, sql, *args):
        return q(self.dbpath, sql, *args)

    def err(self, fn, *a, **kw) -> AccountError:
        with self.assertRaises(AccountError) as cm:
            fn(*a, **kw)
        return cm.exception


# ------------------------------------------------------------------------------------------------------------------
class MigrationTests(Base):
    def setUp(self):
        from unittest import mock

        from accounts import backups

        patcher = mock.patch.dict("os.environ", {"GIFTBRO_BACKUP_KEY": backups.new_key()})
        patcher.start()
        self.addCleanup(patcher.stop)
        super().setUp()

    def test_creates_schema_and_is_idempotent_without_extra_backups(self):
        self.assertEqual(adb.current_version(self.dbpath), 5)
        self.assertEqual(adb.migrate(self.dbpath), [])
        self.assertEqual([p.name for p in self.dbpath.parent.glob("acc.db.bak-*")], [])

    def test_pending_migration_on_an_existing_database_is_backed_up_first_and_keeps_data(self):
        path = Path(self.tmp.name) / "step.db"
        adb.migrate(path, target=1)
        q(path, "INSERT INTO users(id,email,password_hash,created_at) VALUES ('u1','a@b.co','x','2026-01-01T00:00:00Z')")
        self.assertEqual(adb.migrate(path), [2, 3, 4, 5])
        self.assertEqual(len(list(path.parent.glob("step.db.bak-*-v1.enc"))), 1)
        self.assertEqual(q(path, "SELECT COUNT(*) FROM users")[0][0], 1)

    def test_explicit_rollback_removes_only_the_newer_tables(self):
        self.reg()
        self.assertEqual(adb.rollback(self.dbpath, 1), [5, 4, 3, 2])
        self.assertEqual(adb.current_version(self.dbpath), 1)
        names = {r[0] for r in self.raw("SELECT name FROM sqlite_master WHERE type='table'")}
        for gone in ("legacy_claims", "password_resets", "gift_history", "wishlist_items", "bundles", "occasions", "occasion_states"):
            self.assertNotIn(gone, names)
        self.assertIn("users", names)
        self.assertEqual(self.raw("SELECT COUNT(*) FROM users")[0][0], 1)
        self.assertTrue(list(self.dbpath.parent.glob("acc.db.bak-*-pre-rollback-v5.enc")))
        self.assertEqual(adb.migrate(self.dbpath), [2, 3, 4, 5])  # and forward again

    def test_a_failing_migration_leaves_no_half_applied_schema(self):
        path = Path(self.tmp.name) / "bad.db"
        good = list(adb.MIGRATIONS)
        adb.MIGRATIONS[:] = good + [(99, "bad", "CREATE TABLE t_ok(x); CREATE TABLE users(x);", "")]  # 'users' already exists -> error
        try:
            with self.assertRaises(sqlite3.Error):
                adb.migrate(path)
        finally:
            adb.MIGRATIONS[:] = good
        self.assertEqual(adb.current_version(path), 5)
        names = {r[0] for r in q(path, "SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertNotIn("t_ok", names)


# ------------------------------------------------------------------------------------------------------------------
class RegistrationTests(Base):
    def test_register_returns_a_session_and_stores_an_argon2id_hash_not_the_password(self):
        out = self.reg()
        self.assertEqual(out["user"]["email"], "ann@example.com")
        self.assertEqual(out["user"]["role"], "user")
        self.assertTrue(out["session_token"] and out["csrf_token"] and out["max_age"] > 0)
        h = self.raw("SELECT password_hash FROM users")[0][0]
        self.assertTrue(h.startswith("$argon2id$"))
        self.assertNotIn(PW, h)

    def test_session_tokens_are_stored_only_as_a_hash(self):
        out = self.reg()
        tok = out["session_token"]
        self.assertEqual(self.raw("SELECT token_hash FROM sessions")[0][0], account_service._sha256(tok))
        self.assertNotIn(tok.encode(), self.dbpath.read_bytes())
        self.assertNotIn(out["csrf_token"].encode(), self.dbpath.read_bytes())

    def test_email_is_normalised_and_duplicates_are_refused_generically(self):
        self.reg("Ann@Example.com")
        for dup in ("ann@example.com", " ANN@EXAMPLE.COM ", "Ann@Example.com"):
            e = self.err(self.acc.register, dup, PW2, None, "10.0.0.2", "t")
            self.assertEqual((e.status, e.code), (409, "cannot_register"))
        self.assertEqual(self.raw("SELECT COUNT(*) FROM users")[0][0], 1)

    def test_invalid_emails_and_weak_passwords_are_rejected(self):
        for bad in ("", "nope", "a@b", "a b@c.com", "@c.com", "a@@c.com", "x" * 300 + "@c.com", "a@c.c"):
            self.assertEqual(self.err(self.acc.register, bad, PW, None, "1.1.1.1", "t").code, "invalid_email", bad)
        for pw in ("short1A", "alllowercase123", "ALLUPPERCASE123", "NoDigitsHereAtAll", "A" * 129 + "a1"):
            self.assertEqual(self.err(self.acc.register, "b@example.com", pw, None, "1.1.1.1", "t").code, "weak_password", pw)
        self.assertEqual(self.err(self.acc.register, "jonathan@example.com", "Xjonathan-Pass-9", None, "1.1.1.1", "t").code, "weak_password")
        self.assertEqual(self.raw("SELECT COUNT(*) FROM users")[0][0], 0)

    def test_closed_registration_and_ip_limit(self):
        closed = self.make(GIFTBRO_REGISTRATION_ENABLED="0")
        self.assertEqual(self.err(closed.register, "c@example.com", PW, None, "1.1.1.1", "t").code, "registration_closed")
        limited = Accounts(AccountsConfig.from_env({"GIFTBRO_ACCOUNTS_DB": str(self.dbpath), "GIFTBRO_REGISTER_PER_HOUR": "2"}), SECRET,
                           store=ratelimit.MemoryStore())
        limited.register("d1@example.com", PW, None, "9.9.9.9", "t")
        limited.register("d2@example.com", PW, None, "9.9.9.9", "t")
        e = self.err(limited.register, "d3@example.com", PW, None, "9.9.9.9", "t")
        self.assertEqual((e.status, e.code), (429, "rate_limited"))
        self.assertGreater(e.retry_after, 0)
        limited.register("d4@example.com", PW, None, "8.8.8.8", "t")  # another address is unaffected


class LoginTests(Base):
    def test_success_and_a_new_session_every_time(self):
        self.reg()
        a = self.acc.login("ann@example.com", PW, "10.0.0.1", "t")
        b = self.acc.login("ANN@example.com", PW, "10.0.0.1", "t")
        self.assertNotEqual(a["session_token"], b["session_token"])
        self.assertNotEqual(a["csrf_token"], b["csrf_token"])
        self.assertTrue(self.acc.authenticate(a["session_token"]))
        self.assertTrue(self.acc.authenticate(b["session_token"]))

    def test_unknown_account_and_wrong_password_look_identical(self):
        self.reg()
        e1 = self.err(self.acc.login, "ann@example.com", "Wrong-Password-1", "1.1.1.1", "t")
        e2 = self.err(self.acc.login, "nobody@example.com", "Wrong-Password-1", "1.1.1.1", "t")
        e3 = self.err(self.acc.login, "not-an-email", "Wrong-Password-1", "1.1.1.1", "t")
        self.assertEqual((e1.status, e1.code, e1.detail), (e2.status, e2.code, e2.detail))
        self.assertEqual((e1.status, e1.code, e1.detail), (e3.status, e3.code, e3.detail))

    def test_disabled_accounts_cannot_sign_in_and_are_not_told_why(self):
        self.reg()
        self.raw("UPDATE users SET disabled_at = '2026-01-01T00:00:00Z'")
        e = self.err(self.acc.login, "ann@example.com", PW, "1.1.1.1", "t")
        self.assertEqual((e.status, e.code), (401, "invalid_credentials"))

    def test_lockout_per_account_and_address_with_retry_after_and_no_oracle(self):
        self.reg()
        for _ in range(5):
            self.assertEqual(self.err(self.acc.login, "ann@example.com", "Bad-Password-1", "7.7.7.7", "t").code, "invalid_credentials")
        e = self.err(self.acc.login, "ann@example.com", "Bad-Password-1", "7.7.7.7", "t")
        self.assertEqual((e.status, e.code), (429, "login_locked"))
        self.assertTrue(1 <= e.retry_after <= 15 * 60 + 1)
        self.assertIn("Retry-After", e.headers())
        # the RIGHT password does not get through while locked (so a lock can't be used to confirm a guess)
        self.assertEqual(self.err(self.acc.login, "ann@example.com", PW, "7.7.7.7", "t").code, "login_locked")
        # a different address is not locked by the per-(account, address) rule
        self.assertTrue(self.acc.login("ann@example.com", PW, "6.6.6.6", "t")["session_token"])

    def test_the_lock_lifts_when_the_failures_age_out_and_success_clears_the_count(self):
        self.reg()
        for _ in range(5):
            self.err(self.acc.login, "ann@example.com", "Bad-Password-1", "7.7.7.7", "t")
        self.raw("UPDATE login_attempts SET at = '2020-01-01T00:00:00Z'")
        self.assertTrue(self.acc.login("ann@example.com", PW, "7.7.7.7", "t")["session_token"])
        for _ in range(4):
            self.err(self.acc.login, "ann@example.com", "Bad-Password-1", "7.7.7.7", "t")
        self.acc.login("ann@example.com", PW, "7.7.7.7", "t")  # a success wipes the earlier failures
        for _ in range(4):
            self.assertEqual(self.err(self.acc.login, "ann@example.com", "Bad-Password-1", "7.7.7.7", "t").code, "invalid_credentials")

    def test_distributed_guessing_against_one_account_and_credential_stuffing_from_one_address_are_limited(self):
        a = self.make(GIFTBRO_AUTH_FAILS_PER_ACCOUNT=6, GIFTBRO_AUTH_FAILS_PER_IP=7)
        a.register("ann@example.com", PW, None, "10.0.0.1", "t")
        for i in range(6):  # six different addresses, one failure each
            self.assertEqual(self.err(a.login, "ann@example.com", "Bad-Password-1", f"20.0.0.{i}", "t").code, "invalid_credentials")
        self.assertEqual(self.err(a.login, "ann@example.com", PW, "20.0.0.99", "t").code, "login_locked")  # account-wide lock
        for i in range(7):  # one address, seven different accounts
            self.err(a.login, f"user{i}@example.com", "Bad-Password-1", "30.0.0.1", "t")
        self.assertEqual(self.err(a.login, "another@example.com", "Bad-Password-1", "30.0.0.1", "t").code, "login_locked")

    def test_lockout_records_only_hashes_never_the_email_or_address(self):
        self.reg()
        self.err(self.acc.login, "ann@example.com", "Bad-Password-1", "203.0.113.9", "t")
        blob = self.dbpath.read_bytes()
        self.assertNotIn(b"203.0.113.9", blob)
        row = self.raw("SELECT email_hash, ip_hash FROM login_attempts")[0]
        self.assertTrue(all(len(x) >= 32 for x in row))


class SessionTests(Base):
    def test_authenticate_rejects_garbage_expired_idle_disabled_and_logged_out(self):
        s = self.reg()
        tok = s["session_token"]
        for bad in (None, "", "x", "A" * 500, tok + "x", tok[:-1]):
            self.assertIsNone(self.acc.authenticate(bad))
        ctx = self.acc.authenticate(tok)
        self.assertEqual((ctx["email"], ctx["role"]), ("ann@example.com", "user"))
        self.raw("UPDATE sessions SET expires_at = '2020-01-01T00:00:00Z'")  # absolute expiry
        self.assertIsNone(self.acc.authenticate(tok))
        self.assertEqual(self.raw("SELECT COUNT(*) FROM sessions")[0][0], 0)  # and it is removed
        t2 = self.acc.login("ann@example.com", PW, "1.1.1.1", "t")["session_token"]
        self.raw("UPDATE sessions SET last_seen_at = '2020-01-01T00:00:00Z'")  # idle timeout
        self.assertIsNone(self.acc.authenticate(t2))
        t3 = self.acc.login("ann@example.com", PW, "1.1.1.1", "t")["session_token"]
        self.raw("UPDATE users SET disabled_at = '2026-01-01T00:00:00Z'")
        self.assertIsNone(self.acc.authenticate(t3))
        self.raw("UPDATE users SET disabled_at = NULL")
        t4 = self.acc.login("ann@example.com", PW, "1.1.1.1", "t")["session_token"]
        self.acc.logout(t4)
        self.assertIsNone(self.acc.authenticate(t4))

    def test_csrf_tokens_are_per_session_and_verified_in_constant_time_form(self):
        a = self.reg()
        b = self.acc.login("ann@example.com", PW, "1.1.1.1", "t")
        ha, hb = (account_service._sha256(x["session_token"]) for x in (a, b))
        self.assertTrue(self.acc.check_csrf(ha, a["csrf_token"]))
        self.assertFalse(self.acc.check_csrf(ha, b["csrf_token"]))
        self.assertFalse(self.acc.check_csrf(ha, None))
        self.assertFalse(self.acc.check_csrf(ha, ""))
        self.assertTrue(self.acc.check_csrf(hb, b["csrf_token"]))
        other = Accounts(AccountsConfig.from_env({"GIFTBRO_ACCOUNTS_DB": str(self.dbpath)}), "a-different-secret-0123456789abcdef-xx")
        self.assertFalse(other.check_csrf(ha, a["csrf_token"]))  # tokens are bound to the server secret

    def test_changing_the_password_signs_out_other_sessions_but_not_this_one(self):
        a = self.reg()
        b = self.acc.login("ann@example.com", PW, "1.1.1.1", "t")
        ctx = self.acc.authenticate(a["session_token"])
        self.acc.change_password(ctx["user_id"], PW, PW2, "1.1.1.1", ctx["session_id"])
        self.assertTrue(self.acc.authenticate(a["session_token"]))
        self.assertIsNone(self.acc.authenticate(b["session_token"]))
        self.assertEqual(self.err(self.acc.login, "ann@example.com", PW, "1.1.1.1", "t").code, "invalid_credentials")
        self.assertTrue(self.acc.login("ann@example.com", PW2, "1.1.1.1", "t"))

    def test_password_change_needs_the_current_password_and_a_strong_new_one(self):
        a = self.reg()
        ctx = self.acc.authenticate(a["session_token"])
        self.assertEqual(self.err(self.acc.change_password, ctx["user_id"], "Wrong-Password-1", PW2, "1.1.1.1", None).code, "reauth_failed")
        self.assertEqual(self.err(self.acc.change_password, ctx["user_id"], PW, "weak", "1.1.1.1", None).code, "weak_password")
        self.assertEqual(self.err(self.acc.change_password, ctx["user_id"], PW, PW, "1.1.1.1", None).code, "weak_password")
        for _ in range(5):  # wrong guesses here feed the same lockout as login
            self.err(self.acc.change_password, ctx["user_id"], "Wrong-Password-1", PW2, "5.5.5.5", None)
        self.assertEqual(self.err(self.acc.change_password, ctx["user_id"], PW, PW2, "5.5.5.5", None).code, "login_locked")


# ------------------------------------------------------------------------------------------------------------------
class ConsentAndRecipientTests(Base):
    def setUp(self):
        super().setUp()
        self.s = self.reg()
        self.uid = self.s["user"]["id"]

    def rec(self, **kw):
        d = {"name": "Mum", "relationship": "Parent", "traits": {"practical": 0.8, "creative": 0.2}}
        d.update(kw)
        return self.acc.create_recipient(self.uid, d)

    def test_every_consent_starts_off(self):
        c = self.acc.get_consents(self.uid)
        self.assertEqual([x["kind"] for x in c], list(adb.CONSENT_KINDS))
        self.assertFalse(any(x["granted"] for x in c))

    def test_recipient_crud_with_traits(self):
        r = self.rec(birthday_month_day="02-29", age_band="adult")
        self.assertFalse(r["memory_enabled"])
        self.assertEqual(r["traits"], {"creative": 0.2, "practical": 0.8})
        u = self.acc.update_recipient(self.uid, r["id"], {"name": "Mother", "traits": {"luxury": 1.0}})
        self.assertEqual((u["name"], u["traits"]), ("Mother", {"luxury": 1.0}))
        self.assertEqual(len(self.acc.list_recipients(self.uid)), 1)
        self.acc.delete_recipient(self.uid, r["id"])
        self.assertEqual(self.acc.list_recipients(self.uid), [])
        self.assertEqual(self.raw("SELECT COUNT(*) FROM recipient_traits")[0][0], 0)  # cascade

    def test_unknown_traits_and_the_recipient_cap_are_enforced(self):
        self.assertEqual(self.err(self.acc.create_recipient, self.uid, {"name": "X", "traits": {"nonsense": 0.5}}).code, "invalid_trait")
        small = self.make(GIFTBRO_MAX_RECIPIENTS=2)
        u = small.register("cap@example.com", PW, None, "1.1.1.1", "t")["user"]["id"]
        small.create_recipient(u, {"name": "a"}), small.create_recipient(u, {"name": "b"})
        self.assertEqual(self.err(small.create_recipient, u, {"name": "c"}).code, "limit_reached")

    def test_memory_is_off_by_default_and_needs_BOTH_the_consent_and_the_recipient_switch(self):
        r = self.rec()
        self.assertEqual(self.err(self.acc.add_memory, self.uid, r["id"], "likes", "tea").code, "memory_disabled")
        self.assertEqual(self.err(self.acc.update_recipient, self.uid, r["id"], {"memory_enabled": True}).code, "consent_required")
        self.assertEqual(self.err(self.acc.create_recipient, self.uid, {"name": "Z", "memory_enabled": True}).code, "consent_required")
        self.acc.set_consent(self.uid, "memory", True)
        self.assertEqual(self.err(self.acc.add_memory, self.uid, r["id"], "likes", "tea").code, "memory_disabled")  # consent alone is not enough
        self.acc.update_recipient(self.uid, r["id"], {"memory_enabled": True})
        m = self.acc.add_memory(self.uid, r["id"], "likes", "green tea")
        self.assertEqual((m["kind"], m["text"]), ("likes", "green tea"))
        self.assertEqual(self.acc.update_memory(self.uid, r["id"], m["id"], "dislikes", "black tea")["kind"], "dislikes")
        self.assertEqual(len(self.acc.list_memories(self.uid, r["id"])), 1)
        self.acc.delete_memory(self.uid, r["id"], m["id"])
        self.assertEqual(self.acc.list_memories(self.uid, r["id"]), [])

    def test_withdrawing_consent_or_switching_memory_off_erases_the_memories(self):
        self.acc.set_consent(self.uid, "memory", True)
        r1, r2 = self.rec(name="A", memory_enabled=True), self.rec(name="B", memory_enabled=True)
        for r in (r1, r2):
            self.acc.add_memory(self.uid, r["id"], "note", "something")
        self.acc.update_recipient(self.uid, r1["id"], {"memory_enabled": False})
        self.assertEqual(self.raw("SELECT COUNT(*) FROM recipient_memories")[0][0], 1)
        self.acc.set_consent(self.uid, "memory", False)
        self.assertEqual(self.raw("SELECT COUNT(*) FROM recipient_memories")[0][0], 0)
        self.assertEqual(self.raw("SELECT SUM(memory_enabled) FROM recipients")[0][0], 0)
        self.acc.set_consent(self.uid, "memory", True)  # re-consenting does not bring memory back on by itself
        self.assertEqual(self.err(self.acc.add_memory, self.uid, r2["id"], "note", "x").code, "memory_disabled")

    def test_clear_all_memories_and_memory_cap(self):
        small = self.make(GIFTBRO_MAX_MEMORIES=2)
        u = small.register("mem@example.com", PW, None, "1.1.1.1", "t")["user"]["id"]
        small.set_consent(u, "memory", True)
        r = small.create_recipient(u, {"name": "R", "memory_enabled": True})
        small.add_memory(u, r["id"], "note", "1"), small.add_memory(u, r["id"], "note", "2")
        self.assertEqual(self.err(small.add_memory, u, r["id"], "note", "3").code, "limit_reached")
        self.assertEqual(small.clear_memories(u, r["id"]), 2)

    def test_preferences_round_trip_and_default_empty(self):
        self.assertEqual(self.acc.get_preferences(self.uid), {"preferences": {}, "updated_at": None})
        out = self.acc.put_preferences(self.uid, {"default_budget_max": 3000, "gift_style": ["minimal"]})
        self.assertEqual(out["preferences"], {"default_budget_max": 3000, "gift_style": ["minimal"]})
        self.assertTrue(out["updated_at"])


class IdorTests(Base):
    """User B can never see, change or delete user A's objects; the answer is 404, the same as for something that does not exist."""

    def setUp(self):
        super().setUp()
        self.a = self.reg("a@example.com")["user"]["id"]
        self.b = self.reg("b@example.com", PW2)["user"]["id"]
        self.acc.set_consent(self.a, "memory", True)
        self.rec = self.acc.create_recipient(self.a, {"name": "Secret", "memory_enabled": True, "traits": {"luxury": 0.5}})
        self.mem = self.acc.add_memory(self.a, self.rec["id"], "likes", "private detail")
        self.acc.set_consent(self.b, "memory", True)

    def assert404(self, fn, *a):
        e = self.err(fn, *a)
        self.assertEqual((e.status, e.code), (404, "not_found"))

    def test_every_object_operation_returns_404_to_another_user(self):
        rid, mid = self.rec["id"], self.mem["id"]
        self.assert404(self.acc.get_recipient, self.b, rid)
        self.assert404(self.acc.update_recipient, self.b, rid, {"name": "hacked"})
        self.assert404(self.acc.delete_recipient, self.b, rid)
        self.assert404(self.acc.list_memories, self.b, rid)
        self.assert404(self.acc.add_memory, self.b, rid, "note", "planted")
        self.assert404(self.acc.update_memory, self.b, rid, mid, None, "changed")
        self.assert404(self.acc.delete_memory, self.b, rid, mid)
        self.assert404(self.acc.clear_memories, self.b, rid)
        self.assert404(self.acc.get_recipient, self.b, "00000000-0000-0000-0000-000000000000")  # same answer as "does not exist"
        self.assertEqual(self.acc.list_recipients(self.b), [])
        # nothing of A's changed
        r = self.acc.get_recipient(self.a, rid)
        self.assertEqual((r["name"], len(r["memories"]), r["memories"][0]["text"]), ("Secret", 1, "private detail"))

    def test_a_memory_id_cannot_be_reached_through_another_recipient_of_the_same_user(self):
        other = self.acc.create_recipient(self.a, {"name": "Other", "memory_enabled": True})
        self.assert404(self.acc.update_memory, self.a, other["id"], self.mem["id"], None, "x")
        self.assert404(self.acc.delete_memory, self.a, other["id"], self.mem["id"])

    def test_deleting_a_users_account_does_not_touch_another_users_data(self):
        self.acc.delete_account(self.b, PW2, "1.1.1.1")
        self.assertEqual(len(self.acc.list_recipients(self.a)), 1)


class DashboardExportDeletionTests(Base):
    def setUp(self):
        super().setUp()
        self.s = self.reg("zed@example.com", name="Zed")
        self.uid = self.s["user"]["id"]
        self.acc.set_consent(self.uid, "memory", True)
        self.rid = self.acc.create_recipient(self.uid, {"name": "Pat", "memory_enabled": True, "traits": {"creative": 0.9}})["id"]
        self.acc.add_memory(self.uid, self.rid, "likes", "pottery")
        self.acc.put_preferences(self.uid, {"default_budget_max": 2500})

    def test_dashboard_reports_real_data_and_labels_the_unbuilt_parts_empty(self):
        d = self.acc.dashboard(self.acc.authenticate(self.s["session_token"]))
        self.assertEqual(d["counts"], {"recipients": 1, "memories_enabled_recipients": 1})
        self.assertEqual(d["recipients"][0]["name"], "Pat")
        self.assertEqual(d["recipients"][0]["trait_count"], 1)
        self.assertEqual(d["preferences"], {"default_budget_max": 2500})
        self.assertEqual((d["occasions"], d["wishlists"], d["recent_conversations"]), ([], [], []))
        self.assertEqual(d["legacy"], {"claim_available": False, "owns_legacy_data": False})
        self.assertNotIn("password_hash", str(d))

    def test_export_contains_the_users_data_and_no_secrets(self):
        x = self.acc.export(self.uid)
        self.assertEqual(x["user"]["email"], "zed@example.com")
        self.assertEqual(x["recipients"][0]["memories"][0]["text"], "pottery")
        self.assertEqual(x["preferences"], {"default_budget_max": 2500})
        text = str(x)
        for secret in ("password_hash", "$argon2", self.s["session_token"], "token_hash", "csrf"):
            self.assertNotIn(secret, text)

    def test_wrong_password_deletes_nothing(self):
        self.assertEqual(self.err(self.acc.delete_account, self.uid, "Wrong-Password-1", "1.1.1.1").code, "reauth_failed")
        self.assertEqual(self.raw("SELECT COUNT(*) FROM users")[0][0], 1)
        self.assertEqual(len(self.acc.list_recipients(self.uid)), 1)

    def test_deletion_removes_every_row_and_every_trace_of_the_user(self):
        self.acc.login("zed@example.com", "Wrong-Password-1", "1.1.1.1", "t") if False else None
        self.assertEqual(self.err(self.acc.login, "zed@example.com", "Wrong-Password-1", "4.4.4.4", "t").code, "invalid_credentials")  # leaves a login_attempts row
        self.acc.delete_account(self.uid, PW, "1.1.1.1")
        tables = [r[0] for r in self.raw("SELECT name FROM sqlite_master WHERE type='table' AND name NOT IN ('schema_migrations','sqlite_sequence')")]
        left = {t: self.raw(f"SELECT COUNT(*) FROM {t}")[0][0] for t in tables}
        self.assertEqual({t: n for t, n in left.items() if t not in ("audit_log",)}, {t: 0 for t in tables if t != "audit_log"}, left)
        audit = self.raw("SELECT actor_user_id, action, object_id FROM audit_log")
        self.assertEqual([(a[0], a[1]) for a in audit], [(None, "account_deleted")])
        blob = self.dbpath.read_bytes()
        for trace in (b"zed@example.com", self.uid.encode(), b"Pat", b"pottery", b"Zed"):
            self.assertNotIn(trace, blob, trace)
        self.assertIsNone(self.acc.authenticate(self.s["session_token"]))
        self.reg("zed@example.com")  # the address can be used again

    def test_profile_update(self):
        u = self.acc.update_profile(self.uid, "Zed Z", "en-IN")
        self.assertEqual((u["display_name"], u["locale"]), ("Zed Z", "en-IN"))


class AdminAndLegacyTests(Base):
    def setUp(self):
        super().setUp()
        self.admin = self.acc.create_admin("root@example.com", PW)
        self.user = self.reg("u@example.com", PW2)["user"]

    def test_admin_is_created_only_through_the_cli_path_and_has_the_admin_role(self):
        self.assertEqual(self.admin["role"], "admin")
        self.assertEqual(self.user["role"], "user")
        self.assertEqual(self.err(self.acc.require_admin, {"role": "user"}).status, 403)
        self.acc.require_admin({"role": "admin"})

    def test_listing_never_exposes_hashes_or_content_and_disable_ends_sessions(self):
        out = self.acc.admin_list_users(50, 0)
        self.assertEqual(out["total"], 2)
        self.assertNotIn("password", str(out).lower())
        tok = self.acc.login("u@example.com", PW2, "1.1.1.1", "t")["session_token"]
        self.acc.admin_set_disabled(self.admin["id"], self.user["id"], True)
        self.assertIsNone(self.acc.authenticate(tok))
        self.assertEqual(self.err(self.acc.login, "u@example.com", PW2, "1.1.1.1", "t").code, "invalid_credentials")
        self.acc.admin_set_disabled(self.admin["id"], self.user["id"], False)
        self.assertTrue(self.acc.login("u@example.com", PW2, "1.1.1.1", "t"))

    def test_an_admin_cannot_disable_themselves_or_the_last_admin(self):
        self.assertEqual(self.err(self.acc.admin_set_disabled, self.admin["id"], self.admin["id"], True).code, "not_allowed")
        second = self.acc.create_admin("root2@example.com", PW)
        self.acc.admin_set_disabled(self.admin["id"], second["id"], True)
        self.assertEqual(self.err(self.acc.admin_set_disabled, second["id"], self.admin["id"], True).code, "not_allowed")
        self.assertEqual(self.err(self.acc.admin_set_disabled, self.admin["id"], "no-such-user", True).status, 404)

    # --- legacy claim
    def build_legacy(self):
        c = sqlite3.connect(str(self.legacy))
        try:
          c.executescript("""
        CREATE TABLE recommendation_history (id INTEGER PRIMARY KEY, created_at TEXT, recipient TEXT, age INTEGER, relationship TEXT,
            occasion TEXT, interests TEXT, personality TEXT, budget INTEGER, selected_gifts TEXT);
        CREATE TABLE favorite_gifts (id INTEGER PRIMARY KEY, created_at TEXT, gift_name TEXT UNIQUE, category TEXT, price REAL,
            match_score REAL, description TEXT, personalization TEXT);
        INSERT INTO recommendation_history VALUES (1,'2026-01-01','Sam',30,'Friend','Birthday','books','Calm',2000,'Novel'),
                                                  (2,'2026-01-02','Lee',40,'Parent','Anniversary','tea','Warm',1500,'Teapot');
        INSERT INTO favorite_gifts VALUES (1,'2026-01-03','Teapot','Home',999.0,0.8,'A pot','');
        """)
          c.commit()
        finally:
          c.close()
        return hashlib.sha256(self.legacy.read_bytes()).hexdigest()

    def test_claim_is_off_by_default(self):
        self.build_legacy()
        self.assertEqual(self.err(self.acc.claim_legacy, self.user["id"], PW2, "1.1.1.1").code, "claim_disabled")

    def test_claim_copies_once_never_touches_the_legacy_file_and_needs_the_password(self):
        before = self.build_legacy()
        on = self.make(GIFTBRO_LEGACY_CLAIM_ENABLED="1")
        self.assertEqual(self.err(on.claim_legacy, self.user["id"], "Wrong-Password-1", "1.1.1.1").code, "reauth_failed")
        self.assertEqual(on.dashboard({"user_id": self.user["id"], "email": "u@example.com", "role": "user", "display_name": None, "token_hash": "x"})["legacy"],
                         {"claim_available": True, "owns_legacy_data": False})
        self.assertEqual(on.claim_legacy(self.user["id"], PW2, "1.1.1.1"), {"history_rows": 2, "favorites_rows": 1})
        self.assertEqual(self.err(on.claim_legacy, self.user["id"], PW2, "1.1.1.1").code, "already_claimed")
        self.assertEqual(self.err(on.claim_legacy, self.admin["id"], PW, "1.1.1.1").code, "already_claimed")  # nobody else can claim it either
        self.assertEqual(hashlib.sha256(self.legacy.read_bytes()).hexdigest(), before)  # legacy file is byte-identical
        x = on.export(self.user["id"])
        self.assertEqual((len(x["legacy_history"]), len(x["legacy_favorites"])), (2, 1))
        self.assertEqual(self.raw("SELECT COUNT(*) FROM owned_legacy_history WHERE user_id = ?", self.admin["id"])[0][0], 0)

    def test_missing_legacy_file_is_a_clean_404(self):
        on = self.make(GIFTBRO_LEGACY_CLAIM_ENABLED="1")
        self.assertEqual(self.err(on.claim_legacy, self.user["id"], PW2, "1.1.1.1").code, "no_legacy_data")


# ------------------------------------------------------------------------------------------------------------------
class HttpTests(unittest.TestCase):
    """The same rules through the real HTTP layer: API key, session header, CSRF, validation, 404/403/401 semantics."""

    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient

        import api
        cls.api, cls.TestClient = api, TestClient
        cls.KEY = os.environ["GIFTBRO_API_KEYS"].split(",")[0]

    def setUp(self):
        self.tmp = tmpdir()
        self.addCleanup(self.tmp.cleanup)
        generous = {"GIFTBRO_ENV": "development", "GIFTBRO_SESSION_SECRET": SECRET, "GIFTBRO_LIMIT_IP_PER_MIN": "5000",
                    "GIFTBRO_LIMIT_SESSION_PER_MIN": "5000", "GIFTBRO_LIMIT_NEW_SESSIONS_PER_MIN": "5000", "GIFTBRO_LIMIT_SESSION_NEW_CONVERSATIONS": "5000"}
        ratelimit.configure(generous)
        self.api.limiter.reset()
        self.acc = accounts.configure({"GIFTBRO_ACCOUNTS_DB": str(Path(self.tmp.name) / "http.db"), "GIFTBRO_REGISTER_PER_HOUR": "1000",
                                       "GIFTBRO_LEGACY_DB": str(Path(self.tmp.name) / "none.db")}, secret=SECRET)
        self.addCleanup(lambda: ratelimit.configure())
        self.c = self.TestClient(self.api.app)

    def H(self, session=None, csrf=None, key=True):
        h = {}
        if key:
            h["X-API-Key"] = self.KEY
        if session:
            h["X-GiftBro-Auth"] = session
        if csrf:
            h["X-CSRF-Token"] = csrf
        return h

    def signup(self, email="h@example.com", pw=PW):
        r = self.c.post("/auth/register", json={"email": email, "password": pw, "display_name": "H"}, headers=self.H())
        self.assertEqual(r.status_code, 201, r.text)
        b = r.json()
        return b["session_token"], b["csrf_token"], b["user"]

    def test_the_api_key_is_still_required_for_every_account_route(self):
        for method, path in (("post", "/auth/register"), ("post", "/auth/login"), ("get", "/auth/me"), ("get", "/dashboard"), ("get", "/recipients"), ("get", "/admin/users")):
            r = getattr(self.c, method)(path, headers=self.H(key=False))
            self.assertEqual(r.status_code, 401, path)

    def test_signed_out_requests_are_401_and_a_bad_token_is_401(self):
        for path in ("/auth/me", "/dashboard", "/recipients", "/account/export", "/account/consents", "/account/preferences"):
            self.assertEqual(self.c.get(path, headers=self.H()).status_code, 401, path)
            self.assertEqual(self.c.get(path, headers=self.H(session="not-a-session")).status_code, 401, path)

    def test_register_login_me_logout_end_to_end(self):
        tok, csrf, user = self.signup()
        me = self.c.get("/auth/me", headers=self.H(tok)).json()
        self.assertEqual(me["user"]["email"], "h@example.com")
        self.assertEqual(me["csrf_token"], csrf)
        text = self.c.get("/auth/me", headers=self.H(tok)).text
        for hidden in ("password_hash", "token_hash", "$argon2"):
            self.assertNotIn(hidden, text)
        out = self.c.post("/auth/login", json={"email": "h@example.com", "password": PW}, headers=self.H()).json()
        self.assertNotEqual(out["session_token"], tok)
        self.assertEqual(self.c.post("/auth/logout", headers=self.H(out["session_token"], out["csrf_token"])).status_code, 204)
        self.assertEqual(self.c.get("/auth/me", headers=self.H(out["session_token"])).status_code, 401)
        self.assertEqual(self.c.get("/auth/me", headers=self.H(tok)).status_code, 200)  # the other session lives on

    def test_logout_needs_csrf_when_signed_in_but_never_fails_when_signed_out(self):
        tok, csrf, _ = self.signup()
        self.assertEqual(self.c.post("/auth/logout", headers=self.H(tok)).status_code, 403)
        self.assertEqual(self.c.get("/auth/me", headers=self.H(tok)).status_code, 200)
        self.assertEqual(self.c.post("/auth/logout", headers=self.H()).status_code, 204)

    def test_login_failures_are_generic_and_lock_out_over_http(self):
        self.signup()
        codes = [self.c.post("/auth/login", json={"email": "h@example.com", "password": "Bad-Password-1"}, headers=self.H()) for _ in range(6)]
        self.assertEqual([r.status_code for r in codes], [401] * 5 + [429])
        self.assertIn("Retry-After", codes[-1].headers)
        self.assertEqual(codes[-1].json()["code"], "login_locked")
        unknown = self.c.post("/auth/login", json={"email": "nobody@example.com", "password": "Bad-Password-1"}, headers=self.H())
        self.assertEqual(unknown.json()["detail"], codes[0].json()["detail"])

    def test_csrf_is_required_on_every_state_changing_route_and_never_on_reads(self):
        tok, csrf, _ = self.signup()
        for method, path, body in (("post", "/recipients", {"name": "x"}), ("put", "/account/consents", {"kind": "memory", "granted": True}),
                                   ("put", "/account/preferences", {}), ("patch", "/account/profile", {"display_name": "n"}),
                                   ("post", "/auth/password", {"current_password": PW, "new_password": PW2}), ("delete", "/account", {"password": PW})):
            r = self.c.request(method.upper(), path, json=body, headers=self.H(tok))
            self.assertEqual((r.status_code, r.json()["code"]), (403, "csrf_failed"), path)
            r = self.c.request(method.upper(), path, json=body, headers=self.H(tok, "0" * 64))
            self.assertEqual(r.status_code, 403, path)
        self.assertEqual(self.c.get("/recipients", headers=self.H(tok)).status_code, 200)  # reads need no CSRF token
        self.assertEqual(self.c.post("/recipients", json={"name": "x"}, headers=self.H(tok, csrf)).status_code, 201)
        # a CSRF token from ANOTHER session does not work
        tok2, csrf2, _ = self.signup("other@example.com")
        self.assertEqual(self.c.post("/recipients", json={"name": "y"}, headers=self.H(tok, csrf2)).status_code, 403)

    def test_idor_over_http_other_users_objects_are_404_and_unchanged(self):
        ta, ca, _ = self.signup("a@example.com")
        tb, cb, _ = self.signup("b@example.com")
        self.assertEqual(self.c.put("/account/consents", json={"kind": "memory", "granted": True}, headers=self.H(ta, ca)).status_code, 200)
        rid = self.c.post("/recipients", json={"name": "Private", "memory_enabled": True}, headers=self.H(ta, ca)).json()["id"]
        mid = self.c.post(f"/recipients/{rid}/memories", json={"kind": "note", "text": "secret"}, headers=self.H(ta, ca)).json()["id"]
        B = lambda: self.H(tb, cb)  # noqa: E731
        probes = [("get", f"/recipients/{rid}", None), ("patch", f"/recipients/{rid}", {"name": "x"}), ("delete", f"/recipients/{rid}", None),
                  ("get", f"/recipients/{rid}/memories", None), ("post", f"/recipients/{rid}/memories", {"kind": "note", "text": "x"}),
                  ("patch", f"/recipients/{rid}/memories/{mid}", {"text": "x"}), ("delete", f"/recipients/{rid}/memories/{mid}", None),
                  ("delete", f"/recipients/{rid}/memories", None)]
        for method, path, body in probes:
            r = getattr(self.c, method)(path, headers=B(), **({"json": body} if body is not None else {}))
            self.assertEqual((r.status_code, r.json()["code"]), (404, "not_found"), (method, path))
        self.assertEqual(self.c.get("/recipients", headers=B()).json(), {"recipients": []})
        mine = self.c.get(f"/recipients/{rid}", headers=self.H(ta)).json()
        self.assertEqual((mine["name"], mine["memories"][0]["text"]), ("Private", "secret"))

    def test_admin_routes_reject_everyone_but_admins(self):
        tok, csrf, _ = self.signup()
        self.assertEqual(self.c.get("/admin/users", headers=self.H()).status_code, 401)
        r = self.c.get("/admin/users", headers=self.H(tok))
        self.assertEqual((r.status_code, r.json()["code"]), (403, "forbidden"))
        self.assertEqual(self.c.post("/admin/users/x/disable", headers=self.H(tok, csrf)).status_code, 403)
        self.acc.create_admin("root@example.com", PW)
        at = self.c.post("/auth/login", json={"email": "root@example.com", "password": PW}, headers=self.H()).json()
        r = self.c.get("/admin/users", headers=self.H(at["session_token"]))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["total"], 2)
        uid = [u for u in r.json()["users"] if u["email"] == "h@example.com"][0]["id"]
        self.assertEqual(self.c.post(f"/admin/users/{uid}/disable", headers=self.H(at["session_token"])).status_code, 403)  # admin POST needs CSRF too
        self.assertEqual(self.c.post(f"/admin/users/{uid}/disable", headers=self.H(at["session_token"], at["csrf_token"])).status_code, 204)
        self.assertEqual(self.c.get("/auth/me", headers=self.H(tok)).status_code, 401)

    def test_privilege_escalation_through_the_request_body_is_rejected(self):
        for extra in ({"role": "admin"}, {"is_admin": True}, {"id": "x"}):
            r = self.c.post("/auth/register", json={"email": "e@example.com", "password": PW, **extra}, headers=self.H())
            self.assertEqual(r.status_code, 422, extra)
        self.assertEqual(self.raw_count(), 0)

    def raw_count(self):
        return q(self.acc.cfg.db_path, "SELECT COUNT(*) FROM users")[0][0]

    def test_validation_errors_for_recipients_preferences_and_memories(self):
        tok, csrf, _ = self.signup()
        H = self.H(tok, csrf)
        for body in ({"name": ""}, {"name": "x", "birthday_month_day": "13-40"}, {"name": "x", "birthday_month_day": "02-30"},
                     {"name": "x", "age_band": "ancient"}, {"name": "x", "traits": {"luxury": 2}}, {"name": "x", "traits": {"bogus": 0.1}},
                     {"name": "x", "unknown_field": 1}, {"name": "x" * 81}):
            self.assertEqual(self.c.post("/recipients", json=body, headers=H).status_code, 422, body)
        self.assertEqual(self.c.post("/recipients", json={"name": "ok", "birthday_month_day": "02-29"}, headers=H).status_code, 201)
        self.assertEqual(self.c.put("/account/preferences", json={"default_budget_min": 500, "default_budget_max": 100}, headers=H).status_code, 422)
        self.assertEqual(self.c.put("/account/preferences", json={"default_budget_max": -1}, headers=H).status_code, 422)
        self.assertEqual(self.c.put("/account/preferences", json={"default_budget_max": 3000, "gift_style": ["minimal", "minimal"]}, headers=H).status_code, 200)
        self.assertEqual(self.c.get("/account/preferences", headers=self.H(tok)).json()["preferences"], {"default_budget_max": 3000, "gift_style": ["minimal"]})
        rid = self.c.post("/recipients", json={"name": "m"}, headers=H).json()["id"]
        r = self.c.post(f"/recipients/{rid}/memories", json={"kind": "note", "text": "hi"}, headers=H)
        self.assertEqual((r.status_code, r.json()["code"]), (409, "memory_disabled"))  # memory is off by default
        self.assertEqual(self.c.post(f"/recipients/{rid}/memories", json={"kind": "bogus", "text": "hi"}, headers=H).status_code, 422)

    def test_registration_ip_limit_over_http(self):
        accounts.configure({"GIFTBRO_ACCOUNTS_DB": str(self.acc.cfg.db_path), "GIFTBRO_REGISTER_PER_HOUR": "2"}, secret=SECRET)
        codes = [self.c.post("/auth/register", json={"email": f"r{i}@example.com", "password": PW}, headers=self.H()).status_code for i in range(4)]
        self.assertEqual(codes, [201, 201, 429, 429])

    def test_account_deletion_and_export_over_http(self):
        tok, csrf, user = self.signup()
        x = self.c.get("/account/export", headers=self.H(tok))
        self.assertEqual(x.status_code, 200)
        self.assertEqual(x.json()["user"]["email"], "h@example.com")
        bad = self.c.request("DELETE", "/account", json={"password": "Wrong-Password-1"}, headers=self.H(tok, csrf))
        self.assertEqual((bad.status_code, bad.json()["code"]), (403, "reauth_failed"))
        self.assertEqual(self.c.request("DELETE", "/account", json={"password": PW}, headers=self.H(tok, csrf)).status_code, 204)
        self.assertEqual(self.c.get("/auth/me", headers=self.H(tok)).status_code, 401)
        self.assertEqual(self.c.post("/auth/login", json={"email": "h@example.com", "password": PW}, headers=self.H()).status_code, 401)

    def test_dashboard_over_http(self):
        tok, csrf, _ = self.signup()
        self.c.post("/recipients", json={"name": "Kim", "relationship": "Friend"}, headers=self.H(tok, csrf))
        d = self.c.get("/dashboard", headers=self.H(tok)).json()
        self.assertEqual(d["counts"]["recipients"], 1)
        self.assertEqual(d["user"]["email"], "h@example.com")

    def test_anonymous_discovery_is_unaffected_and_needs_no_account(self):
        r = self.c.post("/discover/conversations", json={}, headers=self.H())
        self.assertEqual(r.status_code, 200)
        self.assertIn("conversation_id", r.json())
        # an account holder can use it too, without any change in behaviour
        tok, csrf, _ = self.signup()
        self.assertEqual(self.c.post("/discover/conversations", json={}, headers=self.H(tok)).status_code, 200)


if __name__ == "__main__":
    unittest.main()
