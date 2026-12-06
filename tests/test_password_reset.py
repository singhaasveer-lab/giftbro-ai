"""Password reset by e-mail: provider-neutral SMTP, single-use expiring tokens, enumeration safety, rate limits, log hygiene.

No real e-mail is ever sent: smtplib is replaced by a recording fake. Run: python -m unittest tests.test_password_reset -v
"""
import logging
import os
import re
import smtplib
import sqlite3
import ssl
import sys
import tempfile
import threading
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("GIFTBRO_API_KEYS", "test-key-0123456789abcdef")
os.environ.setdefault("GIFTBRO_SESSION_SECRET", "test-session-secret-0123456789abcdef-giftbro")

import database  # noqa: E402

_TMP = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
database.DB_FILE = Path(_TMP.name) / "reset_unused.db"
database.initialize_database()

import security  # noqa: E402
from argon2 import PasswordHasher  # noqa: E402

import accounts  # noqa: E402
import ratelimit  # noqa: E402
from accounts import AccountError, Accounts, AccountsConfig, AccountsConfigError  # noqa: E402
from accounts.db import iso, now_iso, utcnow  # noqa: E402
from accounts.mailer import Mailer  # noqa: E402

SECRET = "0123456789abcdef0123456789abcdef"
KEY = os.environ["GIFTBRO_API_KEYS"].split(",")[0]
PW, NEW = "Zebra-Quartz-Lemon-9", "Falcon-Maple-River-7"
SMTP_PASS = "smtp-password-should-never-appear-anywhere-1"
_REAL = security._hasher


def setUpModule():
    security._hasher = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)


def tearDownModule():
    security._hasher = _REAL


MAIL = {"GIFTBRO_SMTP_HOST": "smtp.example.test", "GIFTBRO_SMTP_USERNAME": "mailer-user", "GIFTBRO_SMTP_PASSWORD": SMTP_PASS,
        "GIFTBRO_SMTP_FROM": "GiftBro <no-reply@giftbro.example>", "GIFTBRO_PUBLIC_URL": "https://giftbro.example"}


class FakeSMTP:
    sent: list = []
    calls: list = []
    fail_with = None

    def __init__(self, host, port, timeout=None, context=None):
        self.host, self.port, self.context = host, port, context
        FakeSMTP.calls.append(("connect", host, port))

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def ehlo(self):
        FakeSMTP.calls.append(("ehlo",))

    def starttls(self, context=None):
        FakeSMTP.calls.append(("starttls", context))

    def login(self, user, password):
        FakeSMTP.calls.append(("login", user, password))

    def send_message(self, msg):
        if FakeSMTP.fail_with:
            raise FakeSMTP.fail_with
        FakeSMTP.sent.append(msg)
        return {}


def reset_fake():
    FakeSMTP.sent, FakeSMTP.calls, FakeSMTP.fail_with = [], [], None


def token_in(msg) -> str:
    return re.search(r"#token=([A-Za-z0-9_\-]+)", msg.get_content()).group(1)


def q(path, sql, *a):
    c = sqlite3.connect(str(path))
    try:
        cur = c.execute(sql, a)
        c.commit()
        return cur.fetchall()
    finally:
        c.close()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "r.db"
        reset_fake()
        p1 = mock.patch("accounts.mailer.smtplib.SMTP", FakeSMTP)
        p2 = mock.patch("accounts.mailer.smtplib.SMTP_SSL", FakeSMTP)
        p1.start(), p2.start()
        self.addCleanup(p1.stop), self.addCleanup(p2.stop)

    def make(self, mail=True, store=None, **env):
        e = {"GIFTBRO_ACCOUNTS_DB": str(self.db), "GIFTBRO_LEGACY_DB": str(Path(self.tmp.name) / "none.db")}
        if mail:
            e.update(MAIL)
        e.update({k: str(v) for k, v in env.items()})
        return Accounts(AccountsConfig.from_env(e), SECRET, store=store)

    def err(self, fn, *a, **kw) -> AccountError:
        with self.assertRaises(AccountError) as cm:
            fn(*a, **kw)
        return cm.exception


