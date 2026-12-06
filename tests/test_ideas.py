"""Tests for generated gift IDEAS (discovery/ideas.py) and their place in the conversation.

Ideas are suggestions generated from the brief. They are NOT products, so these tests check three things above all:
  1. an idea never carries price, stock, rating, brand or a product link, and is never mixed into real recommendations;
  2. the user's hard constraints (exclusions, budget sense) always apply;
  3. user text can never leak into an idea's title or link.
Nothing here calls a retailer, Gemini or any network. Retailer data in the mixed tests is the labelled development mock.
Run: python -m unittest discover -s tests -v
"""
import json
import os
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from urllib.parse import parse_qs, quote_plus, urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("GIFTBRO_API_KEYS", "test-key-0123456789abcdef")
os.environ.setdefault("GIFTBRO_SESSION_SECRET", "test-session-secret-0123456789abcdef-giftbro")

# The API tests below must never touch the real giftbro.db.
import database  # noqa: E402

_TMP = tempfile.TemporaryDirectory()
database.DB_FILE = Path(_TMP.name) / "ideas_test.db"
database.initialize_database()

from discovery import ideas as ideas_mod  # noqa: E402
from discovery.conversation import ConversationStore  # noqa: E402
from discovery.filters import expand_exclusions, term_excluded  # noqa: E402
from discovery.ideas import EXTRA_INTEREST, OCCASION_IDEAS, RELATIONSHIP_IDEAS, STYLE_IDEAS, suggest_ideas  # noqa: E402
from discovery.providers.base import RetailerProvider  # noqa: E402
from discovery.providers.dev_mock import make_dev_mocks  # noqa: E402
from discovery.schemas import Idea, Product, Requirement, TurnResult  # noqa: E402
from discovery.search_planner import EXPANSIONS  # noqa: E402
from discovery.service import DiscoveryService  # noqa: E402

NO_LLM = dict(llm_extract=lambda *a: None, llm_plan=lambda *a: None)
SEARCH_HOSTS = {"www.amazon.in", "www.flipkart.com", "www.google.com"}
GROUNDED = ("Matches ", "Fits the ", "Suits the ", "Chosen with your ", "An unusual pick", "Can be personalised",
            "Leans premium", "A general idea")
BRIEF = "birthday gift for my girlfriend under 3000, she likes painting and travelling"


class NotConnected(RetailerProvider):
    """A retailer with no credentials: the situation in which ideas matter most."""

    name, display_name = "amazon", "Amazon India"

    def is_configured(self):
        return False

    def search(self, query, *, max_price=None, min_price=None, limit=10):  # pragma: no cover - never called
        raise AssertionError("an unconfigured provider must never be searched")


def req(**kw) -> Requirement:
    return Requirement(**kw)


# --------------------------------------------------------------------------- the ideas themselves

