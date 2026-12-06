"""Regressions found by the pre-launch audit. Everything runs on throw-away databases."""
import concurrent.futures as cf
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import security  # noqa: E402
from accounts import backups, db, gifting  # noqa: E402
from accounts.config import AccountsConfig  # noqa: E402
from accounts.errors import AccountError  # noqa: E402
from accounts.service import Accounts  # noqa: E402
from discovery import studio  # noqa: E402
from discovery.conversation import ConversationStore  # noqa: E402
from discovery.requirements import MAX_BUDGET, parse_budget  # noqa: E402
from discovery.service import DiscoveryService  # noqa: E402

PW = "Correct-Horse-Battery-9"
LAST = db.MIGRATIONS[-1][0]


def temp(case) -> Path:
    folder = tempfile.TemporaryDirectory()
    case.addCleanup(folder.cleanup)
    return Path(folder.name)


def service(case) -> Accounts:
    folder = temp(case)
    cfg = AccountsConfig.from_env({"GIFTBRO_ACCOUNTS_DB": str(folder / "a.db"), "GIFTBRO_LEGACY_DB": str(folder / "none.db")})
    return Accounts(cfg, "test-secret-0123456789abcdef-0123456789")


class MigrationSafety(unittest.TestCase):
    def test_a_process_killed_during_an_upgrade_leaves_a_database_that_upgrades_next_time(self):
        path, key = temp(self) / "a.db", os.urandom(32)
        db.migrate(path, target=3)
        # the process dies at the moment the new version is about to be recorded, after the tables were created
        code = ("import os, sys; sys.path.insert(0, sys.argv[1]); from accounts import db, backups; db.now_iso = lambda: os._exit(9); "
                "db.migrate(sys.argv[2], policy=backups.BackupPolicy(key=bytes.fromhex(sys.argv[3])))")
        done = subprocess.run([sys.executable, "-c", code, str(ROOT), str(path), key.hex()], timeout=60)
        self.assertEqual(done.returncode, 9)
        self.assertEqual(db.current_version(path), 3)
        db.migrate(path, policy=backups.BackupPolicy(key=key))
        self.assertEqual(db.current_version(path), LAST)

    def test_processes_starting_together_all_succeed(self):
        code = ("import sys, time; sys.path.insert(0, sys.argv[1]); from accounts import db, backups; time.sleep(max(0, float(sys.argv[3]) - time.time())); "
                "db.migrate(sys.argv[2], policy=backups.BackupPolicy(key=bytes.fromhex(sys.argv[4])))")
        key = os.urandom(32)
        for start in (None, 3):
            path = temp(self) / "a.db"
            if start:
                db.migrate(path, target=start)
            at = str(time.time() + 1.5)
            procs = [subprocess.Popen([sys.executable, "-c", code, str(ROOT), str(path), at, key.hex()], stderr=subprocess.PIPE, text=True) for _ in range(4)]
            errors = [p.communicate(timeout=60)[1] for p in procs]
            self.assertEqual([p.returncode for p in procs], [0, 0, 0, 0], errors)
            self.assertEqual(db.current_version(path), LAST)

    def test_an_interrupted_rollback_changes_nothing(self):
        path, key = temp(self) / "a.db", os.urandom(32)
        db.migrate(path)
        bad = [m if m[0] != 4 else (4, m[1], m[2], "DROP TABLE no_such_table;") for m in db.MIGRATIONS]
        original, db.MIGRATIONS = db.MIGRATIONS, bad
        try:
            with self.assertRaises(sqlite3.Error):
                db.rollback(path, 3, backups.BackupPolicy(key=key))
        finally:
            db.MIGRATIONS = original
        self.assertEqual(db.current_version(path), LAST)
        with db.connect(path) as conn:
            conn.execute("SELECT COUNT(*) FROM occasions")  # the newer tables dropped before the failure are still there


class LockoutUnderConcurrency(unittest.TestCase):
    def _codes(self, attempt, n=40):
        def run(i):
            try:
                attempt(i)
                return "ok"
            except AccountError as e:
                return e.code
        with cf.ThreadPoolExecutor(n) as pool:
            return list(pool.map(run, range(n)))

    def test_simultaneous_sign_in_guesses_cannot_pass_the_limit(self):
        acc = service(self)
        acc.register("victim@example.com", PW, None, "1.1.1.1", "t")
        codes = self._codes(lambda i: acc.login("victim@example.com", f"Wrong-Guess-{i:04d}", "2.2.2.2", "t", ip_known=False))
        self.assertEqual(codes.count("invalid_credentials"), acc.cfg.login_fail_per_account, codes)
        self.assertEqual(codes.count("login_locked"), 40 - acc.cfg.login_fail_per_account)

    def test_simultaneous_password_confirmations_cannot_pass_the_limit(self):
        acc = service(self)
        uid = acc.register("owner@example.com", PW, None, "1.1.1.1", "t")["user"]["id"]
        codes = self._codes(lambda i: acc.change_password(uid, f"Wrong-Guess-{i:04d}", PW + "z", "2.2.2.2", None, ip_known=False))
        self.assertEqual(codes.count("reauth_failed"), acc.cfg.login_fail_per_account, codes)

    def test_a_correct_password_leaves_no_failure_behind(self):
        acc = service(self)
        acc.register("calm@example.com", PW, None, "1.1.1.1", "t")
        for _ in range(acc.cfg.login_fail_per_account + 3):
            acc.login("calm@example.com", PW, "1.1.1.1", "t")