class ConfigAndMailerTests(Base):
    def test_not_configured_by_default_and_nothing_is_ever_sent(self):
        acc = self.make(mail=False)
        self.assertFalse(acc.cfg.email_configured)
        self.assertFalse(acc.reset_available())
        self.assertFalse(acc.mailer.send("a@example.com", "s", "b"))
        self.assertEqual(FakeSMTP.calls, [])  # no connection was even attempted

    def test_unsafe_or_incomplete_settings_are_refused_at_start_up(self):
        base = {"GIFTBRO_ACCOUNTS_DB": str(self.db)}
        for bad in ({"GIFTBRO_SMTP_SECURITY": "plain"}, {"GIFTBRO_SMTP_HOST": "smtp.example.test", "GIFTBRO_SMTP_SECURITY": "none"},
                    {"GIFTBRO_SMTP_USERNAME": "u"}, {"GIFTBRO_SMTP_PASSWORD": "p"}, {"GIFTBRO_PUBLIC_URL": "http://giftbro.example"},
                    {"GIFTBRO_PUBLIC_URL": "https://u:p@giftbro.example"}, {"GIFTBRO_PUBLIC_URL": "https://giftbro.example/path"},
                    {"GIFTBRO_PUBLIC_URL": "https://giftbro.example/?x=1"}, {"GIFTBRO_PUBLIC_URL": "ftp://giftbro.example"}):
            with self.assertRaises(AccountsConfigError, msg=str(bad)):
                AccountsConfig.from_env({**base, **bad})

    def test_configured_means_credentials_and_a_public_address_are_all_present(self):
        self.assertTrue(self.make().cfg.email_configured)
        for drop in ("GIFTBRO_SMTP_HOST", "GIFTBRO_SMTP_FROM", "GIFTBRO_PUBLIC_URL"):
            e = {k: v for k, v in MAIL.items() if k != drop}
            self.assertFalse(AccountsConfig.from_env({"GIFTBRO_ACCOUNTS_DB": str(self.db), **e}).email_configured, drop)
        no_creds = {k: v for k, v in MAIL.items() if k not in ("GIFTBRO_SMTP_USERNAME", "GIFTBRO_SMTP_PASSWORD")}
        self.assertFalse(AccountsConfig.from_env({"GIFTBRO_ACCOUNTS_DB": str(self.db), **no_creds}).email_configured)  # never without credentials
        local = AccountsConfig.from_env({"GIFTBRO_ACCOUNTS_DB": str(self.db), "GIFTBRO_SMTP_HOST": "127.0.0.1", "GIFTBRO_SMTP_SECURITY": "none",
                                         "GIFTBRO_SMTP_FROM": "a@giftbro.test", "GIFTBRO_PUBLIC_URL": "http://localhost:3000"})
        self.assertTrue(local.email_configured)  # an unauthenticated relay is accepted for loopback only

    def test_starttls_with_certificate_verification_login_and_a_correct_message(self):
        acc = self.make()
        self.assertTrue(acc.mailer.send_password_reset("user@example.com", "TOKEN-VALUE-0123456789"))
        names = [c[0] for c in FakeSMTP.calls]
        self.assertEqual(names, ["connect", "ehlo", "starttls", "ehlo", "login"])
        ctx = [c for c in FakeSMTP.calls if c[0] == "starttls"][0][1]
        self.assertEqual((ctx.verify_mode, ctx.check_hostname), (ssl.CERT_REQUIRED, True))  # the server certificate is verified
        self.assertEqual(FakeSMTP.calls[-1][1:], ("mailer-user", SMTP_PASS))
        msg = FakeSMTP.sent[0]
        self.assertEqual((msg["To"], msg["Subject"]), ("user@example.com", "Reset your GiftBro password"))
        self.assertIn("no-reply@giftbro.example", msg["From"])
        body = msg.get_content()
        self.assertIn("https://giftbro.example/reset-password#token=TOKEN-VALUE-0123456789", body)  # a fragment: never sent to a server
        self.assertNotIn("?token", body)
        self.assertIn("30 minutes", body)
        self.assertEqual(msg["Auto-Submitted"], "auto-generated")

    def test_ssl_mode_connects_with_implicit_tls_and_never_downgrades(self):
        acc = self.make(GIFTBRO_SMTP_SECURITY="ssl", GIFTBRO_SMTP_PORT=465)
        self.assertTrue(acc.mailer.send("a@example.com", "s", "b"))
        self.assertNotIn("starttls", [c[0] for c in FakeSMTP.calls])
        self.assertEqual(FakeSMTP.calls[0], ("connect", "smtp.example.test", 465))

    def test_delivery_failures_return_false_and_log_only_the_exception_class(self):
        acc = self.make()
        FakeSMTP.fail_with = smtplib.SMTPAuthenticationError(535, b"bad credentials for mailer-user")
        with self.assertLogs("giftbro.mail", level="ERROR") as cm:
            self.assertFalse(acc.mailer.send_password_reset("victim@example.com", "SECRET-TOKEN-0123456789"))
        text = " ".join(cm.output)
        self.assertIn("SMTPAuthenticationError", text)
        for forbidden in ("victim@example.com", "SECRET-TOKEN", SMTP_PASS, "mailer-user", "bad credentials"):
            self.assertNotIn(forbidden, text)


