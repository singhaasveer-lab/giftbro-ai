"""Tests for recipient intelligence: using a signed-in person's saved recipient profile in a gifting conversation.

The rules under test:
  * only the signed-in account can use its own recipients; the account is verified by the API from the login token, never from a client;
  * the person chooses explicitly, sees a preview, and can edit or remove the result;
  * consented memory is read only with BOTH consents, and "note" memories, e-mail, birthday and age band are never used;
  * saved dislikes become exclusions for real products AND generated ideas;
  * a profile-based conversation is reachable only by the owning account from the owning browser session, and is forgotten on sign-out,
    consent withdrawal and deletion;
  * nothing about a profile reaches an anonymous endpoint, another account, browser storage or the logs.
Every account database is a temporary file; every retailer is a labelled test fixture; nothing calls Gemini or any network.
Run: python -m unittest discover -s tests -v
"""
import json
import logging
import os
import sqlite3
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("GIFTBRO_API_KEYS", "test-key-0123456789abcdef")
os.environ.setdefault("GIFTBRO_SESSION_SECRET", "test-session-secret-0123456789abcdef-giftbro")

import database  # noqa: E402

_TMP = tempfile.TemporaryDirectory()
database.DB_FILE = Path(_TMP.name) / "ri_test_legacy_unused.db"  # the real giftbro.db is never opened
database.initialize_database()

import security  # noqa: E402
from argon2 import PasswordHasher  # noqa: E402

import accounts  # noqa: E402
import ratelimit  # noqa: E402
from accounts import hooks as account_hooks  # noqa: E402
from discovery import profile as P  # noqa: E402
from discovery.conversation import ConversationStore  # noqa: E402
from discovery.filters import term_excluded  # noqa: E402
from discovery.ideas import suggest_ideas  # noqa: E402
from discovery.providers.base import RetailerProvider  # noqa: E402
from discovery.schemas import Money, RawListing, Requirement, utcnow  # noqa: E402
from discovery.service import DiscoveryService  # noqa: E402

SECRET = "0123456789abcdef0123456789abcdef"
PW = "Correct-Horse-9x"
NO_LLM = dict(llm_extract=lambda *a: None, llm_plan=lambda *a: None)
_FAST = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)  # tests only: keeps hashing fast
_REAL_HASHER = security._hasher
A_SID, B_SID, C_SID = "A" * 22, "B" * 22, "C" * 22
MARKER = "zxqv-private-marker"


def setUpModule():
    security._hasher = _FAST


def tearDownModule():
    security._hasher = _REAL_HASHER


def listing(provider, item, title, price=900):
    return RawListing(provider=provider, provider_item_id=item, title=title, description="MOCK TEST FIXTURE, not a real product",
                      selling_price=Money(amount_minor=price * 100), availability="in_stock", retailer_name="Test Catalog",
                      fetched_at=utcnow(), is_mock=True)


TITLES = ["Fixture Gardening Tool Set", "Fixture Practical Gardening Gloves", "Fixture Reading Light Clip", "Fixture Scented Candle Set",
          "Fixture Luxury Perfume Gift Set", "Fixture Aromatherapy Diffuser Kit", "Fixture Incense Holder Gardening Set", "Fixture Ceramic Planter",
          "Fixture Herbal Tea Sampler Reading Pack"]


class Catalog(RetailerProvider):
    """A retailer whose whole catalogue is fixtures, some of them fragrance products. Unique name: the provider cache is keyed by name."""

    def __init__(self, titles=TITLES):
        self.name, self.display_name = "catalog" + uuid.uuid4().hex[:8], "Test Catalog"
        self._titles = titles

    def is_configured(self):
        return True

    def search(self, query, *, max_price=None, min_price=None, limit=10):
        return [listing(self.name, str(i), t) for i, t in enumerate(self._titles)]


class NotConnected(RetailerProvider):
    name, display_name = "amazon", "Amazon India"

    def is_configured(self):
        return False

    def search(self, query, *, max_price=None, min_price=None, limit=10):  # pragma: no cover
        raise AssertionError("an unconfigured provider must never be searched")


def raw_profile(**over):
    base = {"id": "rid1234567", "name": "Mum", "relationship": "Mother",
            "traits": [{"trait": "practical", "score": 0.9, "source": "user"}],
            "memories": [{"kind": "likes", "text": "gardening, reading"}, {"kind": "dislikes", "text": "Strong fragrances"}],
            "memory": {"consent": True, "recipient_enabled": True, "used": True}}
    base.update(over)
    return base


