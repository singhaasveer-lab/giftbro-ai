"""Privacy and data governance: memory withdrawal across all six pillars, complete recipient deletion, and encrypted, expiring backups.

Every database and backup is in a temporary folder; every key is generated for the test; nothing calls a model or the network.
Run: python -m unittest tests.test_privacy -v
"""
import json
import logging
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_recipient_intelligence import A_SID, NO_LLM, HttpBase, NotConnected, setUpModule, tearDownModule  # noqa: E402,F401

from accounts import AccountError, backups, db as adb, gifting, occasions, scrub  # noqa: E402
from accounts.config import AccountsConfig, AccountsConfigError  # noqa: E402
from discovery.service import DiscoveryService  # noqa: E402

# Remembered values that appear nowhere except through memory, so any later trace of them is a copy.
LIKE, OWNS = "quokkawatching", "zyzzyva figurine"


class Base(HttpBase):
    def setUp(self):
        super().setUp()
        self.routes.service = DiscoveryService(providers=[NotConnected()], **NO_LLM)
        self.u = self.user()
        self.mum = self.recipient(self.u["id"], memories=[("likes", LIKE), ("owns", OWNS), ("likes", "gardening")])
        self.dad = self.recipient(self.u["id"], name="Dad", relationship="Father", memories=[("likes", "reading")])
        self.uid, self.rid = self.u["id"], self.mum["id"]

    def post(self, path, body, **kw):
        r = self.c.post(path, json=body, headers=self.H(user=self.u), **kw)
        self.assertLess(r.status_code, 300, f"{path}: {r.text}")
        return r.json()

    def get(self, path):
        return self.c.get(path, headers=self.H(user=self.u)).json()

    def everything(self):
        """All the places a person (or another feature) could read: the export plus the raw database file."""
        return json.dumps(self.get("/account/export")).lower() + "\n" + self.dbpath.read_bytes().decode("latin-1").lower()

    def build_all_pillars(self):
        """Use Mum's memory in Discover, save an idea (Organise), make a Studio concept (Create), save a bundle (Plan), record a gift."""
        cid = self.start(message="a birthday gift", user=self.u)["conversation_id"]
        self.assertEqual(self.use(cid, self.rid, user=self.u).status_code, 200)
        turn = self.post(f"/discover/conversations/{cid}/actions", {"action": "search"})
        idea = next(i for i in turn["ideas"] if any("gardening" in r for r in i["reasons"]))
        wish = self.post(f"/discover/conversations/{cid}/wishlist", {"idea_id": idea["id"], "note": "my own note about gardening"})
        concept = self.post("/discover/studio/concept", {"budget": 1500, "theme": "gift_box", "recipient_id": self.rid})
        self.assertIn(LIKE, json.dumps(concept).lower())
        saved = self.post("/wishlist", {"item_type": "concept", "title": concept["title"], "description": concept["description"], "recipient_id": self.rid,
                                        "payload": {**{k: concept[k] for k in ("description", "why", "materials", "steps", "presentation", "personalisation", "components")},
                                                    "generated": {"title": concept["title"], "components": [c["title"] for c in concept["components"]]}}})
        bundle = self.post("/discover/bundler/build", {"budget": 3000, "size": 4, "recipient_id": self.rid})
        keep = ("kind", "title", "category", "why", "allocation_minor", "own_price_minor", "confirmed_minor", "wishlist_item_id")
        items = [{k: i[k] for k in keep} for i in bundle["items"]]
        items.append({"kind": "studio", "title": concept["components"][0]["title"], "generated_title": concept["components"][0]["title"],
                      "category": "Curated gift box", "why": [f"Part of the concept “{concept['title']}”"], "allocation_minor": 100})
        items.append({"kind": "custom", "title": "My own hamper", "why": [], "allocation_minor": 100})
        items.append({"kind": "wishlist", "title": concept["title"], "category": "Your wishlist", "why": ["It is already on your wishlist"], "wishlist_item_id": saved["id"], "allocation_minor": 100})
        self.post("/wishlist", {"item_type": "bundle", "title": "Bundle idea", "recipient_id": self.rid, "payload": {"items": [{"title": concept["title"], "category": None, "allocation_minor": 100}]}})
        b = self.post("/bundles", {"name": concept["title"][:80], "budget_minor": 400000, "recipient_id": self.rid, "items": items})
        self.post(f"/wishlist/{saved['id']}/to-history", {"status": "planned"})
        return cid, wish, saved, b, idea


