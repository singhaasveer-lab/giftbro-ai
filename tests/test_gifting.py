"""Tests for the account-side gifting layer: gift history, the unified wishlist and saved bundles.

The rules under test: ownership (another account's anything is a plain 404), explicit-only purchase/given status, four distinguishable wishlist
item types that can never carry retailer data, duplicate prevention, honest bundle arithmetic (suggested allocation vs entered price vs confirmed
amount), CSRF on every write, and export/erasure coverage. Every database is a temporary file; nothing touches the network.
"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_recipient_intelligence import A_SID, HttpBase, MARKER, setUpModule, tearDownModule  # noqa: E402,F401

from accounts import AccountError, gifting  # noqa: E402


class Base(HttpBase):
    def setUp(self):
        super().setUp()
        self.u = self.user()
        self.rec = self.recipient(self.u["id"])
        self.rid = self.rec["id"]

    def req(self, method, path, user=None, **kw):
        return self.c.request(method, path, headers=self.H(user=user or self.u, **{k: kw.pop(k) for k in ("csrf",) if k in kw}), **kw)

    def gift(self, **over):
        d = {"recipient_id": self.rid, "title": "Herb garden kit", **over}
        r = self.req("POST", "/gifts", json=d)
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()

    def wish(self, **over):
        d = {"item_type": "idea", "title": "Handwritten recipe book", **over}
        r = self.req("POST", "/wishlist", json=d)
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()


class GiftHistoryTests(Base):
    def test_four_statuses_and_optional_fields_round_trip(self):
        for s in ("considering", "planned", "purchased", "given"):
            g = self.gift(title=f"Gift {s}", status=s, occasion="Birthday", event_date="2026-03-14", amount_minor=129900, image_url="https://example.com/a.jpg", note="n")
            self.assertEqual((g["status"], g["amount_minor"], g["amount_label"]), (s, 129900, "Entered by you"))
        self.assertEqual(self.req("POST", "/gifts", json={"recipient_id": self.rid, "title": "x", "status": "bought"}).status_code, 422)
        self.assertEqual(len(self.req("GET", "/gifts").json()["gifts"]), 4)

    def test_default_is_considering_and_never_purchased(self):
        self.assertEqual(self.gift()["status"], "considering")

    def test_bad_dates_amounts_and_images_are_refused(self):
        for bad in ({"event_date": "tomorrow"}, {"amount_minor": -5}, {"amount_minor": 1.5}, {"image_url": "javascript:alert(1)"}, {"image_url": "http://x.com/a.png"}):
            self.assertEqual(self.req("POST", "/gifts", json={"recipient_id": self.rid, "title": "x", **bad}).status_code, 422, bad)

    def test_filters_search_and_newest_first(self):
        self.gift(title="Tea sampler", occasion="Birthday", event_date="2025-01-01", status="given")
        self.gift(title="Silk scarf", occasion="Diwali", event_date="2026-01-01", status="purchased")
        self.gift(title="Notebook", status="considering")
        titles = lambda q: [g["title"] for g in self.req("GET", "/gifts" + q).json()["gifts"]]  # noqa: E731
        self.assertEqual(titles(""), ["Silk scarf", "Tea sampler", "Notebook"])
        self.assertEqual(titles("?occasion=Diwali"), ["Silk scarf"])
        self.assertEqual(titles("?status=given"), ["Tea sampler"])
        self.assertEqual(titles("?q=note"), ["Notebook"])
        self.assertEqual(titles("?q=%25"), [])  # a wildcard is literal, not a match-all

    def test_edit_and_delete(self):
        g = self.gift()
        r = self.req("PATCH", f"/gifts/{g['id']}", json={"status": "given", "note": "Loved it", "amount_minor": None})
        self.assertEqual((r.json()["status"], r.json()["note"]), ("given", "Loved it"))
        self.assertEqual(self.req("DELETE", f"/gifts/{g['id']}").status_code, 204)
        self.assertEqual(self.req("DELETE", f"/gifts/{g['id']}").status_code, 404)

    def test_another_account_gets_the_same_404_as_a_missing_row(self):
        g = self.gift()
        other = self.user("other@example.com")
        missing = self.req("PATCH", "/gifts/nope", user=other, json={"note": "x"})
        theirs = self.req("PATCH", f"/gifts/{g['id']}", user=other, json={"note": "x"})
        self.assertEqual((theirs.status_code, theirs.json()), (missing.status_code, missing.json()))
        self.assertEqual(self.req("DELETE", f"/gifts/{g['id']}", user=other).status_code, 404)
        self.assertEqual(self.req("GET", "/gifts", user=other).json()["gifts"], [])
        self.assertEqual(self.req("POST", "/gifts", user=other, json={"recipient_id": self.rid, "title": "x"}).status_code, 404)
        self.assertEqual(self.req("GET", f"/gifts?recipient_id={self.rid}", user=other).status_code, 404)

    def test_writes_need_a_login_and_a_csrf_token(self):
        body = {"recipient_id": self.rid, "title": "x"}
        self.assertEqual(self.c.post("/gifts", json=body, headers=self.H()).status_code, 401)
        self.assertEqual(self.c.post("/gifts", json=body, headers=self.H(user=self.u, csrf=False)).status_code, 403)
        self.assertEqual(self.c.post("/gifts", json=body, headers=self.H(user=self.u, csrf="wrong")).status_code, 403)

    def test_history_for_discovery_skips_considering_and_checks_ownership(self):
        self.gift(title="A", status="considering")
        self.gift(title="B", status="planned")
        self.gift(title="C", status="given", event_date="2026-01-01")
        got = gifting.history_for_discovery(self.acc, self.u["id"], self.rid)
        self.assertEqual(sorted(g["title"] for g in got), ["B", "C"])
        with self.assertRaises(AccountError):
            gifting.history_for_discovery(self.acc, self.user("o@example.com")["id"], self.rid)

    def test_deleting_the_recipient_removes_their_history(self):
        self.gift()
        self.acc.delete_recipient(self.u["id"], self.rid)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM gift_history")[0][0], 0)


class WishlistTests(Base):
    def test_four_types_are_labelled_and_distinct(self):
        labels = {}
        for t in ("idea", "manual", "concept", "bundle"):
            w = self.wish(item_type=t, title=f"{t} thing")
            labels[t] = w["type_label"]
        self.assertEqual(labels, {"idea": "Gift idea", "manual": "Your own entry", "concept": "Gift Studio concept", "bundle": "Gift bundle"})

    def test_commercial_data_cannot_be_stored_anywhere(self):
        for key in ("price", "url", "retailer", "provider", "availability", "rating", "affiliate_url", "image_url"):
            r = self.req("POST", "/wishlist", json={"item_type": "concept", "title": f"c {key}", "payload": {"steps": [{key: "x"}]}})
            self.assertEqual((r.status_code, r.json()["code"] if r.status_code != 201 else ""), (422, "commercial_data_not_allowed"), key)
        self.assertNotIn("price", [c[1] for c in self.sql("PRAGMA table_info(wishlist_items)")])

    def test_duplicates_are_prevented_per_recipient_but_not_across_them(self):
        self.wish(recipient_id=self.rid)
        again = self.req("POST", "/wishlist", json={"item_type": "idea", "title": "  handwritten RECIPE book! ", "recipient_id": self.rid})
        self.assertEqual((again.status_code, again.json()["code"]), (409, "duplicate"))
        other_rec = self.recipient(self.u["id"], name="Dad", relationship="Father")
        self.wish(recipient_id=other_rec["id"])  # same title, different recipient: fine
        self.wish(item_type="manual")  # same title, different type: fine

    def test_priority_notes_category_occasion_and_recipient_edit(self):
        w = self.wish()
        r = self.req("PATCH", f"/wishlist/{w['id']}", json={"priority": "high", "note": "ask her first", "category": "Keepsake", "occasion": "Birthday", "recipient_id": self.rid})
        d = r.json()
        self.assertEqual((d["priority"], d["note"], d["category"], d["occasion"], d["recipient_id"]), ("high", "ask her first", "Keepsake", "Birthday", self.rid))
        self.assertEqual(self.req("PATCH", f"/wishlist/{w['id']}", json={"priority": "urgent"}).status_code, 422)

    def test_search_sort_and_filters(self):
        self.wish(title="Zebra mug", priority="low", category="Kitchen")
        self.wish(title="Apple press", priority="high", item_type="manual", recipient_id=self.rid, occasion="Diwali")
        ids = lambda q: [i["title"] for i in self.req("GET", "/wishlist" + q).json()["items"]]  # noqa: E731
        self.assertEqual(ids("?sort=title"), ["Apple press", "Zebra mug"])
        self.assertEqual(ids("?sort=priority"), ["Apple press", "Zebra mug"])
        self.assertEqual(ids("?item_type=manual"), ["Apple press"])
        self.assertEqual(ids("?recipient_id=none"), ["Zebra mug"])
        self.assertEqual(ids(f"?recipient_id={self.rid}"), ["Apple press"])
        self.assertEqual(ids("?occasion=diwali"), ["Apple press"])
        self.assertEqual(ids("?q=kitchen"), ["Zebra mug"])

    def test_to_history_is_an_explicit_action_and_marks_the_item(self):
        w = self.wish(recipient_id=self.rid, occasion="Birthday")
        self.assertEqual(self.gift(title="unrelated")["status"], "considering")
        self.assertEqual(self.req("GET", "/wishlist").json()["items"][0]["status"], "saved")  # nothing assumed purchased
        r = self.req("POST", f"/wishlist/{w['id']}/to-history", json={"status": "purchased", "amount_minor": 50000})
        self.assertEqual(r.status_code, 201, r.text)
        g = r.json()
        self.assertEqual((g["title"], g["status"], g["wishlist_item_id"], g["occasion"], g["amount_minor"]), ("Handwritten recipe book", "purchased", w["id"], "Birthday", 50000))
        self.assertEqual(self.req("GET", "/wishlist").json()["items"][0]["status"], "purchased")

    def test_planned_does_not_mark_the_item_purchased_and_needs_a_recipient(self):
        w = self.wish()
        self.assertEqual(self.req("POST", f"/wishlist/{w['id']}/to-history", json={"status": "planned"}).json()["code"], "recipient_required")
        self.assertEqual(self.req("POST", f"/wishlist/{w['id']}/to-history", json={"status": "planned", "recipient_id": self.rid}).status_code, 201)
        self.assertEqual(self.req("GET", "/wishlist").json()["items"][0]["status"], "saved")

    def test_ownership_everywhere(self):
        w = self.wish()
        other = self.user("o@example.com")
        orec = self.recipient(other["id"], name="Sis")
        self.assertEqual(self.req("PATCH", f"/wishlist/{w['id']}", user=other, json={"note": "x"}).status_code, 404)
        self.assertEqual(self.req("DELETE", f"/wishlist/{w['id']}", user=other).status_code, 404)
        self.assertEqual(self.req("POST", f"/wishlist/{w['id']}/to-history", user=other, json={"status": "given", "recipient_id": orec["id"]}).status_code, 404)
        self.assertEqual(self.req("POST", "/wishlist", json={"item_type": "idea", "title": "x", "recipient_id": orec["id"]}).status_code, 404)
        self.assertEqual(self.req("GET", "/wishlist", user=other).json()["items"], [])
        # a history entry cannot link someone else's wishlist item
        self.assertEqual(self.req("POST", "/gifts", user=other, json={"recipient_id": orec["id"], "title": "x", "wishlist_item_id": w["id"]}).status_code, 404)

    def test_deleting_a_recipient_deletes_their_wishlist_items_only(self):
        self.wish(recipient_id=self.rid)
        self.wish(title="Unrelated item")
        self.acc.delete_recipient(self.u["id"], self.rid)
        self.assertEqual([i["title"] for i in self.req("GET", "/wishlist").json()["items"]], ["Unrelated item"])

    def test_deleting_a_wishlist_item_keeps_the_history_entry(self):
        w = self.wish(recipient_id=self.rid)
        self.req("POST", f"/wishlist/{w['id']}/to-history", json={"status": "given"})
        self.req("DELETE", f"/wishlist/{w['id']}")
        self.assertEqual(self.req("GET", "/gifts").json()["gifts"][0]["wishlist_item_id"], None)


def line(title, alloc, **kw):
    return {"kind": "idea", "title": title, "allocation_minor": alloc, **kw}


class BundleTests(Base):
    def save(self, items, budget=300000, **kw):
        r = self.req("POST", "/bundles", json={"name": "Birthday set", "budget_minor": budget, "items": items, "recipient_id": self.rid, **kw})
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()

    def test_totals_are_recomputed_and_distinguish_the_three_amounts(self):
        b = self.save([line("A", 100000), line("B", 100000, own_price_minor=80000), line("C", 100000, confirmed_minor=70000, own_price_minor=60000)])
        t = b["totals"]
        self.assertEqual((t["suggested_total_minor"], t["own_prices_total_minor"], t["confirmed_total_minor"]), (300000, 140000, 70000))
        self.assertEqual((t["total_minor"], t["basis"]), (100000 + 80000 + 70000, ["suggested", "your price", "confirmed"]))
        self.assertTrue(t["within_budget"])

    def test_never_called_within_budget_when_it_is_not(self):
        b = self.save([line("A", 100000), line("B", 100000, own_price_minor=250000)], budget=300000)
        self.assertFalse(b["totals"]["within_budget"])
        self.assertEqual(b["totals"]["over_by_minor"], 50000)
        self.assertEqual(self.req("PATCH", f"/bundles/{b['id']}", json={"budget_minor": 350000}).json()["totals"]["within_budget"], True)

    def test_client_supplied_totals_are_ignored(self):
        r = self.req("POST", "/bundles", json={"name": "x", "budget_minor": 100, "items": [line("A", 500)], "totals": {"within_budget": True}})
        self.assertEqual(r.status_code, 422)  # unknown field
        b = self.save([line("A", 500)], budget=100)
        self.assertFalse(b["totals"]["within_budget"])

    def test_items_cannot_carry_commercial_data(self):
        for key in ("price", "url", "retailer", "image_url"):
            r = self.req("POST", "/bundles", json={"name": "x", "budget_minor": 100, "items": [{**line("A", 10), key: "z"}]})
            self.assertEqual((r.status_code, r.json()["code"]), (422, "commercial_data_not_allowed"), key)
        for bad in (line("A", -1), line("A", 1.5), {"title": "", "allocation_minor": 1}, {**line("A", 1), "kind": "product"}):
            self.assertEqual(self.req("POST", "/bundles", json={"name": "x", "budget_minor": 100, "items": [bad]}).status_code, 422, bad)
        self.assertEqual(self.req("POST", "/bundles", json={"name": "x", "budget_minor": 100, "items": []}).status_code, 422)
        self.assertEqual(self.req("POST", "/bundles", json={"name": "x", "budget_minor": 100, "items": [line(str(i), 1) for i in range(13)]}).status_code, 422)

    def test_rename_edit_items_duplicate_and_delete(self):
        b = self.save([line("A", 100000), line("B", 100000)])
        r = self.req("PATCH", f"/bundles/{b['id']}", json={"name": "Renamed", "items": [line("A", 100000), line("C", 50000)]})
        self.assertEqual((r.json()["name"], [i["title"] for i in r.json()["items"]]), ("Renamed", ["A", "C"]))
        d = self.req("POST", f"/bundles/{b['id']}/duplicate", json={})
        self.assertEqual((d.status_code, d.json()["name"]), (201, "Renamed (copy)"))
        self.assertNotEqual(d.json()["id"], b["id"])
        self.req("PATCH", f"/bundles/{d.json()['id']}", json={"items": [line("Z", 1)]})
        self.assertEqual([i["title"] for i in self.req("GET", f"/bundles/{b['id']}").json()["items"]], ["A", "C"])  # the original is untouched
        self.assertEqual(len(self.req("GET", "/bundles").json()["bundles"]), 2)
        self.assertEqual(self.req("DELETE", f"/bundles/{b['id']}").status_code, 204)
        self.assertEqual(self.req("GET", f"/bundles/{b['id']}").status_code, 404)

    def test_ownership_and_csrf(self):
        b = self.save([line("A", 1)])
        other = self.user("o@example.com")
        for m, p, body in (("GET", f"/bundles/{b['id']}", None), ("PATCH", f"/bundles/{b['id']}", {"name": "x"}), ("DELETE", f"/bundles/{b['id']}", None),
                           ("POST", f"/bundles/{b['id']}/duplicate", {})):
            self.assertEqual(self.req(m, p, user=other, **({"json": body} if body is not None else {})).status_code, 404, (m, p))
        self.assertEqual(self.req("POST", "/bundles", user=other, json={"name": "x", "budget_minor": 1, "items": [line("A", 1)], "recipient_id": self.rid}).status_code, 404)
        self.assertEqual(self.c.post("/bundles", json={"name": "x", "budget_minor": 1, "items": [line("A", 1)]}, headers=self.H(user=self.u, csrf=False)).status_code, 403)


class ExportAndPrivacyTests(Base):
    def test_export_includes_gifting_data_and_erasure_removes_it(self):
        self.gift(note=MARKER)
        self.wish(note=MARKER)
        BundleTests.save(self, [line("A", 1)])
        blob = json.dumps(self.req("GET", "/account/export").json())
        self.assertEqual(blob.count(MARKER), 2)
        self.assertTrue({"gift_history", "wishlist", "bundles"} <= set(self.req("GET", "/account/export").json()))
        self.acc.delete_account(self.u["id"], "Correct-Horse-9x", "10.0.0.1")
        for t in ("gift_history", "wishlist_items", "bundles"):
            self.assertEqual(self.sql(f"SELECT COUNT(*) FROM {t}")[0][0], 0, t)

    def test_audit_trail_records_actions_never_content(self):
        self.gift(title=f"{MARKER} gift", note=MARKER)
        self.wish(title=f"{MARKER} wish")
        rows = self.sql("SELECT action, object_type, meta FROM audit_log WHERE action IN ('gift_recorded','wishlist_added')")
        self.assertEqual({r[0] for r in rows}, {"gift_recorded", "wishlist_added"})
        self.assertNotIn(MARKER, json.dumps(rows))


if __name__ == "__main__":
    unittest.main()