# =============================================================================================== pure mapping
class MappingTests(unittest.TestCase):
    def test_the_example_profile_becomes_the_expected_brief(self):
        ctx = P.prepare(raw_profile())
        s = ctx.summary
        self.assertEqual((s.label, s.relationship, s.interests, s.styles), ("Mum", "mother", ["gardening", "reading"], ["practical"]))
        self.assertEqual([(e.saved_text, e.kind, e.excluded_as) for e in s.exclusions], [("Strong fragrances", "dislike", "scents")])
        self.assertEqual(s.memory_note, "")
        req = P.apply_to_requirement(Requirement(), ctx)
        self.assertEqual((req.relationship, req.interests, req.excluded_categories, req.gift_style, req.personality),
                         ("mother", ["gardening", "reading"], ["scents"], ["practical"], ["Practical"]))
        self.assertEqual((req.occasion, req.budget_min, req.budget_max), (None, None, None))  # a profile never carries occasion or budget

    def test_dislikes_become_canonical_exclusions_or_stay_as_the_saved_words(self):
        cases = {"Strong fragrances": "scents", "perfume": "scents", "scented candles": "scents", "Jewelry": "jewellery",
                 "necklaces": "jewellery", "clothes": "clothing", "Chocolates": "chocolate", "wine": "alcohol",
                 "spicy food": "spicy food", "wool": "wool"}
        for saved, expected in cases.items():
            with self.subTest(saved):
                self.assertEqual(P.canonical_exclusion(saved), expected)
        self.assertIsNone(P.canonical_exclusion("   "))

    def test_scents_removes_everything_whose_point_is_its_smell(self):
        for title in ("Scented candle set", "Perfume gift set", "Aromatherapy diffuser", "Incense holder", "Attar gift set", "Luxury Cologne"):
            self.assertTrue(term_excluded(title, ["scents"]), title)
        for title in ("Watercolor paint set", "Gardening tool set", "Passport holder"):
            self.assertFalse(term_excluded(title, ["scents"]), title)

    def test_allergies_are_exclusions_and_owned_items_are_not_repeated(self):
        s = P.prepare(raw_profile(memories=[{"kind": "allergy", "text": "peanuts"}, {"kind": "owns", "text": "Kindle, yoga mat"}])).summary
        self.assertEqual([(e.kind, e.excluded_as) for e in s.exclusions], [("allergy", "peanuts")])
        self.assertEqual(s.already_owns, ["kindle", "yoga mat"])
        req = P.apply_to_requirement(Requirement(), P.prepare(raw_profile(memories=[{"kind": "owns", "text": "Kindle"}])))
        self.assertEqual(req.excluded_products, ["kindle"])

    def test_note_memories_and_unusable_text_are_never_used_and_say_so(self):
        s = P.prepare(raw_profile(memories=[
            {"kind": "note", "text": f"{MARKER} her passport number"},
            {"kind": "likes", "text": "she spends every weekend at the nursery buying new plants"},
            {"kind": "style", "text": "something shiny"}, {"kind": "style", "text": "Practical and minimalist"}])).summary
        self.assertNotIn(MARKER, s.model_dump_json())
        self.assertEqual(s.interests, [])
        self.assertEqual({n.text for n in s.not_used}, {"she spends every weekend at the nursery buying new plants", "something shiny"})
        self.assertEqual(sorted(s.styles), ["minimalist", "practical"])

    def test_only_strong_traits_count_and_each_keeps_who_recorded_it(self):
        s = P.prepare(raw_profile(traits=[
            {"trait": "practical", "score": 0.9, "source": "user"}, {"trait": "romantic", "score": 0.59, "source": "user"},
            {"trait": "luxury", "score": 0.6, "source": "quiz"}, {"trait": "technology", "score": 0.8, "source": "memory"},
            {"trait": "made-up", "score": 1, "source": "user"}])).summary
        self.assertEqual([(t.name, t.source, t.used_as) for t in s.traits],
                         [("practical", "user", "practical"), ("luxury", "quiz", "premium"), ("technology", "memory", None)])

    def test_memory_off_means_only_relationship_and_traits(self):
        for mem, text in ((dict(consent=False, recipient_enabled=False, used=False), "off"),
                          (dict(consent=True, recipient_enabled=False, used=False), "switched off for Mum")):
            with self.subTest(text):
                s = P.prepare(raw_profile(memories=[], memory=mem)).summary
                self.assertFalse(s.memory.used)
                self.assertIn(text, s.memory_note)
                self.assertEqual((s.interests, s.exclusions), ([], []))
                self.assertEqual(s.styles, ["practical"])
        self.assertIn("no usable likes", P.prepare(raw_profile(memories=[])).summary.memory_note)

    def test_apply_then_remove_restores_the_brief_and_never_touches_what_the_person_typed(self):
        ctx = P.prepare(raw_profile())
        mine = Requirement(relationship="sister", occasion="birthday", budget_max=2000, interests=["gardening", "chess"],
                           excluded_categories=["jewellery"], gift_style=["handmade"])
        applied = P.apply_to_requirement(mine, ctx)
        self.assertEqual(applied.relationship, "mother")
        self.assertEqual(applied.interests, ["gardening", "chess", "reading"])  # "gardening" was theirs already: not added, not removed later
        self.assertEqual(ctx.added["interests"], ["reading"])
        self.assertEqual((applied.occasion, applied.budget_max), ("birthday", 2000))  # the current task is untouched
        back = P.remove_from_requirement(applied, ctx)
        self.assertEqual(back.model_dump(), mine.model_dump())

    def test_applying_twice_adds_nothing_new_and_caps_are_respected(self):
        ctx = P.prepare(raw_profile())
        once = P.apply_to_requirement(Requirement(), ctx)
        self.assertEqual(P.apply_to_requirement(once, ctx).model_dump(), once.model_dump())
        crowded = Requirement(interests=[f"hobby{i}" for i in range(12)])
        self.assertEqual(len(P.apply_to_requirement(crowded, P.prepare(raw_profile())).interests), 12)  # the Requirement's own cap

    def test_reasons_never_call_something_saved_that_the_person_did_not_save(self):
        quiz = P.prepare(raw_profile(traits=[{"trait": "practical", "score": 0.9, "source": "quiz"}]))
        memory = P.prepare(raw_profile(traits=[{"trait": "practical", "score": 0.9, "source": "memory"}]))
        user = P.prepare(raw_profile())
        self.assertIn("saved practical preference", user.style_reason("practical"))
        self.assertNotIn("saved", quiz.style_reason("practical"))
        self.assertIn("quiz", quiz.style_reason("practical"))
        self.assertNotIn("saved practical", memory.style_reason("practical"))
        self.assertIn("inferred", memory.style_reason("practical"))
        self.assertIsNone(user.style_reason("romantic"))  # not from this profile
        self.assertIsNone(user.trait_reason("creative"))


