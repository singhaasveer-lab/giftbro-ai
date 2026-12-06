"""Tests for the Gift Bundler, Gift Studio, repeat-gift awareness and how they connect to discovery, the wishlist and the gift history.

Rules under test: bundle arithmetic never exceeds the budget; variety; saved exclusions, owned items and recorded history are respected (history informs
but never removes); wishlist ideas are included; Studio/messages use only supplied or approved details and never invent a memory; every route enforces
ownership, consent and CSRF; nothing calls a model or the network. Temporary databases only.
"""
import ast
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_recipient_intelligence import A_SID, B_SID, NO_LLM, HttpBase, MARKER, NotConnected, setUpModule, tearDownModule  # noqa: E402,F401

from discovery.service import DiscoveryService  # noqa: E402

from accounts import gifting  # noqa: E402
from discovery import bundler, history, studio  # noqa: E402


def spec(**kw):
    base = dict(budget=2000, size=3, occasion="birthday", relationship="mother", interests=["gardening", "reading", "tea"])
    return bundler.Spec(**{**base, **kw})


class AllocationTests(unittest.TestCase):
    def test_shares_never_exceed_and_exactly_match_the_budget(self):
        for budget in (50, 99, 100, 299, 999, 1000, 2500, 12345, 1_000_000):
            for n in range(1, 7):
                if budget < n * 50:
                    continue
                s = bundler.allocate(budget, n)
                self.assertEqual((len(s), sum(s)), (n, budget), (budget, n))
                self.assertTrue(all(x >= 0 for x in s))

    def test_lead_gift_gets_the_larger_share(self):
        s = bundler.allocate(3000, 3)
        self.assertGreater(s[0], s[1])