class TokenLifecycleTests(Base):
    def setUp(self):
        super().setUp()
        self.acc = self.make()
        self.acc.register("ann@example.com", PW, None, "9.9.9.9", "t")

    def request(self, email="ann@example.com"):
        return self.acc.request_password_reset(email, "9.9.9.9")

    def test_request_without_e_mail_configured_creates_nothing(self):
        off = self.make(mail=False)
        e = self.err(off.request_password_reset, "ann@example.com", "9.9.9.9")
        self.assertEqual((e.status, e.code), (503, "email_not_configured"))
        self.assertEqual(q(self.db, "SELECT COUNT(*) FROM password_resets")[0][0], 0)

    def test_the_token_is_random_long_stored_only_as_a_hash_and_expires(self):
        email, token = self.request()
        self.assertEqual(email, "ann@example.com")
        self.assertGreaterEqual(len(token), 43)  # 256 bits, url-safe base64
        self.assertNotEqual(token, self.request()[1])  # a fresh random value each time
        rows = q(self.db, "SELECT token_hash, created_at, expires_at FROM password_resets ORDER BY created_at")
        from accounts import service
        stored = [r[0] for r in rows]
        self.assertIn(service._sha256(token), stored)  # the database holds the token's lookup digest (the production helper's output) ...
        self.assertTrue(all(re.fullmatch(r"[0-9a-f]{64}", h) for h in stored))  # ... as 64 hex characters ...
        self.assertNotIn(token, stored)  # ... and never the token itself
        self.assertNotIn(token.encode(), self.db.read_bytes())  # the raw token is not in the database file at all
        created, expires = (utcnow().strptime(rows[0][1], "%Y-%m-%dT%H:%M:%SZ"), utcnow().strptime(rows[0][2], "%Y-%m-%dT%H:%M:%SZ"))
        self.assertEqual(expires - created, timedelta(minutes=30))

    def test_sha256_only_ever_sees_random_tokens_and_passwords_are_argon2id(self):
        """CodeQL flags accounts.service._sha256 as 'weak hashing of sensitive data'. It is only ever applied to 256-bit random session and
        reset tokens (which have no dictionary to attack); every password goes through security.hash_password (Argon2id, salted)."""
        from accounts import service
        seen: list[str] = []
        real = service._sha256
        passwords = (PW, NEW, "Another-Pass-Word-5")
        with mock.patch.object(service, "_sha256", side_effect=lambda v: seen.append(v) or real(v)):
            self.acc.register("bob@example.com", passwords[0], None, "9.9.9.9", "t")
            self.acc.login("bob@example.com", passwords[0], "9.9.9.9", "t")
            _, token = self.acc.request_password_reset("bob@example.com", "9.9.9.9")
            self.acc.confirm_password_reset(token, passwords[1], "9.9.9.9")
            session = self.acc.login("bob@example.com", passwords[1], "9.9.9.9", "t")
            self.acc.logout(session["session_token"])
        self.assertTrue(seen)
        for value in seen:
            self.assertGreaterEqual(len(value), 43)  # every input is a 256-bit url-safe token
            self.assertRegex(value, r"^[A-Za-z0-9_-]{43,}$")
            for p in passwords:
                self.assertNotIn(p, value)
        rows = q(self.db, "SELECT email, password_hash FROM users")
        for _, stored in rows:
            self.assertTrue(stored.startswith("$argon2id$"))  # the production password format, salted and memory-hard
        bob = next(h for e, h in rows if e == "bob@example.com")
        self.assertTrue(security.verify_password(bob, passwords[1]))  # the new password verifies against the stored Argon2id hash
        self.assertFalse(security.verify_password(bob, passwords[0]))  # the old one no longer does
        raw = self.db.read_bytes()
        for p in passwords:
            self.assertNotIn(p.encode(), raw)  # no plaintext password anywhere in the database file
        self.assertTrue(self.acc.login("bob@example.com", passwords[1], "9.9.9.9", "t"))

    def test_the_whole_flow_changes_the_password_and_ends_every_session(self):
        s1 = self.acc.login("ann@example.com", PW, "9.9.9.9", "t")
        s2 = self.acc.login("ann@example.com", PW, "9.9.9.9", "t")
        _, token = self.request()
        self.acc.confirm_password_reset(token, NEW, "9.9.9.9")
        self.assertEqual(self.err(self.acc.login, "ann@example.com", PW, "9.9.9.9", "t").code, "invalid_credentials")
        self.assertTrue(self.acc.login("ann@example.com", NEW, "9.9.9.9", "t")["session_token"])
        self.assertIsNone(self.acc.authenticate(s1["session_token"]))  # an intruder who was signed in is signed out everywhere
        self.assertIsNone(self.acc.authenticate(s2["session_token"]))
        self.assertTrue(q(self.db, "SELECT COUNT(*) FROM audit_log WHERE action = 'password_reset_completed'")[0][0] == 1)

    def test_a_token_works_exactly_once(self):
        _, token = self.request()
        self.acc.confirm_password_reset(token, NEW, "9.9.9.9")
        e = self.err(self.acc.confirm_password_reset, token, "Another-Pass-Word-5", "9.9.9.9")
        self.assertEqual((e.status, e.code), (400, "invalid_reset_token"))
        self.assertTrue(self.acc.login("ann@example.com", NEW, "9.9.9.9", "t"))  # the replay changed nothing

    def test_concurrent_use_of_one_token_succeeds_for_exactly_one_caller(self):
        _, token = self.request()
        results = []

        def attempt(i):
            try:
                self.acc.confirm_password_reset(token, f"Concurrent-Pass-{i}x", "9.9.9.9")
                results.append("ok")
            except AccountError as e:
                results.append(e.code)

        threads = [threading.Thread(target=attempt, args=(i,)) for i in range(12)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(results.count("ok"), 1, results)
        self.assertEqual(results.count("invalid_reset_token"), 11)

    def test_expired_unknown_tampered_and_oversized_tokens_all_look_identical(self):
        _, token = self.request()
        q(self.db, "UPDATE password_resets SET expires_at = '2020-01-01T00:00:00Z'")
        seen = set()
        for bad in (token, "x" * 43, token + "x", token[:-1], "", "A" * 500, "' OR 1=1 --"):
            e = self.err(self.acc.confirm_password_reset, bad, NEW, "9.9.9.9")
            seen.add((e.status, e.code, e.detail))
        self.assertEqual(len(seen), 1, seen)  # no oracle: expired, unknown and malformed are indistinguishable
        self.assertEqual(self.err(self.acc.login, "ann@example.com", NEW, "9.9.9.9", "t").code, "invalid_credentials")

    def test_a_weak_new_password_is_refused_without_burning_the_link(self):
        _, token = self.request()
        self.assertEqual(self.err(self.acc.confirm_password_reset, token, "short", "9.9.9.9").code, "weak_password")
        self.acc.confirm_password_reset(token, NEW, "9.9.9.9")  # the same link still works after the typo

    def test_a_new_request_cancels_the_previous_link(self):
        _, old = self.request()
        _, new = self.request()
        self.assertEqual(self.err(self.acc.confirm_password_reset, old, NEW, "9.9.9.9").code, "invalid_reset_token")
        self.acc.confirm_password_reset(new, NEW, "9.9.9.9")

    def test_completing_a_reset_cancels_other_links_and_lifts_the_lockout(self):
        for _ in range(5):
            self.err(self.acc.login, "ann@example.com", "Wrong-Password-1", "7.7.7.7", "t")
        self.assertEqual(self.err(self.acc.login, "ann@example.com", PW, "7.7.7.7", "t").code, "login_locked")
        _, token = self.request()
        self.acc.confirm_password_reset(token, NEW, "9.9.9.9")
        self.assertTrue(self.acc.login("ann@example.com", NEW, "7.7.7.7", "t"))  # the owner proved control: the lock is gone
        self.assertEqual(q(self.db, "SELECT COUNT(*) FROM password_resets WHERE used_at IS NULL")[0][0], 0)

    def test_changing_the_password_normally_cancels_pending_links(self):
        _, token = self.request()
        ctx = self.acc.authenticate(self.acc.login("ann@example.com", PW, "9.9.9.9", "t")["session_token"])
        self.acc.change_password(ctx["user_id"], PW, NEW, "9.9.9.9", ctx["session_id"])
        self.assertEqual(self.err(self.acc.confirm_password_reset, token, "Third-Password-3x", "9.9.9.9").code, "invalid_reset_token")

    def test_unknown_invalid_and_disabled_accounts_get_no_token_and_a_disabled_account_cannot_complete(self):
        for e in ("nobody@example.com", "not-an-email", "", "a" * 300 + "@example.com"):
            self.assertIsNone(self.acc.request_password_reset(e, "9.9.9.9"), e)
        self.assertEqual(q(self.db, "SELECT COUNT(*) FROM password_resets")[0][0], 0)
        _, token = self.request()
        q(self.db, "UPDATE users SET disabled_at = '2026-01-01T00:00:00Z'")
        self.assertEqual(self.err(self.acc.confirm_password_reset, token, NEW, "9.9.9.9").code, "invalid_reset_token")
        self.assertIsNone(self.request())  # and no new link is issued for it

    def test_requests_for_one_account_are_limited_silently(self):
        results = [self.request() for _ in range(5)]
        self.assertEqual([r is not None for r in results], [True, True, True, False, False])  # 3 per hour, and no error that would reveal the account

    def test_per_address_limit_applies_to_a_real_client_address_only(self):
        store = ratelimit.MemoryStore()
        acc = self.make(store=store, GIFTBRO_RESET_PER_HOUR_PER_IP=2)
        acc.register("bob@example.com", PW, None, "9.9.9.9", "t")
        for i in range(2):
            acc.request_password_reset(f"x{i}@example.com", "203.0.113.5")
        e = self.err(acc.request_password_reset, "bob@example.com", "203.0.113.5")
        self.assertEqual((e.status, e.code), (429, "rate_limited"))
        self.assertIsNotNone(acc.request_password_reset("bob@example.com", "203.0.113.5", ip_known=False))  # a shared address is not limited per address

    def test_deleting_the_account_removes_its_reset_tokens(self):
        self.request()
        uid = q(self.db, "SELECT id FROM users")[0][0]
        self.acc.delete_account(uid, PW, "9.9.9.9")
        self.assertEqual(q(self.db, "SELECT COUNT(*) FROM password_resets")[0][0], 0)

    def test_expired_and_spent_tokens_are_purged(self):
        _, token = self.request()
        q(self.db, "UPDATE password_resets SET expires_at = '2020-01-01T00:00:00Z'")
        self.acc.purge_expired()
        self.assertEqual(q(self.db, "SELECT COUNT(*) FROM password_resets")[0][0], 0)


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import api
        from fastapi.testclient import TestClient
        cls.api, cls.TC = api, TestClient

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        reset_fake()
        for t in ("SMTP", "SMTP_SSL"):
            m = mock.patch(f"accounts.mailer.smtplib.{t}", FakeSMTP)
            m.start()
            self.addCleanup(m.stop)
        ratelimit.configure({"GIFTBRO_ENV": "development", "GIFTBRO_SESSION_SECRET": SECRET, "GIFTBRO_LIMIT_IP_PER_MIN": "100000",
                             "GIFTBRO_LIMIT_SESSION_PER_MIN": "100000", "GIFTBRO_LIMIT_NEW_SESSIONS_PER_MIN": "100000", "GIFTBRO_LIMIT_SESSION_NEW_CONVERSATIONS": "100000"})
        self.addCleanup(lambda: ratelimit.configure())
        self.api.limiter.reset()

    def client(self, mail=True, peer="203.0.113.9", **env):
        e = {"GIFTBRO_ACCOUNTS_DB": str(Path(self.tmp.name) / "h.db"), "GIFTBRO_LEGACY_DB": str(Path(self.tmp.name) / "none.db")}
        if mail:
            e.update(MAIL)
        e.update({k: str(v) for k, v in env.items()})
        self.acc = accounts.configure(e, secret=SECRET)
        return self.TC(self.api.app, client=(peer, 50000), raise_server_exceptions=False)

    def post(self, c, path, **body):
        return c.post(path, json=body, headers={"X-API-Key": KEY})

    def test_status_reports_availability_and_an_unconfigured_server_says_so_without_sending(self):
        on, off = self.client(), None
        self.assertEqual(on.get("/auth/password-reset/status", headers={"X-API-Key": KEY}).json(), {"available": True})
        off = self.client(mail=False)
        self.assertEqual(off.get("/auth/password-reset/status", headers={"X-API-Key": KEY}).json(), {"available": False})
        r = self.post(off, "/auth/password-reset/request", email="ann@example.com")
        self.assertEqual((r.status_code, r.json()["code"]), (503, "email_not_configured"))
        self.assertEqual(FakeSMTP.calls, [])

    def test_request_answers_every_address_the_same_and_only_a_real_account_gets_an_e_mail(self):
        c = self.client()
        self.acc.register("ann@example.com", PW, None, "9.9.9.9", "t")
        known = self.post(c, "/auth/password-reset/request", email="ann@example.com")
        unknown = self.post(c, "/auth/password-reset/request", email="ghost@example.com")
        invalid = self.post(c, "/auth/password-reset/request", email="not-an-email")
        self.assertEqual([r.status_code for r in (known, unknown, invalid)], [202, 202, 202])
        self.assertEqual(known.json(), unknown.json())
        self.assertEqual(known.json(), invalid.json())
        self.assertEqual(len(FakeSMTP.sent), 1)  # only the real account was e-mailed
        self.assertEqual(FakeSMTP.sent[0]["To"], "ann@example.com")
        self.assertNotRegex(known.text, r"[A-Za-z0-9_\-]{40,}")  # the response never contains a token

    def test_end_to_end_over_http_and_the_old_session_dies(self):
        c = self.client()
        self.acc.register("ann@example.com", PW, None, "9.9.9.9", "t")
        old = self.acc.login("ann@example.com", PW, "9.9.9.9", "t")
        self.post(c, "/auth/password-reset/request", email="ann@example.com")
        token = token_in(FakeSMTP.sent[0])
        r = self.post(c, "/auth/password-reset/confirm", token=token, new_password=NEW)
        self.assertEqual(r.status_code, 204)
        self.assertEqual(c.get("/auth/me", headers={"X-API-Key": KEY, "X-GiftBro-Auth": old["session_token"]}).status_code, 401)
        self.assertEqual(self.post(c, "/auth/login", email="ann@example.com", password=NEW).status_code, 200)
        self.assertEqual(self.post(c, "/auth/login", email="ann@example.com", password=PW).status_code, 401)
        again = self.post(c, "/auth/password-reset/confirm", token=token, new_password="Another-Pass-Word-5")
        self.assertEqual((again.status_code, again.json()["code"]), (400, "invalid_reset_token"))

    def test_input_validation_and_the_api_key_are_enforced(self):
        c = self.client()
        for body in ({"token": "short", "new_password": NEW}, {"token": "x" * 300, "new_password": NEW}, {"token": "x" * 40, "new_password": "p" * 200},
                     {"token": "x" * 40, "new_password": NEW, "extra": 1}, {}):
            self.assertEqual(self.post(c, "/auth/password-reset/confirm", **body).status_code, 422, body)
        self.assertEqual(self.post(c, "/auth/password-reset/request", email="a@b.co", role="admin").status_code, 422)
        for path, m in (("/auth/password-reset/request", "post"), ("/auth/password-reset/confirm", "post"), ("/auth/password-reset/status", "get")):
            self.api.limiter.reset()
            self.assertEqual(c.request(m.upper(), path, **({"json": {}} if m == "post" else {})).status_code, 401, path)

    def test_per_address_limit_over_http_for_a_real_address_but_not_for_loopback(self):
        c = self.client(GIFTBRO_RESET_PER_HOUR_PER_IP=2)
        codes = [self.post(c, "/auth/password-reset/request", email=f"u{i}@example.com").status_code for i in range(4)]
        self.assertEqual(codes, [202, 202, 429, 429])
        c2 = self.client(peer="127.0.0.1", GIFTBRO_RESET_PER_HOUR_PER_IP=2)
        codes = [self.post(c2, "/auth/password-reset/request", email=f"u{i}@example.com").status_code for i in range(5)]
        self.assertEqual(set(codes), {202})

    def test_no_token_password_address_or_smtp_secret_reaches_any_log(self):
        c = self.client()
        self.acc.register("ann@example.com", PW, None, "9.9.9.9", "t")
        records = []

        class Grab(logging.Handler):
            def emit(self, record):
                records.append(record.getMessage())

        h = Grab()
        logging.getLogger().addHandler(h)
        self.addCleanup(lambda: logging.getLogger().removeHandler(h))
        old_level = logging.getLogger().level
        logging.getLogger().setLevel(logging.DEBUG)
        self.addCleanup(lambda: logging.getLogger().setLevel(old_level))
        self.post(c, "/auth/password-reset/request", email="ann@example.com")
        token = token_in(FakeSMTP.sent[0])
        self.post(c, "/auth/password-reset/confirm", token=token, new_password=NEW)
        self.post(c, "/auth/password-reset/confirm", token=token, new_password=NEW)  # a failing attempt too
        FakeSMTP.fail_with = smtplib.SMTPException("boom for ann@example.com " + token)
        self.post(c, "/auth/password-reset/request", email="ann@example.com")  # and a delivery failure
        blob = "\n".join(records)
        for secret in (token, "ann@example.com", NEW, PW, SMTP_PASS, "mailer-user"):
            self.assertNotIn(secret, blob, f"log leaked a sensitive value ({secret[:6]}...)")


if __name__ == "__main__":
    unittest.main()