# =============================================================================================== through the conversation
class ConversationTests(unittest.TestCase):
    def setUp(self):
        self.store = ConversationStore()

    def svc(self, providers=None, **llm):
        return DiscoveryService(providers=providers if providers is not None else [Catalog()], **(llm or NO_LLM))

    def test_a_conversation_using_a_saved_profile_never_reaches_an_ai_model(self):
        """The model would be sent the current brief as context, and the brief now holds saved (and possibly consented-memory) details."""
        sent: list[str] = []

        def extract(message, requirement, cid):
            sent.append(requirement.model_dump_json())
            return None

        def plan(requirement, avoid, cid):
            sent.append(requirement.model_dump_json())
            return None

        svc, s = self.svc(**dict(llm_extract=extract, llm_plan=plan)), self.store.create()
        long_unparsed = "hmm so what would actually be a really thoughtful thing to pick out for somebody like that"
        svc.handle(s, message=long_unparsed)
        svc.handle(s, message="birthday gift for my friend under 2000, she likes painting")
        before = len(sent)
        self.assertGreater(before, 0)  # without a profile the model IS consulted: the assertions below are meaningful
        self.apply(svc, s, P.prepare(raw_profile()))
        svc.handle(s, message=long_unparsed)  # a message the deterministic parser cannot read: the model would be asked
        svc.handle(s, message="she wants something under 2500")  # and a search that would plan queries with the model
        svc.handle(s, action="alternatives")
        self.assertEqual(len(sent), before)  # not once while the profile is in use
        svc.handle(s, action="remove_profile")
        svc.handle(s, message=long_unparsed)
        self.assertGreater(len(sent), before)  # available again once the profile is gone...
        for payload in sent[before:]:
            for saved in ("gardening", "scents", "reading"):
                self.assertNotIn(saved, payload)  # ...and nothing the profile added is left in what is sent

    def apply(self, svc, state, ctx, uid="user-1"):
        return svc.handle(state, action="apply_profile", payload={"profile": ctx, "account_id": uid})

    def test_applying_prefills_the_brief_and_asks_for_the_occasion_not_inherits_it(self):
        svc, s = self.svc(), self.store.create()
        t = svc.handle(s, message="a gift for someone special")
        t = self.apply(svc, s, P.prepare(raw_profile()))
        r = t.requirement
        self.assertEqual((r.relationship, r.interests, r.excluded_categories, r.gift_style), ("mother", ["gardening", "reading"], ["scents"], ["practical"]))
        self.assertIsNone(r.occasion)
        self.assertIsNone(r.budget_max)
        self.assertEqual(t.question.field, "occasion")  # the current gifting task is asked about, never assumed
        self.assertIn("Mum's saved profile for this gifting conversation only", t.reply)
        self.assertEqual(t.profile.label, "Mum")
        self.assertEqual(s.account_id, "user-1")

    def test_current_occasion_and_budget_stay_editable(self):
        svc, s = self.svc(), self.store.create()
        self.apply(svc, s, P.prepare(raw_profile()))
        t = svc.handle(s, message="birthday gift under 2000")
        self.assertEqual((t.requirement.occasion, t.requirement.budget_max), ("birthday", 2000))
        self.assertTrue(t.searched)
        t = svc.handle(s, action="set_budget", payload={"max": 1200})
        self.assertEqual(t.requirement.budget_max, 1200)
        t = svc.handle(s, message="actually it's for her anniversary")
        self.assertEqual(t.requirement.occasion, "anniversary")
        self.assertEqual(t.requirement.excluded_categories, ["scents"])  # the saved exclusion keeps applying

    def test_dislikes_filter_real_products_and_generated_ideas(self):
        svc, s = self.svc(), self.store.create()
        base = svc.handle(self.store.create(), message="birthday gift for my mother under 3000, she likes gardening and reading")
        base_titles = " | ".join(r.product.title for r in base.recommendations).lower()
        self.assertTrue(any(w in base_titles for w in ("scented", "perfume", "aromatherapy", "incense")))  # the fixture really has them
        self.apply(svc, s, P.prepare(raw_profile()))
        t = svc.handle(s, message="birthday gift under 3000")
        self.assertTrue(t.recommendations)
        for r in t.recommendations:
            self.assertFalse(term_excluded(r.product.title, ["scents"]), r.product.title)
        for i in t.ideas:
            self.assertFalse(term_excluded(i.title, ["scents"]), i.title)

    def test_dislikes_remove_scented_ideas_that_would_otherwise_appear(self):
        base = suggest_ideas(Requirement(interests=["wellness", "spirituality"]), limit=12)
        self.assertTrue(any(term_excluded(i.title, ["scents"]) for i in base))  # without the profile they do appear
        svc, s = self.svc(), self.store.create()
        self.apply(svc, s, P.prepare(raw_profile(memories=[{"kind": "likes", "text": "wellness, spirituality"}, {"kind": "dislikes", "text": "Strong fragrances"}])))
        t = svc.handle(s, message="birthday gift under 3000")
        self.assertTrue(t.ideas)
        self.assertFalse(any(term_excluded(i.title, ["scents"]) for i in t.ideas))
        self.assertFalse(any(term_excluded(i.title, ["scents"]) for i in suggest_ideas(s.requirement, limit=12)))

    def test_saved_interests_and_styles_shape_ideas_and_explanations_truthfully(self):
        svc, s = self.svc(), self.store.create()
        self.apply(svc, s, P.prepare(raw_profile()))
        t = svc.handle(s, message="birthday gift under 3000")
        idea_reasons = " ".join(r for i in t.ideas for r in i.reasons)
        self.assertIn("Mum's saved interest in gardening", idea_reasons)
        self.assertIn("Mum's saved practical preference", idea_reasons.replace("Fits ", "Fits ") + " " + " ".join(x for r in t.recommendations for x in r.reasons))
        product_reasons = " ".join(x for r in t.recommendations for x in r.reasons)
        self.assertIn("Mum's saved interest in gardening", product_reasons)
        # something the person typed themselves is NOT called saved
        t = svc.handle(s, message="she also likes chess")
        mixed = " ".join(r for i in t.ideas for r in i.reasons)
        self.assertIn("interest in chess", mixed)
        self.assertNotIn("saved interest in chess", mixed)

    def test_a_trait_recorded_by_a_quiz_is_never_called_saved_in_ideas_or_products(self):
        svc, s = self.svc(), self.store.create()
        self.apply(svc, s, P.prepare(raw_profile(traits=[{"trait": "practical", "score": 0.9, "source": "quiz"}], memories=[])))
        t = svc.handle(s, message="birthday gift under 3000")
        text = " ".join(r for i in t.ideas for r in i.reasons) + " " + " ".join(x for r in t.recommendations for x in r.reasons)
        self.assertIn("quiz", text)
        self.assertNotIn("saved practical", text)

    def test_switching_recipients_replaces_the_old_ones_preferences_and_keeps_the_persons_own(self):
        svc, s = self.svc(), self.store.create()
        svc.handle(s, message="gift for family, she likes chess")
        self.apply(svc, s, P.prepare(raw_profile()))
        dad = P.prepare(raw_profile(id="rid9999999", name="Dad", relationship="Father",
                                    traits=[{"trait": "minimalist", "score": 0.8, "source": "user"}],
                                    memories=[{"kind": "likes", "text": "cricket"}, {"kind": "dislikes", "text": "jewellery"}]))
        t = self.apply(svc, s, dad)
        r = t.requirement
        self.assertEqual(r.relationship, "father")
        self.assertEqual(r.interests, ["chess", "cricket"])  # Mum's gardening/reading are gone; the person's own chess stays
        self.assertEqual(r.excluded_categories, ["jewellery"])  # Mum's "scents" is gone
        self.assertEqual((r.gift_style, r.personality), (["minimalist"], ["Minimalist"]))
        self.assertEqual((t.profile.label, s.profile.recipient_id), ("Dad", "rid9999999"))
        self.assertNotIn("Mum", json.dumps(t.model_dump(mode="json")).replace("Mum's saved profile", ""))

    def test_removing_the_profile_keeps_discovery_working_and_frees_the_conversation(self):
        svc, s = self.svc(), self.store.create(owner="anon")
        svc.handle(s, message="gift for family, she likes chess")
        self.apply(svc, s, P.prepare(raw_profile()))
        t = svc.handle(s, action="remove_profile")
        self.assertIsNone(t.profile)
        self.assertIsNone(s.profile)
        self.assertIsNone(s.account_id)  # anonymous-session-only again
        self.assertEqual(t.requirement.interests, ["chess"])
        self.assertEqual(t.requirement.excluded_categories, [])
        self.assertIn("taken", t.reply)
        again = svc.handle(s, message="birthday gift under 2000")  # discovery carries on, manually
        self.assertTrue(again.searched)
        self.assertIsNone(again.profile)
        self.assertEqual(svc.handle(s, action="remove_profile").reply, "No saved profile is selected for this conversation.")

    def test_start_over_forgets_the_profile(self):
        svc, s = self.svc(), self.store.create()
        self.apply(svc, s, P.prepare(raw_profile()))
        t = svc.handle(s, action="reset")
        self.assertIsNone(t.profile)
        self.assertEqual((s.profile, s.account_id), (None, None))
        self.assertEqual(t.requirement.interests, [])

    def test_a_chip_the_person_removes_is_reported_as_dropped_not_still_in_force(self):
        svc, s = self.svc(), self.store.create()
        self.apply(svc, s, P.prepare(raw_profile()))
        t = svc.handle(s, action="set_requirement", payload={"excluded_categories": []})
        self.assertEqual(t.requirement.excluded_categories, [])
        self.assertIn("exclusion: scents", t.profile.dropped)
        self.assertEqual(t.profile.exclusions[0].excluded_as, "scents")  # what was SAVED is still shown, flagged as dropped

    def test_manual_discovery_without_a_profile_is_unchanged(self):
        svc, s = self.svc(), self.store.create()
        t = svc.handle(s, message="birthday gift for my sister under 3000, she likes painting")
        self.assertIsNone(t.profile)
        self.assertIsNone(s.account_id)
        self.assertTrue(t.searched)

    def test_dismissed_ideas_stay_dismissed_in_a_profile_conversation(self):
        svc, s = self.svc(), self.store.create()
        self.apply(svc, s, P.prepare(raw_profile()))
        t = svc.handle(s, message="birthday gift under 3000")
        victim = t.ideas[0]
        d = svc.handle(s, action="dismiss_idea", payload={"idea_id": victim.id})
        self.assertNotIn(victim.id, [i.id for i in d.ideas])
        self.assertEqual(d.profile.label, "Mum")
        self.assertNotIn(victim.id, [i.id for i in svc.handle(s, action="alternatives").ideas])