class IdeaShapeTests(unittest.TestCase):
    def test_an_idea_carries_nothing_commercial(self):
        # "repeat" is the optional note that an idea resembles a gift the person recorded (None unless a signed-in recipient conversation has such history): nothing commercial
        self.assertEqual(set(Idea.model_fields), {"id", "title", "reasons", "search_links", "kind", "repeat"})
        ideas = suggest_ideas(req(relationship="girlfriend", occasion="birthday", interests=["painting"], budget_max=3000))
        self.assertTrue(ideas)
        blob = json.dumps([i.model_dump(mode="json") for i in ideas]).lower()
        for word in ("price", "offer", "availability", "in stock", "rating", "brand", "seller", "₹", "amount_minor"):
            self.assertNotIn(word, blob)
        self.assertTrue(all(i.kind == "idea" for i in ideas))

    def test_an_idea_is_a_different_type_from_a_product(self):
        self.assertFalse(issubclass(Idea, Product) or issubclass(Product, Idea))
        self.assertIn("ideas", TurnResult.model_fields)
        self.assertIn("recommendations", TurnResult.model_fields)
        self.assertFalse(set(Idea.model_fields) & {"offers", "comparison", "image_url", "identifiers", "is_mock"})

    def test_links_are_retailer_search_pages_for_the_idea_title(self):
        for idea in suggest_ideas(req(relationship="friend", interests=["gardening", "coffee"], occasion="birthday")):
            self.assertGreaterEqual(len(idea.search_links), 1)
            for link in idea.search_links:
                u = urlparse(link.url)
                self.assertEqual(u.scheme, "https")
                self.assertIn(u.hostname, SEARCH_HOSTS)
                self.assertEqual(link.kind, "search")
                self.assertTrue(link.label.startswith("Search on "))
                self.assertIn(idea.title.lower(), (parse_qs(u.query).get("k") or parse_qs(u.query).get("q"))[0])
                self.assertIn(quote_plus(idea.title.lower()), link.url)

    def test_every_idea_is_grounded_in_what_the_user_said(self):
        r = req(relationship="mother", occasion="diwali", interests=["gardening", "cooking"], gift_style=["handmade"],
                personality=["Practical"], budget_max=4000)
        ideas = suggest_ideas(r)
        self.assertTrue(ideas)
        for idea in ideas:
            self.assertTrue(1 <= len(idea.reasons) <= 3)
            for reason in idea.reasons:
                self.assertTrue(reason.startswith(GROUNDED), reason)
                if reason.startswith("Matches "):
                    self.assertTrue(any(i in reason for i in r.interests), reason)
        self.assertTrue(any("her interest in" in x for i in ideas for x in i.reasons))  # possessive follows the relationship

    def test_ids_are_stable_titles_unique_and_short(self):
        r = req(relationship="friend", interests=["music", "tech", "travel"], occasion="birthday")
        a, b = suggest_ideas(r), suggest_ideas(r)
        self.assertEqual([i.model_dump() for i in a], [i.model_dump() for i in b])  # deterministic
        self.assertEqual(len({i.id for i in a}), len(a))
        self.assertEqual(len({i.title.lower() for i in a}), len(a))
        self.assertTrue(all(len(i.title) <= 60 and len(i.id) == 12 for i in a))
        self.assertEqual(ideas_mod.idea_id("Yoga mat"), ideas_mod.idea_id(" yoga MAT "))

    def test_an_empty_brief_still_gets_honest_generic_ideas(self):
        ideas = suggest_ideas(req())
        self.assertTrue(ideas)
        self.assertTrue(all(i.reasons == ["A general idea while the brief is still short"] for i in ideas))

    def test_list_is_varied_not_one_interest_repeated(self):
        ideas = suggest_ideas(req(interests=["painting", "travel", "coffee"], relationship="friend", occasion="birthday"))
        for interest in ("painting", "travel", "coffee"):
            phrases = {p.lower() for p in EXPANSIONS[interest]}
            self.assertLessEqual(sum(1 for i in ideas if i.title.lower() in phrases), 2, interest)

    def test_the_limit_is_respected(self):
        r = req(interests=["painting", "travel", "coffee", "music"], relationship="friend", occasion="birthday", gift_style=["romantic"])
        self.assertEqual(len(suggest_ideas(r)), ideas_mod.MAX_IDEAS)
        self.assertEqual(len(suggest_ideas(r, limit=3)), 3)