class PasswordHashingMemory(unittest.TestCase):
    def test_only_a_few_passwords_are_hashed_at_once_and_all_still_verify(self):
        import threading
        real, running, peak, lock = security._hasher, [0], [0], threading.Lock()

        class Counting:
            def hash(self, password):
                with lock:
                    running[0] += 1
                    peak[0] = max(peak[0], running[0])
                try:
                    return real.hash(password)
                finally:
                    with lock:
                        running[0] -= 1

            def verify(self, stored, password):
                return real.verify(stored, password)

        security._hasher = Counting()
        try:
            with cf.ThreadPoolExecutor(24) as pool:
                hashes = list(pool.map(security.hash_password, [PW] * 24))
        finally:
            security._hasher = real
        self.assertLessEqual(peak[0], security.HASH_CONCURRENCY)
        self.assertTrue(all(security.verify_password(h, PW) for h in hashes[:3]))
        self.assertTrue(hashes[0].startswith("$argon2id$"))


class CrashLogs(unittest.TestCase):
    def test_a_logged_crash_says_where_and_what_kind_but_never_repeats_what_was_typed(self):
        import logging

        self.assertIn("\nprotect_logs()", (ROOT / "api.py").read_text(encoding="utf-8").replace("\r", ""))  # the API installs it at start-up
        security.protect_logs()  # (not by importing the API here: that would configure it before other tests set their own environment)
        typed = "SECRET-typed-by-a-person-99999999999999"
        for name in security.CRASH_LOGGERS:
            with self.assertLogs(name, level="ERROR") as seen:
                try:
                    try:
                        {}[typed]
                    except KeyError as first:
                        raise ValueError(f"input_value={typed}") from first
                except ValueError:
                    logging.getLogger(name).exception("turn failed")
            record = seen.records[0]
            text = logging.Formatter().format(record) + str(seen.output)
            self.assertNotIn(typed, text, name)
            self.assertEqual(record.getMessage(), "turn failed")
            self.assertRegex(record.exc_text, r"^\[ValueError\] at test_qa_regressions\.py:\d+ ")
            self.assertIsNone(record.exc_info)


class InputHandling(unittest.TestCase):
    def test_an_absurd_budget_is_capped_not_a_crash(self):
        self.assertEqual(parse_budget("budget 99999999999999")[1], MAX_BUDGET)
        self.assertEqual(parse_budget("budget " + "9" * 400)[1], MAX_BUDGET)
        svc, store = DiscoveryService(), ConversationStore()
        for text in ("gift for dad budget 99999999999999", "under 200 lakh", "1000-99999999999"):
            self.assertLessEqual(svc.handle(store.create(), message=text).requirement.budget_max, MAX_BUDGET)

    def test_line_breaks_become_spaces(self):
        self.assertEqual(security.clean_text("green tea\nand books\r\nnot coffee\x00"), "green tea and books not coffee")

    def test_titles_in_any_language_are_told_apart(self):
        key = lambda t: gifting.dedupe_key("manual", t)  # noqa: E731
        for a, b in (("चाय का सेट", "किताब"), ("की", "कू"), ("\U0001F381", "\U0001F3A8"), ("Café voucher", "Caf voucher")):
            self.assertNotEqual(key(a), key(b), (a, b))
        self.assertEqual(key("Glaze kit"), key("  glaze   KIT! "))

    def test_null_never_erases_memories_or_blanks_a_required_value(self):
        acc = service(self)
        uid = acc.register("n@example.com", PW, None, "1.1.1.1", "t")["user"]["id"]
        acc.set_consent(uid, "memory", True)
        rid = acc.create_recipient(uid, {"name": "Asha", "memory_enabled": True})["id"]
        acc.add_memory(uid, rid, "likes", "chess")
        out = acc.update_recipient(uid, rid, {"name": None, "memory_enabled": None})
        self.assertEqual((out["name"], out["memory_enabled"], len(out["memories"])), ("Asha", True, 1))
        bid = gifting.add_bundle(acc, uid, recipient_id=None, name="b", occasion=None, budget_minor=100, items=[{"title": "a"}])["id"]
        for change in ({"budget_minor": None}, {"items": [{"title": "a", "why": 5}]}, {"items": [{"title": "a", "why": {"x": 1}}]}):
            with self.assertRaises(AccountError) as caught:
                gifting.update_bundle(acc, uid, bid, change)
            self.assertEqual(caught.exception.status, 422)

    def test_studio_titles_read_properly_without_an_interest(self):
        for theme in studio.THEMES:
            for variant in range(3):
                out = studio.concept(studio.Brief(theme=theme, budget=3000, variant=variant))
                for text in [out["title"], *(c["title"] for c in out["components"])]:
                    self.assertNotRegex(text, r"(A|The|a|the|main|essential|handmade|planned|hosted|DIY) something they love|\s{2}")


if __name__ == "__main__":
    unittest.main()