# =============================================================================================== accounts + hooks (service level)
class AccountsBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        generous = {"GIFTBRO_ENV": "development", "GIFTBRO_SESSION_SECRET": SECRET, "GIFTBRO_LIMIT_IP_PER_MIN": "5000",
                    "GIFTBRO_LIMIT_SESSION_PER_MIN": "5000", "GIFTBRO_LIMIT_NEW_SESSIONS_PER_MIN": "5000", "GIFTBRO_LIMIT_SESSION_NEW_CONVERSATIONS": "5000"}
        ratelimit.configure(generous)
        self.addCleanup(lambda: ratelimit.configure())
        self.dbpath = Path(self.tmp.name) / "acc.db"
        self.acc = accounts.configure({"GIFTBRO_ACCOUNTS_DB": str(self.dbpath), "GIFTBRO_REGISTER_PER_HOUR": "1000",
                                       "GIFTBRO_LEGACY_DB": str(Path(self.tmp.name) / "none.db")}, secret=SECRET)

    def user(self, email="mum.owner@example.com"):
        r = self.acc.register(email, PW, "Owner", "10.0.0.1", "pytest")
        return {"id": r["user"]["id"], "token": r["session_token"], "csrf": r["csrf_token"], "email": email}

    def recipient(self, uid, name="Mum", relationship="Mother", traits=None, memory=True, memories=None, **extra):
        if memory:
            self.acc.set_consent(uid, "memory", True)
        rec = self.acc.create_recipient(uid, {"name": name, "relationship": relationship, "memory_enabled": memory,
                                              "traits": traits if traits is not None else {"practical": 0.9}, **extra})
        for kind, text in (memories if memories is not None else [("likes", "gardening, reading"), ("dislikes", "Strong fragrances")]):
            if memory:
                self.acc.add_memory(uid, rec["id"], kind, text)
        return rec

    def sql(self, sql, *args):
        c = sqlite3.connect(str(self.dbpath))
        try:
            cur = c.execute(sql, args)
            c.commit()
            return cur.fetchall()
        finally:
            c.close()


class DiscoveryProfileTests(AccountsBase):
    def test_only_a_fixed_small_set_of_fields_ever_leaves_the_account_system(self):
        u = self.user()
        rec = self.recipient(u["id"], birthday_month_day="03-14", age_band="senior")
        self.acc.add_memory(u["id"], rec["id"], "note", f"{MARKER} private note")
        got = self.acc.discovery_profile(u["id"], rec["id"])
        self.assertEqual(set(got), {"id", "name", "relationship", "traits", "memories", "memory"})
        blob = json.dumps(got)
        for forbidden in (u["email"], "03-14", "senior", MARKER, "created_at", "updated_at", u["id"], "password"):
            self.assertNotIn(forbidden, blob)
        self.assertEqual({m["kind"] for m in got["memories"]}, {"likes", "dislikes"})

    def test_someone_elses_recipient_is_not_found_exactly_like_a_missing_one(self):
        a, b = self.user("a@example.com"), self.user("b@example.com")
        rec = self.recipient(b["id"])
        with self.assertRaises(accounts.AccountError) as other:
            self.acc.discovery_profile(a["id"], rec["id"])
        with self.assertRaises(accounts.AccountError) as missing:
            self.acc.discovery_profile(a["id"], "doesnotexist")
        self.assertEqual((other.exception.status, other.exception.code, other.exception.detail),
                         (missing.exception.status, missing.exception.code, missing.exception.detail))
        self.assertEqual(other.exception.status, 404)

    def test_memory_needs_both_consents_checked_on_every_read(self):
        u = self.user()
        rec = self.recipient(u["id"])
        self.assertTrue(self.acc.discovery_profile(u["id"], rec["id"])["memory"]["used"])
        # recipient switch off (the service also erases the memories) ...
        self.acc.update_recipient(u["id"], rec["id"], {"memory_enabled": False})
        off = self.acc.discovery_profile(u["id"], rec["id"])
        self.assertEqual((off["memories"], off["memory"]["used"]), ([], False))
        # ... and a memory row that exists in the file while a consent is off is STILL not returned (the gate is independent of cleanup)
        self.acc.update_recipient(u["id"], rec["id"], {"memory_enabled": True})
        self.sql("INSERT INTO recipient_memories(id, recipient_id, user_id, kind, text, created_at, updated_at) VALUES ('m1', ?, ?, 'likes', ?, 'x', 'x')",
                 rec["id"], u["id"], f"{MARKER} injected")
        self.assertIn(MARKER, json.dumps(self.acc.discovery_profile(u["id"], rec["id"])))
        self.sql("UPDATE consents SET granted = 0 WHERE user_id = ? AND kind = 'memory'", u["id"])
        gated = self.acc.discovery_profile(u["id"], rec["id"])
        self.assertEqual((gated["memories"], gated["memory"]), ([], {"consent": False, "recipient_enabled": True, "used": False}))
        self.assertNotIn(MARKER, json.dumps(gated))

    def test_using_a_profile_is_audited_as_an_action_never_as_content(self):
        u = self.user()
        rec = self.recipient(u["id"])
        self.acc.discovery_profile(u["id"], rec["id"])  # a preview records nothing
        self.assertEqual(self.sql("SELECT COUNT(*) FROM audit_log WHERE action = 'recipient_used_in_discovery'")[0][0], 0)
        self.acc.discovery_profile(u["id"], rec["id"], record_use=True)
        rows = self.sql("SELECT action, object_type, object_id, meta FROM audit_log WHERE action = 'recipient_used_in_discovery'")
        self.assertEqual(rows, [("recipient_used_in_discovery", "recipient", rec["id"], None)])

    def test_erasure_hooks_fire_for_each_event_and_a_failing_handler_breaks_nothing(self):
        seen = []

        def handler(uid, rid, memory_only, owner):
            seen.append((uid, rid, memory_only, owner))

        def broken(*a):
            raise RuntimeError("boom")

        account_hooks.register(broken)
        account_hooks.register(handler)
        self.addCleanup(lambda: account_hooks._handlers.remove(handler))
        self.addCleanup(lambda: account_hooks._handlers.remove(broken))
        u = self.user()
        rec = self.recipient(u["id"])
        self.acc.update_recipient(u["id"], rec["id"], {"name": "Mum II"})
        self.assertEqual(seen, [])  # renaming forgets nothing
        with self.assertLogs("giftbro.accounts", level="ERROR") as logged:  # the broken handler's failure is logged, without any user data
            self.acc.update_recipient(u["id"], rec["id"], {"memory_enabled": False})
            self.acc.set_consent(u["id"], "memory", False)
            self.acc.delete_recipient(u["id"], rec["id"])
            self.acc.delete_account(u["id"], PW, "10.0.0.1")
        self.assertEqual(len(logged.records), 4)
        self.assertTrue(all(r.getMessage() == "erasure handler failed" for r in logged.records))
        self.assertEqual(seen, [(u["id"], rec["id"], True, None), (u["id"], None, True, None), (u["id"], rec["id"], False, None), (u["id"], None, False, None)])