class WithdrawalTests(Base):
    def check_withdrawn(self, cid, wish, saved, bundle, idea):
        blob = self.everything()
        for marker in (LIKE, OWNS, "saved interest", "you saved this"):
            self.assertNotIn(marker, blob, marker)
        # UNDERSTAND and REMEMBER: nothing is remembered or offered
        profile = self.acc.discovery_profile(self.uid, self.rid)
        self.assertEqual((profile["memories"], profile["memory"]["used"]), ([], False))
        # DISCOVER: the conversation that used the memory is gone; a new one has no memory-derived reasons
        self.assertEqual(self.resume(cid, user=self.u).status_code, 404)
        fresh = self.start(message="a birthday gift", user=self.u)["conversation_id"]
        self.assertNotIn("gardening", json.dumps(self.use(fresh, self.rid, user=self.u).json()).lower())
        # ORGANISE: items survive; the explanation is gone, the person's own note and the gift's name stay
        items = {i["id"]: i for i in self.get("/wishlist")["items"]}
        self.assertTrue({wish["id"], saved["id"]} <= set(items))
        self.assertEqual(len(items), 3)  # nothing was deleted
        w = items[wish["id"]]
        self.assertEqual((w["title"], w["note"]), (idea["title"], "my own note about gardening"))
        self.assertFalse([r for r in w["payload"]["reasons"] if "gardening" in r.lower()])
        concept = items[saved["id"]]
        self.assertEqual((concept["title"], concept["description"]), (scrub.REMOVED_CONCEPT, None))
        self.assertTrue(concept["payload"]["components"])  # the plan itself survives
        self.assertNotIn("generated", concept["payload"])
        self.assertEqual(self.get("/gifts")["gifts"][0]["title"], scrub.REMOVED_CONCEPT)  # the history copy of the generated title too
        # PLAN: the bundle survives with its gifts and money; copies are gone; the person's own line is untouched
        b = self.get(f"/bundles/{bundle['id']}")
        self.assertEqual((b["name"], b["item_count"], b["totals"]["total_minor"]), (scrub.REMOVED_BUNDLE, bundle["item_count"], bundle["totals"]["total_minor"]))
        self.assertIn("My own hamper", [i["title"] for i in b["items"]])
        # CREATE and PLAN again: new work uses none of it
        again = self.post("/discover/studio/concept", {"budget": 1500, "recipient_id": self.rid})
        # (wishlist left out: the person's saved item keeps its gift name, which is theirs to delete)
        built = self.post("/discover/bundler/build", {"budget": 3000, "recipient_id": self.rid, "use_wishlist": False})
        for out in (again, built):
            self.assertNotIn(LIKE, json.dumps(out).lower())
            self.assertNotIn("gardening", json.dumps(out).lower())

    def prove_copies_existed(self, *_):
        blob = self.everything()
        for marker in (LIKE, "saved interest"):
            self.assertIn(marker, blob)

    def test_account_consent_withdrawn(self):
        made = self.build_all_pillars()
        self.prove_copies_existed()
        self.acc.set_consent(self.uid, "memory", False)
        self.check_withdrawn(*made)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM recipient_memories")[0][0], 0)

    def test_one_recipients_memory_switched_off_leaves_others_alone(self):
        made = self.build_all_pillars()
        dads = gifting.add_wishlist(self.acc, self.uid, {"item_type": "idea", "title": "Book light", "recipient_id": self.dad["id"],
                                                         "payload": {"reasons": ["Matches Dad's saved interest in reading", "Matches Dad's saved interest in gardening"]}})
        self.acc.update_recipient(self.uid, self.rid, {"memory_enabled": False})
        kept = gifting.get_wishlist_item(self.acc, self.uid, dads["id"])["payload"]["reasons"]
        self.assertEqual(len(kept), 2)  # Dad's items are not touched by Mum's withdrawal
        self.assertEqual([m["text"] for m in self.acc.list_memories(self.uid, self.dad["id"])], ["reading"])
        gifting.delete_wishlist(self.acc, self.uid, dads["id"])
        self.check_withdrawn(*made)

    def test_forgetting_everything_or_one_note_also_removes_its_copies(self):
        made = self.build_all_pillars()
        one = next(m for m in self.acc.list_memories(self.uid, self.rid) if m["text"] == "gardening")
        self.acc.delete_memory(self.uid, self.rid, one["id"])
        w = gifting.get_wishlist_item(self.acc, self.uid, made[1]["id"])
        self.assertFalse([r for r in w["payload"]["reasons"] if "gardening" in r.lower()])
        self.assertIn(LIKE, self.everything())  # other memories and their copies are untouched
        self.acc.clear_memories(self.uid, self.rid)
        self.assertNotIn(LIKE, json.dumps(self.get("/account/export")).lower())

    def test_editing_a_note_removes_copies_of_the_old_wording(self):
        self.build_all_pillars()
        m = next(m for m in self.acc.list_memories(self.uid, self.rid) if m["text"] == LIKE)
        self.acc.update_memory(self.uid, self.rid, m["id"], None, "stamp collecting")
        self.assertNotIn(LIKE, self.everything())

    def test_copies_are_found_even_on_an_item_moved_to_nobody_or_to_someone_else(self):
        _, wish, saved, bundle, _ = self.build_all_pillars()
        gifting.update_wishlist(self.acc, self.uid, wish["id"], {"recipient_id": None})
        gifting.update_wishlist(self.acc, self.uid, saved["id"], {"recipient_id": self.dad["id"]})
        gifting.update_bundle(self.acc, self.uid, bundle["id"], {"recipient_id": None})
        self.acc.set_consent(self.uid, "memory", False)
        self.assertNotIn(LIKE, self.everything())
        self.assertNotIn("saved interest", self.everything())

    def test_wording_the_person_wrote_is_preserved(self):
        _, _, saved, _, _ = self.build_all_pillars()
        gifting.update_wishlist(self.acc, self.uid, saved["id"], {"title": f"My {LIKE} surprise", "description": f"I wrote this about {LIKE}"})
        gifting.add_gift(self.acc, self.uid, self.rid, {"title": f"{LIKE} binoculars", "note": f"she mentioned {LIKE}"})
        manual = gifting.add_wishlist(self.acc, self.uid, {"item_type": "manual", "title": "Hat", "description": f"for {LIKE}", "note": LIKE, "recipient_id": self.rid})
        self.acc.set_consent(self.uid, "memory", False)
        c = gifting.get_wishlist_item(self.acc, self.uid, saved["id"])
        self.assertEqual((c["title"], c["description"]), (f"My {LIKE} surprise", f"I wrote this about {LIKE}"))
        m = gifting.get_wishlist_item(self.acc, self.uid, manual["id"])
        self.assertEqual((m["description"], m["note"]), (f"for {LIKE}", LIKE))
        self.assertIn(f"{LIKE} binoculars", [g["title"] for g in gifting.list_gifts(self.acc, self.uid)])

    def test_calendar_planning_chat_is_forgotten_and_a_removed_profile_does_not_hide_a_chat(self):
        o = occasions.add_occasion(self.acc, self.uid, {"title": "Day", "date": "2027-05-05", "recipient_id": self.rid}, datetime.now(timezone.utc).date())
        planned = self.start(user=self.u)["conversation_id"]
        self.post(f"/discover/conversations/{planned}/occasion", {"occasion_id": o["id"], "use_profile": True})
        removed = self.start(user=self.u)["conversation_id"]
        self.assertEqual(self.use(removed, self.rid, user=self.u).status_code, 200)
        self.assertEqual(self.c.delete(f"/discover/conversations/{removed}/profile", headers=self.H(user=self.u)).status_code, 200)
        untouched = self.start(user=self.u)["conversation_id"]
        self.use(untouched, self.dad["id"], user=self.u)
        self.acc.update_recipient(self.uid, self.rid, {"memory_enabled": False})
        self.assertEqual([self.resume(c, user=self.u).status_code for c in (planned, removed, untouched)], [404, 404, 200])

    def test_matching_is_by_whole_words(self):
        m = scrub.Matcher(["art"], wording=False)
        self.assertTrue(m.mentions("Matches the interest in art"))
        self.assertFalse(m.mentions("Start with a party"))
        self.assertFalse(scrub.Matcher(["", "a"], wording=False).mentions("a thing"))