class BundlerTests(unittest.TestCase):
    def test_build_is_varied_within_budget_and_labels_amounts_as_suggestions(self):
        b = bundler.build(spec())
        self.assertEqual(b["size"], 3)
        cats = [i["category"] for i in b["items"]]
        self.assertEqual(len(set(cats)), 3, cats)
        self.assertEqual(sum(i["allocation_minor"] for i in b["items"]), 2000 * 100)
        self.assertIn("not prices", b["note"])
        t = gifting.bundle_totals(b["items"], b["budget_minor"])
        self.assertTrue(t["within_budget"])
        for i in b["items"]:
            self.assertEqual({k for k in i} & {"price", "url", "retailer", "image_url"}, set())
            self.assertTrue(i["why"])

    def test_exclusions_owned_and_excluded_titles_are_respected(self):
        b = bundler.build(spec(interests=["candles", "reading"], excluded=["scents"], owned=["journal"], excluded_titles=["Book light"]))
        titles = " | ".join(i["title"].lower() for i in b["items"])
        for bad in ("candle", "scent", "journal", "book light"):
            self.assertNotIn(bad, titles)

    def test_history_informs_but_never_removes(self):
        plain = bundler.build(spec())
        first = plain["items"][0]["title"]
        b = bundler.build(spec(history=[{"title": first, "status": "given", "event_date": "2026-01-02"}], label="Mum"))
        mark = [i for i in b["items"] if i["repeat_note"]]
        # it is demoted behind fresh ideas but stays available, and when it is used it is explained
        for i in mark:
            self.assertIn("You recorded giving Mum", i["repeat_note"])
        self.assertTrue(b["items"])
        self.assertNotEqual([i["title"] for i in b["items"]][0], first)

    def test_wishlist_items_are_included_and_flagged_as_the_persons_own(self):
        b = bundler.build(spec(wishlist=[{"id": "w1", "title": "Silk scarf", "status": "saved", "item_type": "manual", "priority": "high", "category": "Fashion"}]))
        got = [i for i in b["items"] if i["kind"] == "wishlist"]
        self.assertEqual([(i["title"], i["wishlist_item_id"]) for i in got], [("Silk scarf", "w1")])
        self.assertIn("wishlist", got[0]["why"][0].lower())

    def test_purchased_wishlist_items_and_nested_bundles_are_never_used(self):
        b = bundler.build(spec(wishlist=[{"id": "w1", "title": "Silk scarf", "status": "purchased", "item_type": "manual"},
                                         {"id": "w2", "title": "Spa bundle", "status": "saved", "item_type": "bundle"}]))
        self.assertFalse([i for i in b["items"] if i["kind"] == "wishlist"])

    def test_tiny_budgets_reduce_the_gifts_and_say_so(self):
        b = bundler.build(spec(budget=120, size=5))
        self.assertEqual(b["size"], 2)
        self.assertTrue(b["warnings"])
        self.assertEqual(sum(i["allocation_minor"] for i in b["items"]), 12000)
        with self.assertRaises(ValueError):
            bundler.build(spec(budget=10))

    def test_variants_change_the_bundle_and_replace_keeps_the_slot_amount(self):
        a, c = bundler.build(spec()), bundler.build(spec(variant=2))
        self.assertNotEqual([i["title"] for i in a["items"]], [i["title"] for i in c["items"]])
        new = bundler.replace(spec(), a["items"], 1)
        self.assertNotIn(new["title"], [i["title"] for i in a["items"]])
        self.assertEqual(new["allocation_minor"], a["items"][1]["allocation_minor"])
        with self.assertRaises(ValueError):
            bundler.replace(spec(), a["items"], 9)

    def test_no_model_or_network_imports(self):
        for mod in ("bundler", "studio", "history"):
            tree = ast.parse((ROOT / "discovery" / f"{mod}.py").read_text(encoding="utf8"))
            names = {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)} | {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
            for bad in ("llm", "gemini", "requests", "httpx", "urllib", "socket", "google"):
                self.assertFalse([n for n in names if bad in n.lower()], (mod, bad))


class SimilarityTests(unittest.TestCase):
    def test_matches_and_non_matches(self):
        yes = [("Herb garden kit", "Indoor herb garden"), ("Leather wallet", "Brown leather wallet"), ("Scented candles", "Scented candle gift set"), ("Tea", "Herbal tea sampler")]
        no = [("Gardening tools", "Gardening book"), ("Coffee mug", "Coffee beans"), ("Photo frame", "Leather journal"), ("", "x")]
        for a, b in yes:
            self.assertTrue(history.similar(a, b), (a, b))
        for a, b in no:
            self.assertFalse(history.similar(a, b), (a, b))

    def test_wording_depends_on_status(self):
        msg = lambda st: history.note_for("Leather wallet", [{"title": "Brown leather wallet", "status": st, "event_date": "2025-11-02"}], "Dad").message  # noqa: E731
        self.assertIn("recorded giving Dad", msg("given"))
        self.assertIn("recorded buying", msg("purchased"))
        self.assertIn("already have", msg("planned"))
        self.assertIn("Nov 2025", msg("given"))
        self.assertIn("You can still choose it", msg("given"))


class StudioTests(unittest.TestCase):
    def brief(self, **kw):
        return studio.Brief(**{"theme": "gift_box", "budget": 1500, "label": "Mum", "interests": ["gardening"], **kw})

    def test_every_theme_produces_a_complete_concept_within_budget(self):
        for theme in studio.THEMES:
            for variant in range(3):
                c = studio.concept(self.brief(theme=theme, variant=variant))
                for key in ("title", "description", "why", "materials", "difficulty", "components", "personalisation", "steps", "presentation"):
                    self.assertTrue(c[key], (theme, key))
                self.assertEqual(sum(x["allocation_minor"] for x in c["components"]), 150000, theme)
                self.assertIn("not a product", c["note"])

    def test_why_uses_only_what_was_supplied_and_memory_is_never_invented(self):
        c = studio.concept(self.brief(theme="memory", interests=[], details=[]))
        self.assertTrue(c["needs_details"])
        self.assertTrue(any("did not make one up" in p for p in c["personalisation"]))
        self.assertFalse([w for w in c["why"] if "likes" in w])
        d = studio.concept(self.brief(theme="memory", details=["she taught me to bake"]))
        self.assertFalse(d["needs_details"])
        self.assertIn("You mentioned: she taught me to bake", d["why"])

    def test_variants_and_themes_change_the_concept_and_budget_changes_the_amounts(self):
        a, b = studio.concept(self.brief(variant=0)), studio.concept(self.brief(variant=1))
        self.assertNotEqual(a["title"], b["title"])
        small = studio.concept(self.brief(budget=500))
        self.assertEqual(sum(x["allocation_minor"] for x in small["components"]), 50000)
        self.assertNotEqual(studio.concept(self.brief(theme="experience"))["theme_label"], a["theme_label"])
        with self.assertRaises(ValueError):
            studio.concept(self.brief(theme="nope"))
        with self.assertRaises(ValueError):
            studio.concept(self.brief(budget=10))

    def test_messages_are_editable_drafts_that_use_only_given_details(self):
        for kind in studio.MESSAGE_KINDS:
            for tone in studio.TONES:
                m = studio.message(kind, label="Mum", relationship="mother", occasion="birthday", sender="Asha", details=[], tone=tone)
                self.assertTrue(m["needs_details"])
                self.assertIn("[", m["text"])  # a bracketed prompt, not an invented memory
        m = studio.message("letter", label="Mum", relationship=None, occasion=None, sender=None, details=["the monsoon chai we shared"], tone="heartfelt")
        self.assertIn("the monsoon chai we shared", m["text"])
        self.assertFalse(m["needs_details"])
        self.assertNotEqual(studio.message("note", label="A", relationship=None, occasion=None, sender=None, details=["x"], variant=0)["text"],
                            studio.message("note", label="A", relationship=None, occasion=None, sender=None, details=["x"], variant=1)["text"])


class ToolRoutes(HttpBase):
    def setUp(self):
        super().setUp()
        self.routes.service = DiscoveryService(providers=[NotConnected()], **NO_LLM)  # no retailer connected, so the chat offers ideas
        self.u = self.user()
        self.rec = self.recipient(self.u["id"])  # Mum: likes gardening, reading; dislikes strong fragrances
        self.rid = self.rec["id"]

    def post(self, path, body, user="u", anon=A_SID, **kw):
        return self.c.post(path, json=body, headers=self.H(anon, self.u if user == "u" else user, **kw))

    def chat(self):
        """A conversation about Mum with a saved profile applied, after a first search (so there are ideas to look at)."""
        cid = self.start(message="a birthday gift for my mum", user=self.u)["conversation_id"]
        out = self.use(cid, self.rid, user=self.u)
        self.assertEqual(out.status_code, 200, out.text)
        return self.u, self.rec, cid, out.json()

    BUILD = {"budget": 2000, "size": 3, "occasion": "birthday"}

    def test_anonymous_bundler_and_studio_work_without_an_account(self):
        r = self.post("/discover/bundler/build", {**self.BUILD, "interests": ["painting", "tea"]}, user=None)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(sum(i["allocation_minor"] for i in r.json()["items"]), 200000)
        self.assertTrue(r.json()["totals"]["within_budget"])
        self.assertEqual(self.post("/discover/studio/concept", {"budget": 800, "theme": "handmade", "interests": ["painting"]}, user=None).status_code, 200)
        self.assertEqual(self.post("/discover/studio/message", {"kind": "note", "name": "Sam"}, user=None).status_code, 200)

    def test_naming_a_recipient_needs_a_login_ownership_and_csrf(self):
        body = {**self.BUILD, "recipient_id": self.rid}
        self.assertEqual(self.post("/discover/bundler/build", body, user=None).status_code, 401)
        other = self.user("other@example.com")
        missing = self.post("/discover/bundler/build", {**body, "recipient_id": "nope"}, user=other)
        theirs = self.post("/discover/bundler/build", body, user=other)
        self.assertEqual((theirs.status_code, theirs.json()), (missing.status_code, missing.json()))
        self.assertEqual(theirs.status_code, 404)
        self.assertEqual(self.post("/discover/bundler/build", body, csrf=False).status_code, 403)
        self.assertEqual(self.post("/discover/studio/concept", {"budget": 500, "recipient_id": self.rid}, user=other).status_code, 404)
        self.assertEqual(self.post("/discover/studio/message", {"kind": "note", "recipient_id": self.rid}, user=other).status_code, 404)

    def test_recipient_bundle_applies_exclusions_history_and_wishlist(self):
        self.acc.add_memory(self.u["id"], self.rid, "owns", "Garden trowel")
        first = self.post("/discover/bundler/build", {**self.BUILD, "recipient_id": self.rid}).json()
        self.assertEqual(first["recipient_label"], "Mum")
        titles = [i["title"].lower() for i in first["items"]]
        self.assertFalse([t for t in titles if "candle" in t or "scent" in t or "trowel" in t], titles)
        gifting.add_wishlist(self.acc, self.u["id"], {"item_type": "manual", "title": "Embroidered shawl", "recipient_id": self.rid, "priority": "high"})
        gifting.add_gift(self.acc, self.u["id"], self.rid, {"title": first["items"][0]["title"], "status": "given", "event_date": "2026-02-01"})
        again = self.post("/discover/bundler/build", {**self.BUILD, "recipient_id": self.rid}).json()
        self.assertIn("Embroidered shawl", [i["title"] for i in again["items"]])
        self.assertNotEqual(again["items"][0]["title"], first["items"][0]["title"])
        off = self.post("/discover/bundler/build", {**self.BUILD, "recipient_id": self.rid, "use_wishlist": False}).json()
        self.assertNotIn("Embroidered shawl", [i["title"] for i in off["items"]])

    def test_memory_consent_off_means_no_saved_preferences_are_used(self):
        self.acc.add_memory(self.u["id"], self.rid, "owns", "photo frame")
        body = {"budget": 3000, "size": 6, "occasion": "birthday", "recipient_id": self.rid}
        titles = lambda: " | ".join(i["title"].lower() for i in self.post("/discover/bundler/build", body).json()["items"])  # noqa: E731
        self.assertNotIn("photo frame", titles())  # what Mum already owns is not suggested
        self.acc.add_memory(self.u["id"], self.rid, "dislikes", "plants")
        self.assertNotIn("plant", titles())  # her saved dislike applies to the bundle (it would otherwise suggest an indoor plant kit)
        self.assertNotIn("scented", titles())
        self.acc.update_recipient(self.u["id"], self.rid, {"memory_enabled": False})
        self.assertIn("photo frame", titles())  # memory switched off: nothing saved is applied any more
        self.assertIn("plant", titles())

    def test_replace_route_keeps_the_amount_and_validates(self):
        b = self.post("/discover/bundler/build", {**self.BUILD, "interests": ["painting", "tea", "music"]}, user=None).json()
        cur = [{"title": i["title"], "category": i["category"], "allocation_minor": i["allocation_minor"]} for i in b["items"]]
        r = self.post("/discover/bundler/replace", {**self.BUILD, "interests": ["painting", "tea", "music"], "current": cur, "index": 1}, user=None)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["item"]["allocation_minor"], cur[1]["allocation_minor"])
        self.assertEqual(self.post("/discover/bundler/replace", {**self.BUILD, "current": cur, "index": 9}, user=None).status_code, 422)

    def test_bad_input_is_refused(self):
        for body in ({"budget": 10}, {**self.BUILD, "size": 9}, {**self.BUILD, "extra": 1}, {**self.BUILD, "interests": ["x"] * 13}):
            self.assertEqual(self.post("/discover/bundler/build", body, user=None).status_code, 422, body)
        self.assertEqual(self.post("/discover/studio/concept", {"budget": 500, "theme": "bogus"}, user=None).status_code, 422)
        self.assertEqual(self.post("/discover/studio/message", {"kind": "poem"}, user=None).status_code, 422)

    def test_studio_concept_uses_the_approved_profile_only_when_consented(self):
        r = self.post("/discover/studio/concept", {"budget": 900, "theme": "memory", "recipient_id": self.rid}).json()
        self.assertEqual(r["recipient_label"], "Mum")
        self.assertTrue(any("gardening" in w.lower() for w in r["why"]))
        self.acc.update_recipient(self.u["id"], self.rid, {"memory_enabled": False})
        r2 = self.post("/discover/studio/concept", {"budget": 900, "theme": "memory", "recipient_id": self.rid}).json()
        self.assertFalse(any("gardening" in w.lower() for w in r2["why"]))
        self.assertTrue(r2["needs_details"])

    # ------------------------------------------------------------------ discovery integration
    def test_repeat_notes_appear_resume_and_can_be_acknowledged_without_removing_the_idea(self):
        user, rec, cid, turn = self.chat()
        ideas = turn["ideas"]
        self.assertTrue(ideas)
        self.assertTrue(all(i["repeat"] is None for i in ideas))
        target = ideas[0]
        gifting.add_gift(self.acc, user["id"], rec["id"], {"title": target["title"], "status": "given", "event_date": "2026-01-01"})
        got = self.resume(cid, user=user).json()["turn"]["ideas"]
        self.assertEqual(len(got), len(ideas))  # nothing removed
        note = next(i for i in got if i["id"] == target["id"])["repeat"]
        self.assertEqual((note["status"], note["ignored"]), ("given", False))
        self.assertIn("You recorded giving Mum", note["message"])
        ack = self.post(f"/discover/conversations/{cid}/repeat-ack", {"idea_id": target["id"]})
        self.assertEqual(ack.status_code, 200)
        self.assertTrue(next(i for i in self.resume(cid, user=user).json()["turn"]["ideas"] if i["id"] == target["id"])["repeat"]["ignored"])

    def test_considering_a_gift_does_not_create_a_repeat_note(self):
        user, rec, cid, turn = self.chat()
        gifting.add_gift(self.acc, user["id"], rec["id"], {"title": turn["ideas"][0]["title"], "status": "considering"})
        self.assertTrue(all(i["repeat"] is None for i in self.resume(cid, user=user).json()["turn"]["ideas"]))

    def test_anonymous_conversations_never_read_history(self):
        cid = self.start(message="a birthday gift for my mum who likes gardening")["conversation_id"]
        r = self.resume(cid).json()["turn"]
        self.assertTrue(all(i["repeat"] is None for i in r["ideas"]))

    def test_repeat_ack_needs_the_owner_and_csrf(self):
        user, rec, cid, turn = self.chat()
        body = {"idea_id": turn["ideas"][0]["id"]}
        self.assertEqual(self.post(f"/discover/conversations/{cid}/repeat-ack", body, user=None).status_code, 401)
        self.assertEqual(self.post(f"/discover/conversations/{cid}/repeat-ack", body, csrf=False).status_code, 403)
        other = self.user("o2@example.com")
        self.assertEqual(self.post(f"/discover/conversations/{cid}/repeat-ack", body, user=other).status_code, 404)

    def test_save_idea_to_wishlist_uses_the_servers_copy_and_keeps_the_reasons(self):
        user, rec, cid, turn = self.chat()
        idea = turn["ideas"][0]
        r = self.post(f"/discover/conversations/{cid}/wishlist", {"idea_id": idea["id"], "priority": "high", "note": "ask first"})
        self.assertEqual(r.status_code, 201, r.text)
        w = r.json()
        self.assertEqual((w["item_type"], w["title"], w["recipient_id"], w["priority"], w["status"]), ("idea", idea["title"], rec["id"], "high", "saved"))
        self.assertEqual(w["payload"]["reasons"], idea["reasons"][:6])
        self.assertTrue(w["source_label"])
        self.assertNotIn(cid, json.dumps(w))  # never the conversation id
        self.assertEqual(self.post(f"/discover/conversations/{cid}/wishlist", {"idea_id": idea["id"]}).status_code, 409)  # duplicate prevention
        self.assertEqual(self.post(f"/discover/conversations/{cid}/wishlist", {"idea_id": "ffffffffffff"}).status_code, 404)
        self.assertEqual(self.post(f"/discover/conversations/{cid}/wishlist", {"idea_id": idea["id"], "title": "Hacked"}).status_code, 422)
        self.assertEqual(self.post(f"/discover/conversations/{cid}/wishlist", {"idea_id": idea["id"]}, user=None).status_code, 401)

    def test_bundle_from_chat_uses_the_brief_and_profile(self):
        user, rec, cid, turn = self.chat()
        r = self.post(f"/discover/conversations/{cid}/bundle", {"budget": 1500})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["recipient_label"], "Mum")
        self.assertEqual(sum(i["allocation_minor"] for i in r.json()["items"]), 150000)
        other = self.user("o3@example.com")
        self.assertEqual(self.post(f"/discover/conversations/{cid}/bundle", {"budget": 1500}, user=other).status_code, 404)
        self.assertEqual(self.post(f"/discover/conversations/{cid}/bundle", {"budget": 1500}, anon=B_SID).status_code, 404)

    def test_current_instruction_still_beats_history(self):
        user, rec, cid, turn = self.chat()
        gifting.add_gift(self.acc, user["id"], rec["id"], {"title": turn["ideas"][0]["title"], "status": "given"})
        # asking for the same kind of thing again is honoured: the idea is still offered, with a note
        got = self.resume(cid, user=user).json()["turn"]["ideas"]
        self.assertIn(turn["ideas"][0]["id"], [i["id"] for i in got])

    def test_no_personal_text_in_logs_or_browser_facing_ids(self):
        with self.assertLogs("giftbro", level="DEBUG") as logged:
            import logging
            logging.getLogger("giftbro").debug("probe")
            self.post("/discover/studio/message", {"kind": "note", "name": MARKER, "details": [MARKER]}, user=None)
            self.post("/discover/bundler/build", {**self.BUILD, "interests": [MARKER]}, user=None)
        self.assertNotIn(MARKER, "\n".join(r.getMessage() for r in logged.records))


if __name__ == "__main__":
    unittest.main()