# =============================================================================================== over HTTP
class HttpBase(AccountsBase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient

        import api
        from discovery import api_routes
        cls.api, cls.routes, cls.TestClient = api, api_routes, TestClient
        cls.orig_service = api_routes.service
        cls.KEY = os.environ["GIFTBRO_API_KEYS"].split(",")[0]

    @classmethod
    def tearDownClass(cls):
        cls.routes.service = cls.orig_service

    def setUp(self):
        super().setUp()
        self.api.limiter.reset()
        self.catalog = Catalog()
        self.routes.service = DiscoveryService(providers=[self.catalog], **NO_LLM)
        self.c = self.TestClient(self.api.app)

    def H(self, anon=A_SID, user=None, csrf=True, key=True):
        from ratelimit.identity import SESSION_HEADER, sign_session
        h = {}
        if key:
            h["X-API-Key"] = self.KEY
        if anon:
            h[SESSION_HEADER] = sign_session(ratelimit.get_config().session_secret, anon)
        if user:
            h["X-GiftBro-Auth"] = user["token"]
            if csrf:
                h["X-CSRF-Token"] = user["csrf"] if csrf is True else csrf
        return h

    def start(self, anon=A_SID, message=None, user=None):
        r = self.c.post("/discover/conversations", json={"message": message} if message else {}, headers=self.H(anon, user))
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def preview(self, rid, **kw):
        return self.c.post("/discover/profile/preview", json={"recipient_id": rid}, headers=self.H(**kw))

    def use(self, cid, rid, **kw):
        return self.c.post(f"/discover/conversations/{cid}/profile", json={"recipient_id": rid}, headers=self.H(**kw))

    def resume(self, cid, **kw):
        return self.c.get(f"/discover/conversations/{cid}", headers=self.H(**kw))

    def state(self, cid):
        return self.routes.store.get(cid, touch=False)

    def mum_conversation(self, user=None):
        user = user or self.user()
        rec = self.recipient(user["id"])
        cid = self.start(user=user)["conversation_id"]
        out = self.use(cid, rec["id"], user=user)
        self.assertEqual(out.status_code, 200, out.text)
        return user, rec, cid, out.json()


class SecurityTests(HttpBase):
    def test_signed_out_callers_cannot_preview_or_apply(self):
        u = self.user()
        rec = self.recipient(u["id"])
        cid = self.start()["conversation_id"]
        for label, r in {
            "preview, no login": self.preview(rec["id"]),
            "preview, bad token": self.preview(rec["id"], user={"token": "not-a-session", "csrf": "x"}),
            "apply, no login": self.use(cid, rec["id"]),
            "apply, bad token": self.use(cid, rec["id"], user={"token": "not-a-session", "csrf": "x"}),
            "remove, no login": self.c.delete(f"/discover/conversations/{cid}/profile", headers=self.H()),
        }.items():
            with self.subTest(label):
                self.assertEqual(r.status_code, 401)
                self.assertEqual(r.json()["code"], "unauthenticated")
                self.assertNotIn("Mum", r.text)
        self.assertIsNone(self.state(cid).profile)

    def test_the_api_key_is_still_required(self):
        u = self.user()
        rec = self.recipient(u["id"])
        self.assertEqual(self.preview(rec["id"], user=u, key=False).status_code, 401)

    def test_applying_or_removing_needs_the_csrf_token_but_previewing_does_not_change_anything(self):
        u = self.user()
        rec = self.recipient(u["id"])
        cid = self.start(user=u)["conversation_id"]
        for csrf in (False, "wrong-token"):
            r = self.use(cid, rec["id"], user=u, csrf=csrf)
            self.assertEqual((r.status_code, r.json()["code"]), (403, "csrf_failed"))
        self.assertIsNone(self.state(cid).profile)
        self.assertEqual(self.preview(rec["id"], user=u, csrf=False).status_code, 200)  # read-only
        self.assertEqual(self.use(cid, rec["id"], user=u).status_code, 200)
        r = self.c.delete(f"/discover/conversations/{cid}/profile", headers=self.H(user=u, csrf=False))
        self.assertEqual(r.status_code, 403)
        self.assertIsNotNone(self.state(cid).profile)

    def test_user_a_cannot_see_or_use_user_bs_recipient(self):
        a, b = self.user("a@example.com"), self.user("b@example.com")
        rec_b = self.recipient(b["id"], name="Bs Mum")
        cid = self.start(user=a)["conversation_id"]
        missing = self.preview("doesnotexist", user=a)
        for label, r in {"preview": self.preview(rec_b["id"], user=a), "apply": self.use(cid, rec_b["id"], user=a)}.items():
            with self.subTest(label):
                self.assertEqual(r.status_code, 404)
                self.assertEqual(r.json(), missing.json())  # indistinguishable from a recipient that does not exist
                self.assertNotIn("Bs Mum", r.text)
        s = self.state(cid)
        self.assertEqual((s.profile, s.account_id), (None, None))
        self.assertEqual(self.sql("SELECT COUNT(*) FROM audit_log WHERE action = 'recipient_used_in_discovery'")[0][0], 0)

    def test_a_client_supplied_account_or_user_id_is_never_trusted(self):
        a, b = self.user("a@example.com"), self.user("b@example.com")
        rec_b = self.recipient(b["id"])
        cid = self.start(user=a)["conversation_id"]
        for body in ({"recipient_id": rec_b["id"], "user_id": b["id"]}, {"recipient_id": rec_b["id"], "account_id": b["id"]},
                     {"recipient_id": rec_b["id"], "user": {"id": b["id"]}}):
            r = self.c.post(f"/discover/conversations/{cid}/profile", json=body, headers=self.H(user=a))
            self.assertEqual(r.status_code, 422, body)  # unknown fields are refused outright
        h = self.H(user=a)
        h["X-GiftBro-User"] = b["id"]
        h["X-User-Id"] = b["id"]
        r = self.c.post(f"/discover/conversations/{cid}/profile?user_id={b['id']}", json={"recipient_id": rec_b["id"]}, headers=h)
        self.assertEqual(r.status_code, 404)  # still judged as account A, who does not own it
        # and when it IS A's own recipient, the conversation is bound to A (from the verified login), whatever else is claimed
        rec_a = self.recipient(a["id"], name="As Mum")
        self.assertEqual(self.c.post(f"/discover/conversations/{cid}/profile?user_id={b['id']}", json={"recipient_id": rec_a["id"]}, headers=h).status_code, 200)
        self.assertEqual(self.state(cid).account_id, a["id"])

    def test_a_malformed_recipient_id_is_rejected_before_any_lookup(self):
        u = self.user()
        for bad in ("", "x" * 65, "a b", "a;b", "../x", "a.b"):
            self.assertEqual(self.preview(bad, user=u).status_code, 422, bad)

    def test_only_the_session_that_owns_the_conversation_can_apply_a_profile_to_it(self):
        u = self.user()
        rec = self.recipient(u["id"])
        cid = self.start(anon=A_SID)["conversation_id"]
        r = self.use(cid, rec["id"], user=u, anon=B_SID)  # signed in as the right account, but from another browser session
        self.assertEqual(r.status_code, 404)
        self.assertIsNone(self.state(cid).profile)

    def test_a_profile_conversation_belongs_to_its_account_and_its_browser_session(self):
        user, rec, cid, applied = self.mum_conversation()
        other = self.user("other@example.com")
        state = self.state(cid)
        state.updated_at -= 600
        stamp, messages = state.updated_at, len(state.messages)
        missing = self.resume("m" * 43).json()
        attempts = {
            "no login": dict(),
            "another account": dict(user=other),
            "another account's csrf": dict(user=other, csrf=True),
            "other browser, right account": dict(anon=B_SID, user=user),
            "other browser, no login": dict(anon=B_SID),
        }
        for label, kw in attempts.items():
            with self.subTest(label):
                r = self.resume(cid, **kw)
                self.assertEqual(r.status_code, 404)
                self.assertEqual(r.json(), missing)
                self.assertNotIn("Mum", r.text)
                self.assertNotIn("gardening", r.text)
                calls = {"message": lambda: self.c.post(f"/discover/conversations/{cid}/messages", json={"message": "hello there"}, headers=self.H(**kw)),
                         "action": lambda: self.c.post(f"/discover/conversations/{cid}/actions", json={"action": "alternatives"}, headers=self.H(**kw)),
                         "patch": lambda: self.c.patch(f"/discover/conversations/{cid}/requirement", json={"budget_max": 900}, headers=self.H(**kw)),
                         "delete": lambda: self.c.delete(f"/discover/conversations/{cid}", headers=self.H(**kw)),
                         "apply": lambda: self.use(cid, rec["id"], **kw)}
                for name, call in calls.items():
                    # Everything is "not found". The one exception is choosing a profile with no login at all: that needs an account
                    # first, so it is refused as unauthenticated before the conversation is even looked up.
                    self.assertEqual(call().status_code, 401 if (name == "apply" and "user" not in kw) else 404, f"{label}: {name}")
        self.assertEqual(state.updated_at, stamp)  # none of that kept the conversation alive
        self.assertEqual(len(state.messages), messages)
        self.assertEqual(state.requirement.budget_max, None)
        self.assertIsNotNone(self.state(cid))  # and nobody's DELETE removed it
        ok = self.resume(cid, user=user)  # the owner, from the owning browser, is fine
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json()["turn"]["profile"]["label"], "Mum")

    def test_after_the_account_signs_out_or_loses_its_session_the_conversation_is_unreachable(self):
        user, rec, cid, _ = self.mum_conversation()
        # sign out THIS browser: the conversation is erased outright
        r = self.c.post("/auth/logout", headers=self.H(user=user))
        self.assertEqual(r.status_code, 204)
        self.assertIsNone(self.routes.store.get(cid, touch=False))
        self.assertEqual(self.resume(cid, user=user).status_code, 404)
        # a session that is revoked some other way (password change elsewhere, expiry) locks the conversation too
        user2, rec2, cid2, _ = self.mum_conversation(self.user("second@example.com"))
        self.sql("DELETE FROM sessions WHERE user_id = ?", user2["id"])
        self.assertEqual(self.resume(cid2, user=user2).status_code, 404)
        self.assertEqual(self.resume(cid2).status_code, 404)

    def test_signing_out_forgets_only_this_browsers_conversations(self):
        user, rec, cid_here, _ = self.mum_conversation()
        there = self.start(anon=B_SID, user=user)["conversation_id"]
        self.assertEqual(self.use(there, rec["id"], user=user, anon=B_SID).status_code, 200)  # the same account on another device
        anonymous = self.start(anon=A_SID)["conversation_id"]
        self.assertEqual(self.c.post("/auth/logout", headers=self.H(user=user)).status_code, 204)
        self.assertIsNone(self.routes.store.get(cid_here, touch=False))
        self.assertIsNotNone(self.routes.store.get(there, touch=False))  # the other device is not disturbed
        self.assertEqual(self.resume(anonymous).status_code, 200)  # nor an ordinary anonymous conversation

    def test_changing_accounts_in_one_browser_cannot_expose_the_previous_accounts_conversation(self):
        a, rec_a, cid, _ = self.mum_conversation()
        b = self.user("b@example.com")
        self.recipient(b["id"], name="Bs Dad")
        # B signs in on the same browser session WITHOUT A having signed out (A's conversation is still in memory)
        r = self.resume(cid, user=b)
        self.assertEqual(r.status_code, 404)
        self.assertNotIn("Mum", r.text)
        self.assertEqual(self.c.post(f"/discover/conversations/{cid}/messages", json={"message": "who is this for"}, headers=self.H(user=b)).status_code, 404)
        # B starts their own conversation and it is B's alone
        cid_b = self.start(user=b)["conversation_id"]
        self.assertEqual(self.resume(cid_b, user=a).status_code, 200)  # unbound (anonymous) conversations are not account-restricted
        self.assertEqual(self.use(cid_b, self.recipient(b["id"], name="Bs Mum")["id"], user=b).status_code, 200)
        self.assertEqual(self.resume(cid_b, user=a).status_code, 404)  # ...until a profile is applied: then only B

    def test_profile_data_never_reaches_an_anonymous_or_public_endpoint(self):
        user, rec, cid, applied = self.mum_conversation()
        anon_start = self.start(anon=C_SID)
        public = [self.c.get("/discover/providers", headers=self.H(anon=C_SID)).text, json.dumps(anon_start),
                  self.resume(anon_start["conversation_id"], anon=C_SID).text,
                  self.c.get("/health").text, self.c.get("/").text]
        self.assertIsNone(anon_start["profile"])
        for text in public:
            for word in ("Mum", "gardening", "scents", "Strong fragrances", user["email"], user["id"], rec["id"]):
                self.assertNotIn(word, text)
        # without the API key nothing about the conversation is reachable at all
        self.assertEqual(self.c.get(f"/discover/conversations/{cid}").status_code, 401)

    def test_a_signed_in_person_who_never_picks_a_profile_gets_the_ordinary_anonymous_experience(self):
        u = self.user()
        self.recipient(u["id"])
        body = self.start(user=u, message="birthday gift for my sister under 3000, she likes painting")
        self.assertIsNone(body["profile"])
        s = self.state(body["conversation_id"])
        self.assertEqual((s.account_id, s.profile), (None, None))  # a login alone does NOT bind a conversation or read any recipient
        self.assertEqual(self.resume(body["conversation_id"]).status_code, 200)  # reachable without the login
        self.assertEqual(self.sql("SELECT COUNT(*) FROM audit_log WHERE action = 'recipient_used_in_discovery'")[0][0], 0)