class IdeaConstraintTests(unittest.TestCase):
    EXCLUSIONS = ["jewellery", "perfume", "clothing", "electronics", "candles", "books", "plants", "chocolate", "toys", "alcohol", "mugs"]

    def test_no_exclusion_can_ever_be_violated_anywhere_in_the_lexicon(self):
        """Property test over every interest, style, occasion and relationship the lexicon knows, for every exclusion."""
        interests = sorted(set(EXPANSIONS) | set(EXTRA_INTEREST))
        for term in self.EXCLUSIONS:
            banned = expand_exclusions([term])
            briefs = [req(interests=[i], excluded_categories=[term]) for i in interests]
            briefs += [req(gift_style=[s], excluded_categories=[term]) for s in STYLE_IDEAS]
            briefs += [req(occasion=o, excluded_categories=[term]) for o in OCCASION_IDEAS]
            briefs += [req(relationship=r, excluded_categories=[term]) for r in RELATIONSHIP_IDEAS]
            briefs += [req(excluded_categories=[term])]  # the generic list
            for brief in briefs:
                for idea in suggest_ideas(brief, limit=20):
                    low = idea.title.lower()
                    self.assertFalse(term_excluded(idea.title, [term]), f"{idea.title!r} under exclusion {term!r}")
                    self.assertFalse(any(w in low.split() or low.startswith(w) for w in banned), f"{idea.title!r} / {term}")

    def test_user_exclusion_beats_a_stated_interest(self):
        ideas = suggest_ideas(req(interests=["books"], excluded_categories=["books"], relationship="friend"))
        self.assertFalse(any("book" in i.title.lower() for i in ideas))

    def test_ruled_out_products_and_brands_are_removed(self):
        base = req(relationship="girlfriend", occasion="birthday", gift_style=["romantic"])
        self.assertIn("Scented candle set", [i.title for i in suggest_ideas(base)])
        self.assertNotIn("Scented candle set", [i.title for i in suggest_ideas(base.model_copy(update={"excluded_products": ["scented candle"]}))])
        self.assertNotIn("Scented candle set", [i.title for i in suggest_ideas(base.model_copy(update={"excluded_brands": ["candle"]}))])

    def test_small_budgets_hide_usually_expensive_ideas_and_large_ones_allow_them(self):
        movies = dict(interests=["movies"], relationship="friend")
        self.assertIn("Projector", [i.title for i in suggest_ideas(req(**movies, budget_max=5000))])
        self.assertNotIn("Projector", [i.title for i in suggest_ideas(req(**movies, budget_max=800))])
        self.assertNotIn("Projector", [i.title for i in suggest_ideas(req(**movies, budget_max=5000, price_preference="affordable"))])
        self.assertEqual(suggest_ideas(req(**movies, budget_max=5000, price_preference="premium"))[0].title, "Projector")

    def test_dismissed_and_already_shown_ideas_are_skipped(self):
        r = req(relationship="girlfriend", occasion="birthday", interests=["painting", "travel"])
        first = suggest_ideas(r)
        second = suggest_ideas(r, exclude_ids={i.id for i in first})
        self.assertTrue(second)
        self.assertFalse({i.id for i in first} & {i.id for i in second})

    def test_the_retailer_filter_is_respected_and_never_falls_back_to_unselected_stores(self):
        base = dict(interests=["painting"], relationship="friend")
        amazon = suggest_ideas(req(**base, only_retailers=["amazon"]))
        self.assertTrue(amazon)
        self.assertTrue(all([l.retailer for l in i.search_links] == ["Amazon India"] for i in amazon))
        both = suggest_ideas(req(**base, only_retailers=["amazon", "flipkart"]))
        self.assertTrue(all({l.retailer for l in i.search_links} == {"Amazon India", "Flipkart"} for i in both))
        # Myntra has no search page we can build: the ideas are still offered, but with NO links, never links to stores the user did not pick.
        myntra = suggest_ideas(req(**base, only_retailers=["myntra"]))
        self.assertTrue(myntra)
        self.assertTrue(all(i.search_links == [] for i in myntra))
        # a supported store alongside an unsupported one gives only the supported store's link
        mixed = suggest_ideas(req(**base, only_retailers=["myntra", "flipkart"]))
        self.assertTrue(all([l.retailer for l in i.search_links] == ["Flipkart"] for i in mixed))
        # no filter at all still offers every search page
        free = suggest_ideas(req(**base))
        self.assertTrue(all(len(i.search_links) == 3 for i in free))

    def test_the_retailer_filter_reaches_the_ideas_through_the_conversation(self):
        svc, s = DiscoveryService(providers=[NotConnected()], **NO_LLM), ConversationStore().create()
        t = svc.handle(s, message="birthday gift for my friend, budget 2000, she likes painting, only on myntra")
        self.assertEqual(t.requirement.only_retailers, ["myntra"])
        self.assertTrue(t.ideas)
        self.assertTrue(all(i.search_links == [] for i in t.ideas))
        # and a dismissal keeps the filter: the replacement idea has no links either
        d = svc.handle(s, action="dismiss_idea", payload={"idea_id": t.ideas[0].id})
        self.assertTrue(all(i.search_links == [] for i in d.ideas))

    def test_user_text_never_reaches_a_title_or_a_link(self):
        hostile = req(interests=["<script>alert(1)</script>", "https://evil.example/x?y=1"], relationship="friend",
                      excluded_products=["<b>x</b>"], gift_style=["javascript:alert(1)"])
        blob = json.dumps([i.model_dump(mode="json") for i in suggest_ideas(hostile, limit=20)]).lower()
        for bad in ("script", "alert", "evil", "javascript", "<", ">"):
            self.assertNotIn(bad, blob)