class DeletionTests(Base):
    def populate(self):
        made = self.build_all_pillars()
        today = datetime.now(timezone.utc).date()
        o = occasions.add_occasion(self.acc, self.uid, {"title": "Mum day", "date": "2027-05-05", "recipient_id": self.rid, "remind_days": [7]}, today)
        occasions.act(self.acc, self.uid, o["id"], {"action": "handled", "occurrence_date": o["next_date"]}, today)
        mum_wish = gifting.add_wishlist(self.acc, self.uid, {"item_type": "manual", "title": "Shawl", "recipient_id": self.rid})
        dad_wish = gifting.add_wishlist(self.acc, self.uid, {"item_type": "manual", "title": "Dad book", "recipient_id": self.dad["id"]})
        loose = gifting.add_wishlist(self.acc, self.uid, {"item_type": "manual", "title": "Loose idea"})
        dad_gift = gifting.add_gift(self.acc, self.uid, self.dad["id"], {"title": "Dad gift", "wishlist_item_id": mum_wish["id"]})
        dad_bundle = gifting.add_bundle(self.acc, self.uid, recipient_id=self.dad["id"], name="Dad set", occasion=None, budget_minor=100,
                                        items=[{"title": "x", "allocation_minor": 100, "wishlist_item_id": mum_wish["id"]}])
        occasions.add_occasion(self.acc, self.uid, {"title": "Dad day", "date": "2027-06-06", "recipient_id": self.dad["id"]}, today)
        return made, dad_wish, loose, dad_gift, dad_bundle

    def test_preview_counts_every_linked_record_by_type(self):
        self.populate()
        p = self.get(f"/recipients/{self.rid}/deletion-preview")
        self.assertEqual(p["counts"], {"profile": 1, "traits": 1, "memories": 3, "gift_history": 1, "occasions": 1, "wishlist_items": 4, "bundles": 1})
        self.assertEqual((p["name"], p["total"], p["backup_retention_days"]), ("Mum", 12, 30))
        self.assertEqual(len(self.get("/recipients")["recipients"]), 2)  # a preview deletes nothing

    def test_deletion_needs_explicit_confirmation_matching_what_was_shown(self):
        self.populate()
        path = f"/recipients/{self.rid}"
        delete = lambda **kw: self.c.request("DELETE", path, headers=self.H(user=self.u), **kw)  # noqa: E731
        self.assertEqual((delete().status_code, delete().json()["code"]), (422, "confirmation_required"))
        for body in ({"confirm": False, "expected_total": 12}, {"confirm": True}, {"expected_total": 12}):
            self.assertEqual(delete(json=body).status_code, 422, body)
        stale = delete(json={"confirm": True, "expected_total": 11})
        self.assertEqual((stale.status_code, stale.json()["code"]), (409, "records_changed"))
        self.assertEqual(len(self.get("/recipients")["recipients"]), 2)
        self.assertEqual(delete(json={"confirm": True, "expected_total": 12}).status_code, 204)
        self.assertEqual(delete(json={"confirm": True, "expected_total": 12}).status_code, 404)

    def test_everything_linked_goes_and_unrelated_records_stay_without_orphans(self):
        made, dad_wish, loose, dad_gift, dad_bundle = self.populate()
        cid = made[0]
        self.acc.delete_recipient(self.uid, self.rid)
        export = self.get("/account/export")
        self.assertEqual([r["name"] for r in export["recipients"]], ["Dad"])
        self.assertEqual({w["id"] for w in export["wishlist"]}, {dad_wish["id"], loose["id"]})
        self.assertEqual([g["id"] for g in export["gift_history"]], [dad_gift["id"]])
        self.assertEqual([b["id"] for b in export["bundles"]], [dad_bundle["id"]])
        self.assertEqual([o["title"] for o in export["occasions"]], ["Dad day"])
        self.assertEqual(export["reminder_actions"], [])
        self.assertEqual((export["gift_history"][0]["wishlist_item_id"], export["bundles"][0]["items"][0]["wishlist_item_id"]), (None, None))
        raw = self.dbpath.read_bytes().decode("latin-1")
        for trace in (self.rid, LIKE, OWNS, "Mum day"):
            self.assertNotIn(trace, raw, trace)  # no orphaned reference and no leftover content, anywhere in the file
        conn = sqlite3.connect(str(self.dbpath))
        self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
        conn.close()
        self.assertEqual(self.resume(cid, user=self.u).status_code, 404)  # the conversation cannot continue
        self.assertEqual(self.c.get(f"/recipients/{self.rid}", headers=self.H(user=self.u)).status_code, 404)

    def test_an_item_reassigned_to_another_recipient_is_theirs_and_is_cleaned_not_deleted(self):
        made = self.build_all_pillars()
        gifting.update_wishlist(self.acc, self.uid, made[1]["id"], {"recipient_id": self.dad["id"]})
        self.acc.delete_recipient(self.uid, self.rid)
        w = gifting.get_wishlist_item(self.acc, self.uid, made[1]["id"])
        self.assertEqual((w["recipient_id"], "origin" in w["payload"]), (self.dad["id"], False))
        self.assertNotIn("Mum", json.dumps(w))

    def test_another_account_can_neither_preview_nor_delete(self):
        other = self.user("o@example.com")
        for r in (self.c.get(f"/recipients/{self.rid}/deletion-preview", headers=self.H(user=other)),
                  self.c.request("DELETE", f"/recipients/{self.rid}", json={"confirm": True, "expected_total": 5}, headers=self.H(user=other))):
            self.assertEqual(r.status_code, 404)
        self.assertEqual(self.c.request("DELETE", f"/recipients/{self.rid}", json={"confirm": True, "expected_total": 5}, headers=self.H(user=self.u, csrf=False)).status_code, 403)

    def test_the_client_cannot_choose_where_content_came_from(self):
        w = self.post("/wishlist", {"item_type": "idea", "title": "x", "recipient_id": self.dad["id"], "payload": {"origin": self.rid, "reasons": []}})
        self.assertEqual(w["payload"]["origin"], self.dad["id"])