class ErasureTests(HttpBase):
    def test_withdrawing_the_memory_consent_forgets_conversations_that_used_memory_only(self):
        u = self.user()
        with_memory = self.recipient(u["id"], name="Mum")
        cid_mem = self.start(user=u)["conversation_id"]
        self.assertEqual(self.use(cid_mem, with_memory["id"], user=u).status_code, 200)
        no_mem = self.acc.create_recipient(u["id"], {"name": "Dad", "relationship": "Father", "memory_enabled": False, "traits": {"creative": 0.9}})
        cid_plain = self.start(user=u)["conversation_id"]
        self.assertEqual(self.use(cid_plain, no_mem["id"], user=u).status_code, 200)
        self.acc.set_consent(u["id"], "memory", False)
        self.assertIsNone(self.routes.store.get(cid_mem, touch=False))
        self.assertIsNotNone(self.routes.store.get(cid_plain, touch=False))  # it never used memory

    def test_switching_a_recipients_memory_off_forgets_only_that_recipients_memory_conversations(self):
        u = self.user()
        mum, dad = self.recipient(u["id"], name="Mum"), self.recipient(u["id"], name="Dad", memories=[("likes", "cricket")])
        cm, cd = self.start(user=u)["conversation_id"], self.start(user=u)["conversation_id"]
        self.use(cm, mum["id"], user=u)
        self.use(cd, dad["id"], user=u)
        self.acc.update_recipient(u["id"], mum["id"], {"memory_enabled": False})
        self.assertIsNone(self.routes.store.get(cm, touch=False))
        self.assertIsNotNone(self.routes.store.get(cd, touch=False))

    def test_deleting_a_recipient_or_the_account_forgets_the_conversations_built_from_them(self):
        u = self.user()
        mum, dad = self.recipient(u["id"], name="Mum"), self.recipient(u["id"], name="Dad", memories=[("likes", "cricket")])
        cm, cd = self.start(user=u)["conversation_id"], self.start(user=u)["conversation_id"]
        self.use(cm, mum["id"], user=u)
        self.use(cd, dad["id"], user=u)
        self.acc.delete_recipient(u["id"], mum["id"])
        self.assertIsNone(self.routes.store.get(cm, touch=False))
        self.assertIsNotNone(self.routes.store.get(cd, touch=False))
        self.acc.delete_account(u["id"], PW, "10.0.0.1")
        self.assertIsNone(self.routes.store.get(cd, touch=False))

    def test_memory_is_not_consumed_without_the_existing_consent(self):
        u = self.user()
        self.acc.set_consent(u["id"], "memory", True)
        rec = self.acc.create_recipient(u["id"], {"name": "Mum", "relationship": "Mother", "memory_enabled": True, "traits": {"practical": 0.9}})
        self.acc.add_memory(u["id"], rec["id"], "likes", "gardening")
        self.acc.add_memory(u["id"], rec["id"], "dislikes", "Strong fragrances")
        self.sql("UPDATE consents SET granted = 0 WHERE user_id = ? AND kind = 'memory'", u["id"])  # consent off, rows still in the file
        p = self.preview(rec["id"], user=u).json()["profile"]
        self.assertEqual((p["interests"], p["exclusions"], p["memory"]["used"]), ([], [], False))
        self.assertEqual(p["styles"], ["practical"])  # the saved trait is not memory, so it is still available
        self.assertIn("off", p["memory_note"])
        cid = self.start(user=u)["conversation_id"]
        out = self.use(cid, rec["id"], user=u).json()
        self.assertEqual((out["requirement"]["interests"], out["requirement"]["excluded_categories"]), ([], []))
        self.assertNotIn("gardening", json.dumps(out))
        self.assertNotIn("fragrance", json.dumps(out).lower())