# --------------------------------------------------------------------------- inside the conversation

class IdeaConversationTests(unittest.TestCase):
    def setUp(self):
        self.store = ConversationStore()

    def svc(self, providers=None, **kw):
        return DiscoveryService(providers=providers if providers is not None else [NotConnected()], **{**NO_LLM, **kw})

    def test_with_no_retailer_connected_the_user_still_gets_useful_ideas_labelled_as_ideas(self):
        t = self.svc().handle(self.store.create(), message=BRIEF)
        self.assertFalse(t.integration_available)
        self.assertEqual(t.recommendations, [])  # no fake products
        self.assertGreaterEqual(len(t.ideas), 4)
        n = len(t.ideas)
        self.assertIn(f"I've put together {n} personalised gift ideas for you. Explore them using the store search links.", t.reply)
        for old in ("retailer providers", "aren't available", "Meanwhile"):
            self.assertNotIn(old, t.reply)
        self.assertIn("These are gift ideas, not verified product listings.", " ".join(t.notices))
        self.assertNotIn("Prices and stock come from", " ".join(t.notices))

    def test_ideas_and_real_products_are_kept_apart(self):
        t = self.svc(make_dev_mocks()).handle(self.store.create(), message=BRIEF)
        self.assertTrue(t.recommendations and t.ideas)
        product_ids = {r.product.id for r in t.recommendations}
        self.assertFalse(product_ids & {i.id for i in t.ideas})
        self.assertTrue(all(isinstance(r.product, Product) for r in t.recommendations))
        self.assertTrue(all(isinstance(i, Idea) and i.kind == "idea" for i in t.ideas))
        self.assertNotIn("Meanwhile", t.reply)  # products exist, so the reply is about products

    def test_a_search_that_finds_nothing_still_offers_ideas(self):
        t = self.svc(make_dev_mocks()).handle(self.store.create(), message="birthday gift for my friend under 120, she likes painting")
        self.assertEqual(t.recommendations, [])
        self.assertTrue(t.ideas)
        self.assertIn("Meanwhile", t.reply)

    def test_not_for_me_replaces_the_idea_and_never_brings_it_back(self):
        svc, s = self.svc(make_dev_mocks()), self.store.create()
        t = svc.handle(s, message=BRIEF)
        victim = t.ideas[0]
        d = svc.handle(s, action="dismiss_idea", payload={"idea_id": victim.id})
        self.assertNotIn(victim.id, [i.id for i in d.ideas])
        self.assertEqual(len(d.ideas), len(t.ideas))  # replaced, not just removed
        self.assertIn(victim.title, d.reply)
        # the products, providers and brief of the last search stay exactly as they were
        self.assertEqual([r.product.id for r in d.recommendations], [r.product.id for r in t.recommendations])
        self.assertEqual(d.brief, t.brief)
        self.assertEqual(d.providers, t.providers)
        # and it stays gone through alternatives and a refinement
        a = svc.handle(s, action="alternatives")
        r = svc.handle(s, message="make it more unusual")
        for later in (a, r):
            self.assertNotIn(victim.id, [i.id for i in later.ideas])

    def test_not_for_me_calls_no_model_and_searches_no_retailer(self):
        armed = []

        def guard(*a):  # the first search may legitimately plan queries; dismissing must not reach a model at all
            if armed:
                raise AssertionError("dismissing an idea must not call a model")
            return None

        class Counting(RetailerProvider):
            # unique per run: the provider cache is keyed by provider name, so a fixed name would be served from cache on a re-run
            name, display_name, calls = "counting" + uuid.uuid4().hex[:8], "Counting", 0

            def is_configured(self):
                return True

            def search(self, query, *, max_price=None, min_price=None, limit=10):
                type(self).calls += 1
                return []

        svc, s = self.svc([Counting()], llm_extract=guard, llm_plan=guard), self.store.create()
        t = svc.handle(s, message=BRIEF)
        self.assertGreater(Counting.calls, 0)  # the first turn really did search
        before = Counting.calls
        armed.append(True)
        d = svc.handle(s, action="dismiss_idea", payload={"idea_id": t.ideas[0].id})
        self.assertEqual(Counting.calls, before)  # no retailer was queried by the dismissal
        self.assertNotIn(t.ideas[0].id, [i.id for i in d.ideas])

    def test_dismissing_something_unknown_or_too_early_is_harmless(self):
        svc, s = self.svc(), self.store.create()
        early = svc.handle(s, action="dismiss_idea", payload={"idea_id": "0" * 12})
        self.assertEqual(early.ideas, [])
        self.assertIn("no gift ideas", early.reply)
        t = svc.handle(s, message=BRIEF)
        unknown = svc.handle(s, action="dismiss_idea", payload={"idea_id": "f" * 12})
        self.assertEqual([i.id for i in unknown.ideas], [i.id for i in t.ideas])
        self.assertIn("isn't on the list", unknown.reply)

    def test_alternatives_bring_new_ideas_each_round(self):
        svc, s = self.svc(), self.store.create()
        seen = {i.id for i in svc.handle(s, message=BRIEF).ideas}
        for _ in range(2):
            more = svc.handle(s, action="alternatives").ideas
            self.assertFalse(seen & {i.id for i in more})
            seen |= {i.id for i in more}

    def test_running_out_of_ideas_is_said_plainly(self):
        svc, s = self.svc(), self.store.create()
        t = svc.handle(s, message="gift for my friend, budget 2000")
        for _ in range(12):
            t = svc.handle(s, action="alternatives")
            if not t.ideas:
                break
        self.assertEqual(t.ideas, [])
        self.assertIn("no new gift ideas left", t.reply)

    def test_refining_the_brief_reshapes_the_ideas(self):
        svc, s = self.svc(), self.store.create()
        svc.handle(s, message=BRIEF)
        jewel = svc.handle(s, message="nothing in jewellery")
        self.assertFalse(any(term_excluded(i.title, ["jewellery"]) for i in jewel.ideas))
        romantic = svc.handle(s, message="something more romantic")
        self.assertTrue(any("romantic" in r for i in romantic.ideas for r in i.reasons))
        cheap = svc.handle(s, action="set_budget", payload={"max": 600})
        self.assertFalse(any(i.title.lower() in ideas_mod.PREMIUM_IDEAS for i in cheap.ideas))

    def test_start_over_forgets_dismissals(self):
        svc, s = self.svc(), self.store.create()
        t = svc.handle(s, message=BRIEF)
        gone = t.ideas[0]
        svc.handle(s, action="dismiss_idea", payload={"idea_id": gone.id})
        self.assertIn(gone.id, s.dismissed_ideas)
        reset = svc.handle(s, action="reset")
        self.assertEqual(reset.ideas, [])
        self.assertEqual(s.dismissed_ideas, set())
        again = svc.handle(s, message=BRIEF)
        self.assertIn(gone.id, [i.id for i in again.ideas])

    def test_a_comparison_turn_does_not_carry_ideas(self):
        svc, s = self.svc(make_dev_mocks()), self.store.create()
        t = svc.handle(s, message=BRIEF)
        ids = [r.product.id for r in t.recommendations][:2]
        c = svc.handle(s, action="compare", payload={"product_ids": ids})
        self.assertTrue(c.comparison)
        self.assertEqual(c.ideas, [])