# ============================================================================================================ backups
class BackupBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.db = self.dir / "giftbro_accounts.db"
        self.policy = backups.BackupPolicy(key=bytes(range(32)))
        adb.migrate(self.db, policy=self.policy)
        c = sqlite3.connect(str(self.db))
        c.execute("INSERT INTO users(id,email,password_hash,created_at) VALUES ('u1','secret.person@example.com','x','2026-01-01T00:00:00Z')")
        c.commit()
        c.close()
        self.now = datetime(2026, 6, 15, 12, 0, tzinfo=timezone.utc)

    def old(self, days, policy=None):
        with mock.patch.object(backups, "cleanup", lambda *a, **k: None):
            return backups.create(self.db, "test", policy or self.policy, now=self.now - timedelta(days=days))


class EncryptionTests(BackupBase):
    def test_backups_are_encrypted_verified_and_restorable(self):
        f = backups.create(self.db, "manual", self.policy)
        blob = f.read_bytes()
        self.assertTrue(blob.startswith(backups.MAGIC))
        for plain in (b"secret.person@example.com", backups.SQLITE_MAGIC, b"recipient_memories"):
            self.assertNotIn(plain, blob)
        image, _ = backups.decrypt(f, self.policy)
        self.assertTrue(image.startswith(backups.SQLITE_MAGIC))
        self.assertIn(b"secret.person@example.com", image)
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), sorted([self.db.name, f.name]))  # nothing else, no plain temporary file
        self.assertEqual(backups.status(self.db, self.policy), {"retention_days": 30, "encryption": "verified"})

    def test_wrong_key_or_tampering_is_detected(self):
        f = backups.create(self.db, "manual", self.policy)
        with self.assertRaises(backups.BackupError):
            backups.verify(f, backups.BackupPolicy(key=bytes(range(1, 33))))
        self.assertEqual(backups.status(self.db, backups.BackupPolicy(key=bytes(range(1, 33))))["encryption"], "unverified")
        self.assertEqual(backups.status(self.db, backups.BackupPolicy())["encryption"], "unverified")  # no key: nothing is claimed
        data = bytearray(f.read_bytes())
        data[-1] ^= 1
        f.write_bytes(bytes(data))
        with self.assertRaises(backups.BackupError):
            backups.verify(f, self.policy)

    def test_a_plain_old_copy_is_never_called_encrypted(self):
        self.assertEqual(backups.status(self.db, self.policy)["encryption"], "none")
        (self.dir / "giftbro_accounts.db.bak-20260610000000-v3").write_bytes(self.db.read_bytes())
        self.assertEqual(backups.status(self.db, self.policy)["encryption"], "unverified")

    def test_a_failed_verification_leaves_no_file(self):
        with mock.patch.object(backups, "_check_database", side_effect=backups.BackupError("bad")):
            with self.assertRaises(backups.BackupError):
                backups.create(self.db, "manual", self.policy)
        self.assertEqual([p.name for p in self.dir.iterdir()], [self.db.name])

    def test_without_a_key_an_existing_database_is_not_migrated_or_copied(self):
        old = self.dir / "old.db"
        adb.migrate(old, target=1, policy=backups.BackupPolicy())  # a new database needs no backup
        before = old.read_bytes()
        for action in (lambda: adb.migrate(old, policy=backups.BackupPolicy()), lambda: adb.rollback(self.db, 4, policy=backups.BackupPolicy())):
            with self.assertRaises(backups.BackupError):
                action()
        self.assertEqual((old.read_bytes() == before, adb.current_version(old), adb.current_version(self.db)), (True, 1, 5))
        self.assertEqual(list(self.dir.glob("*.bak-*")), [])
        adb.migrate(old, policy=self.policy)
        self.assertEqual((adb.current_version(old), len(list(self.dir.glob("old.db.bak-*-v1.enc")))), (5, 1))

    def test_key_and_retention_settings_are_validated(self):
        ok = AccountsConfig.from_env({"GIFTBRO_BACKUP_KEY": backups.new_key(), "GIFTBRO_BACKUP_RETENTION_DAYS": "7", "GIFTBRO_BACKUP_DIR": str(self.dir)})
        self.assertEqual((ok.backups.retention_days, ok.backups.directory, len(ok.backups.key)), (7, self.dir, 32))
        self.assertEqual(AccountsConfig.from_env({}).backups.retention_days, 30)
        for bad in ({"GIFTBRO_BACKUP_RETENTION_DAYS": "31"}, {"GIFTBRO_BACKUP_RETENTION_DAYS": "0"}, {"GIFTBRO_BACKUP_KEY": "short"},
                    {"GIFTBRO_BACKUP_KEY": "A" * 43}, {"GIFTBRO_BACKUP_CLEANUP_HOURS": "24"}):
            with self.assertRaises(AccountsConfigError, msg=bad):
                AccountsConfig.from_env(bad)
        self.assertNotIn(ok.backups.key.hex(), repr(ok.backups))