class FlowTests(HttpBase):
    def test_preview_shows_what_would_be_used_and_changes_nothing(self):
        u = self.user()
        rec = self.recipient(u["id"], birthday_month_day="03-14", age_band="senior")
        self.acc.add_memory(u["id"], rec["id"], "note", f"{MARKER} private note")
        cid = self.start(user=u)["conversation_id"]
        before = self.state(cid).requirement.model_dump()
        r = self.preview(rec["id"], user=u)
        self.assertEqual(r.status_code, 200, r.text)
        p = r.json()["profile"]
        self.assertEqual((p["label"], p["relationship"], p["interests"]), ("Mum", "mother", ["gardening", "reading"]))
        self.assertEqual(p["exclusions"], [{"saved_text": "Strong fragrances", "kind": "dislike", "excluded_as": "scents"}])
        self.assertEqual(p["styles"], ["practical"])
        self.assertEqual(p["memory"], {"consent": True, "recipient_enabled": True, "used": True})
        for forbidden in (u["email"], "03-14", "senior", MARKER):
            self.assertNotIn(forbidden, r.text)
        self.assertEqual(self.state(cid).requirement.model_dump(), before)
        self.assertIsNone(self.state(cid).profile)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM audit_log WHERE action = 'recipient_used_in_discovery'")[0][0], 0)

    def test_choosing_a_recipient_prefills_the_brief_over_http(self):
        user, rec, cid, out = self.mum_conversation()
        self.assertEqual(out["conversation_id"], cid)
        r = out["requirement"]
        self.assertEqual((r["relationship"], r["interests"], r["excluded_categories"], r["occasion"], r["budget_max"]),
                         ("mother", ["gardening", "reading"], ["scents"], None, None))
        self.assertEqual(out["question"]["field"], "occasion")
        self.assertEqual(out["profile"]["label"], "Mum")
        self.assertEqual(self.state(cid).account_id, user["id"])
        self.assertEqual(self.sql("SELECT COUNT(*) FROM audit_log WHERE action = 'recipient_used_in_discovery'")[0][0], 1)

    def test_the_whole_conversation_runs_with_the_profile_and_dislikes_filter_real_products(self):
        user, rec, cid, _ = self.mum_conversation()
        said = self.c.post(f"/discover/conversations/{cid}/messages", json={"message": "birthday gift under 3000"}, headers=self.H(user=user)).json()
        self.assertTrue(said["recommendations"])
        self.assertTrue(said["ideas"])
        for p in said["recommendations"]:
            self.assertFalse(term_excluded(p["product"]["title"], ["scents"]), p["product"]["title"])
        for i in said["ideas"]:
            self.assertFalse(term_excluded(i["title"], ["scents"]), i["title"])
        self.assertEqual(said["profile"]["label"], "Mum")

    def test_removing_the_profile_over_http_returns_to_manual_discovery(self):
        user, rec, cid, _ = self.mum_conversation()
        out = self.c.delete(f"/discover/conversations/{cid}/profile", headers=self.H(user=user))
        self.assertEqual(out.status_code, 200, out.text)
        body = out.json()
        self.assertIsNone(body["profile"])
        self.assertEqual((body["requirement"]["interests"], body["requirement"]["excluded_categories"]), ([], []))
        self.assertEqual(self.resume(cid).status_code, 200)  # reachable without the login again
        self.assertEqual(self.c.post(f"/discover/conversations/{cid}/messages", json={"message": "birthday gift under 2000, she likes chess"}, headers=self.H()).status_code, 200)

    def test_switching_recipients_over_http(self):
        user, mum, cid, _ = self.mum_conversation()
        dad = self.acc.create_recipient(user["id"], {"name": "Dad", "relationship": "Father", "memory_enabled": True, "traits": {"minimalist": 0.8}})
        self.acc.add_memory(user["id"], dad["id"], "likes", "cricket")
        out = self.use(cid, dad["id"], user=user).json()
        self.assertEqual((out["profile"]["label"], out["requirement"]["interests"], out["requirement"]["excluded_categories"]), ("Dad", ["cricket"], []))
        self.assertEqual(self.state(cid).profile.recipient_id, dad["id"])

    def test_resume_works_for_a_profile_conversation_inside_the_two_hours_and_is_read_only(self):
        user, rec, cid, _ = self.mum_conversation()
        last = self.c.post(f"/discover/conversations/{cid}/messages", json={"message": "birthday gift under 3000"}, headers=self.H(user=user)).json()
        state = self.state(cid)
        state.updated_at -= 3600
        stamp = state.updated_at
        got = self.resume(cid, user=user)
        self.assertEqual(got.status_code, 200)
        self.assertEqual(got.json()["turn"], last)  # exactly what the page last saw, profile summary and all
        self.assertEqual(got.json()["turn"]["profile"]["label"], "Mum")
        self.assertEqual(state.updated_at, stamp)  # resuming did not extend the two hours
        again = self.c.post(f"/discover/conversations/{cid}/messages", json={"message": "make it more unusual"}, headers=self.H(user=user))
        self.assertEqual(again.status_code, 200)
        self.assertEqual(again.json()["requirement"]["excluded_categories"], ["scents"])  # the same conversation carried on
        self.assertEqual(again.json()["requirement"]["novelty"], "unusual")
        state.updated_at -= self.routes.store.ttl + 5
        self.assertEqual(self.resume(cid, user=user).status_code, 404)  # the two-hour expiry is unchanged

    def test_the_responses_to_the_owner_carry_no_email_birthday_age_or_notes(self):
        u = self.user()
        rec = self.recipient(u["id"], birthday_month_day="03-14", age_band="senior")
        self.acc.add_memory(u["id"], rec["id"], "note", f"{MARKER} private note")
        cid = self.start(user=u)["conversation_id"]
        self.use(cid, rec["id"], user=u)
        said = self.c.post(f"/discover/conversations/{cid}/messages", json={"message": "birthday gift under 3000"}, headers=self.H(user=u)).text
        resumed = self.resume(cid, user=u).text
        for text in (said, resumed):
            for forbidden in (u["email"], "03-14", "senior", MARKER, u["id"], "password", "token_hash"):
                self.assertNotIn(forbidden, text)