# --------------------------------------------------------------------------- over HTTP

class IdeaApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient

        import api
        from discovery import api_routes
        cls.api, cls.routes = api, api_routes
        cls.orig_service = api_routes.service
        api_routes.service = DiscoveryService(providers=[NotConnected()], **NO_LLM)
        cls.client = TestClient(api.app)
        cls.H = {"X-API-Key": os.environ["GIFTBRO_API_KEYS"].split(",")[0]}

    @classmethod
    def tearDownClass(cls):
        cls.routes.service = cls.orig_service

    def setUp(self):
        self.api.limiter.reset()
        import ratelimit
        ratelimit.get_service().store.reset()

    def start(self):
        r = self.client.post("/discover/conversations", json={"message": BRIEF}, headers=self.H)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def act(self, cid, body):
        return self.client.post(f"/discover/conversations/{cid}/actions", json=body, headers=self.H)

    def test_the_response_has_ideas_in_their_own_field(self):
        body = self.start()
        self.assertEqual(body["recommendations"], [])
        self.assertGreaterEqual(len(body["ideas"]), 4)
        for idea in body["ideas"]:
            self.assertEqual(idea["kind"], "idea")
            self.assertEqual(set(idea), {"id", "title", "reasons", "search_links", "kind", "repeat"})
        self.assertIsNone(idea["repeat"])  # an anonymous conversation never carries a repeat note

    def test_dismiss_over_http(self):
        body = self.start()
        cid, victim = body["conversation_id"], body["ideas"][0]
        r = self.act(cid, {"action": "dismiss_idea", "idea_id": victim["id"]})
        self.assertEqual(r.status_code, 200, r.text)
        out = r.json()
        self.assertNotIn(victim["id"], [i["id"] for i in out["ideas"]])
        self.assertEqual(len(out["ideas"]), len(body["ideas"]))

    def test_dismiss_is_strictly_validated(self):
        cid = self.start()["conversation_id"]
        bad = [{"action": "dismiss_idea"}, {"action": "dismiss_idea", "idea_id": ""},
               {"action": "dismiss_idea", "idea_id": "ABCDEF123456"}, {"action": "dismiss_idea", "idea_id": "abc"},
               {"action": "dismiss_idea", "idea_id": "0123456789abc"}, {"action": "dismiss_idea", "idea_id": "../../etc/pass"},
               {"action": "dismiss_idea", "idea_id": "0123456789ab", "extra": 1}, {"action": "dismiss_idea", "idea_id": 12}]
        for body in bad:
            with self.subTest(body=str(body)):
                self.assertEqual(self.act(cid, body).status_code, 422)

    def test_dismiss_on_an_unknown_conversation_is_404(self):
        r = self.act("x" * 43, {"action": "dismiss_idea", "idea_id": "0123456789ab"})
        self.assertEqual(r.status_code, 404)

    def test_requires_the_api_key(self):
        cid = self.start()["conversation_id"]
        r = self.client.post(f"/discover/conversations/{cid}/actions", json={"action": "dismiss_idea", "idea_id": "0123456789ab"})
        self.assertEqual(r.status_code, 401)


if __name__ == "__main__":
    unittest.main()