class RetentionTests(BackupBase):
    def test_expired_backups_are_removed_early_enough_to_never_pass_the_limit(self):
        young, edge, gone, ancient = self.old(1), self.old(29), self.old(29.8), self.old(400)
        out = backups.cleanup(self.db, self.policy, now=self.now)
        self.assertEqual(out, {"removed": 2, "kept": 2, "failed": 0})
        self.assertEqual([young.exists(), edge.exists(), gone.exists(), ancient.exists()], [True, True, False, False])
        # simulate the running server: a clean-up every interval never lets one live longer than the limit
        born = self.now - timedelta(days=1)
        t = self.now
        while young.exists():
            t += timedelta(hours=self.policy.cleanup_hours)
            backups.cleanup(self.db, self.policy, now=t)
        self.assertLessEqual(t - born, timedelta(days=30))

    def test_shorter_retention_is_configurable(self):
        f = self.old(8)
        week = backups.BackupPolicy(key=self.policy.key, retention_days=7)
        backups.cleanup(self.db, week, now=self.now)
        self.assertFalse(f.exists())

    def test_renaming_or_future_dating_does_not_extend_a_backup(self):
        f = self.old(60)
        renamed = f.with_name("giftbro_accounts.db.bak-20260615000000-test.enc")
        f.rename(renamed)
        backups.cleanup(self.db, self.policy, now=self.now)
        self.assertFalse(renamed.exists())  # the sealed header still says how old it is
        plain = self.dir / "giftbro_accounts.db.bak-20990101000000-v2"
        plain.write_bytes(b"x")
        stamp = (self.now - timedelta(days=90)).timestamp()
        os.utime(plain, (stamp, stamp))
        backups.cleanup(self.db, self.policy, now=self.now)
        self.assertFalse(plain.exists())

    def test_cleanup_can_never_delete_the_active_legacy_or_unrelated_files(self):
        (self.dir / "legacy-db-backups").mkdir()
        long_ago = (self.now - timedelta(days=999)).timestamp()
        protected = [self.db, self.dir / "giftbro.db", self.dir / "giftbro.db.bak-20261122-185417", self.dir / "legacy-db-backups" / "giftbro.backup.db",
                     self.dir / "legacy-db-backups" / "giftbro_accounts.db.bak-20000101000000-v1", self.dir / "other.db.bak-20000101000000-v1.enc",
                     self.dir / "giftbro_accounts.db.bak-notes.txt", self.dir / "giftbro_accounts.db-journal", self.dir / "giftbro_accounts.db.bak-20000101-1"]
        for p in protected:
            if p != self.db:
                p.write_bytes(b"keep")
            os.utime(p, (long_ago, long_ago))
        folder = self.dir / "giftbro_accounts.db.bak-20000101000000-adir"
        folder.mkdir()
        policy = backups.BackupPolicy(key=self.policy.key, protected=(self.dir / "giftbro.db",))
        for candidate in (policy, backups.BackupPolicy(key=self.policy.key, directory=self.dir / "legacy-db-backups")):
            backups.cleanup(self.db, candidate, now=self.now)
        self.assertEqual([p.name for p in protected if not p.exists()], [])
        self.assertTrue(folder.is_dir())
        # even a database whose name looked like a backup is protected when it is the active one
        trap = self.dir / "x.db.bak-20000101000000-v1"
        trap.write_bytes(b"keep")
        backups.cleanup(self.dir / "x.db", backups.BackupPolicy(protected=(trap,)), now=self.now)
        self.assertTrue(trap.exists())

    def test_a_misconfigured_accounts_path_cannot_reach_the_preserved_legacy_backup(self):
        legacy = self.dir / "giftbro.db"
        preserved = self.dir / "giftbro.db.bak-20261122-185417"
        for p in (legacy, preserved):
            p.write_bytes(b"keep")
        backups.cleanup(legacy, backups.BackupPolicy(protected=(legacy,)), now=datetime(2030, 1, 1, tzinfo=timezone.utc))
        self.assertTrue(legacy.exists() and preserved.exists())

    def test_logs_carry_counts_only(self):
        self.old(60)
        with self.assertLogs("giftbro.backups", level="DEBUG") as logged:
            backups.create(self.db, "manual", self.policy, now=self.now)
        text = "\n".join(r.getMessage() for r in logged.records)
        self.assertIn("1 expired removed", text)
        for private in (str(self.dir), self.db.name, "secret.person", self.policy.key.hex()):
            self.assertNotIn(private, text)

    def test_opening_the_accounts_service_and_the_periodic_task_both_clean_up(self):
        import accounts

        f = self.old(60)
        before = accounts.get_accounts()
        self.addCleanup(lambda: accounts.configure({"GIFTBRO_ACCOUNTS_DB": str(before.cfg.db_path)}, secret="s" * 40))
        accounts.configure({"GIFTBRO_ACCOUNTS_DB": str(self.db)}, secret="s" * 40)
        self.assertFalse(f.exists())
        g = self.old(60)
        stop = backups.start_maintenance(self.db, self.policy)
        for _ in range(200):
            if not g.exists():
                break
            stop.wait(0.02)
        stop.set()
        self.assertFalse(g.exists())

    def test_command_line_restore_never_overwrites(self):
        f = backups.create(self.db, "manual", self.policy)
        env = {"GIFTBRO_ACCOUNTS_DB": str(self.db), "GIFTBRO_BACKUP_KEY": __import__("base64").urlsafe_b64encode(self.policy.key).decode()}
        with mock.patch.dict(os.environ, env), mock.patch("sys.stdout"), mock.patch("sys.stderr"):
            self.assertEqual(backups.main(["verify"]), 0)
            self.assertEqual(backups.main(["restore", str(f), str(self.db)]), 1)
            self.assertEqual(backups.main(["restore", str(f), str(self.dir / "restored.db")]), 0)
        self.assertEqual(adb.current_version(self.dir / "restored.db"), 5)


class RetentionEndpointTests(Base):
    def test_says_none_then_unverified_for_a_plain_file_and_never_paths(self):
        out = self.get("/account/data-retention")
        self.assertEqual(out, {"retention_days": 30, "encryption": "none"})
        (self.dbpath.parent / f"{self.dbpath.name}.bak-{datetime.now(timezone.utc):%Y%m%d%H%M%S}-v1").write_bytes(b"plain")
        self.assertEqual(self.get("/account/data-retention")["encryption"], "unverified")
        self.assertEqual(self.c.get("/account/data-retention", headers=self.H()).status_code, 401)


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    unittest.main()