class PrivacyTests(HttpBase):
    def test_no_profile_data_or_message_text_reaches_the_logs(self):
        records: list[str] = []

        class Capture(logging.Handler):
            def emit(self, record):
                records.append(record.getMessage() + " " + str(record.args))

        h, root = Capture(level=logging.DEBUG), logging.getLogger()
        old = root.level
        root.addHandler(h)
        root.setLevel(logging.DEBUG)
        try:
            u = self.user("log.owner@example.com")
            rec = self.recipient(u["id"], name="Zxqvname", memories=[("likes", f"{MARKER}-hobby"), ("dislikes", f"{MARKER}-dislike")])
            cid = self.start(user=u)["conversation_id"]
            self.preview(rec["id"], user=u)
            self.use(cid, rec["id"], user=u)
            self.c.post(f"/discover/conversations/{cid}/messages", json={"message": f"birthday gift under 3000 {MARKER}-said"}, headers=self.H(user=u))
            self.resume(cid, user=u)
            self.resume(cid, user=self.user("intruder@example.com"))  # a refused lookup
            self.c.post("/auth/logout", headers=self.H(user=u))  # erases the conversation
        finally:
            root.removeHandler(h)
            root.setLevel(old)
        joined = "\n".join(records)
        for secret in (MARKER, "Zxqvname", rec["id"], u["id"], "log.owner@example.com", u["token"], u["csrf"]):
            self.assertNotIn(secret, joined, secret)

    def test_the_erasure_log_line_holds_a_count_and_nothing_else(self):
        seen: list[str] = []

        class Capture(logging.Handler):
            def emit(self, record):
                seen.append(record.getMessage())

        h, log = Capture(level=logging.INFO), logging.getLogger("giftbro.discovery")
        log.addHandler(h)
        old = log.level
        log.setLevel(logging.INFO)
        try:
            user, rec, cid, _ = self.mum_conversation()
            self.routes.store.erase_for(user["id"])
        finally:
            log.removeHandler(h)
            log.setLevel(old)
        self.assertEqual(seen, ["forgot 1 profile-based conversation(s)"])


if __name__ == "__main__":
    unittest.main()
