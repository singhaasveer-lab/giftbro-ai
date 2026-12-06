"""Automated tests for GiftBro AI (run: python -m unittest discover -s tests -v).

Uses a temporary SQLite file so real user data in giftbro.db is never touched.
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TEST_KEY = "test-key-0123456789abcdef"
os.environ["GIFTBRO_API_KEYS"] = TEST_KEY
os.environ["GIFTBRO_ENV"] = "production"
os.environ.setdefault("GIFTBRO_SESSION_SECRET", "test-session-secret-0123456789abcdef-giftbro")

import database  # noqa: E402

_TMP = tempfile.TemporaryDirectory()
database.DB_FILE = Path(_TMP.name) / "test.db"
database.initialize_database()

from fastapi.testclient import TestClient  # noqa: E402

import api  # noqa: E402
from ai_coach import generate_gift_advice  # noqa: E402
from recommender import load_gifts, recommend_gifts  # noqa: E402

PROFILES = [
    dict(occasion="Birthday", relationship="Best Friend", interests="gaming esports", personality="Fun Creative", budget=2000),
    dict(occasion="Anniversary", relationship="Partner", interests="jewelry romantic", personality="Romantic", budget=5000),
    dict(occasion="Graduation", relationship="Sibling", interests="technology gadgets", personality="Practical", budget=1500),
    dict(occasion="Thank You", relationship="Mentor", interests="books reading", personality="Minimalist", budget=800),
    dict(occasion="Housewarming", relationship="Parent", interests="cooking home decor", personality="Practical", budget=3000),
    dict(occasion="Christmas", relationship="Colleague", interests="fitness yoga", personality="Stylish", budget=1000),
]


class CsvTests(unittest.TestCase):
    def test_load(self):
        df = load_gifts()
        self.assertGreater(len(df), 1000)
        self.assertTrue((df["price"] > 0).all())


class RecommenderTests(unittest.TestCase):
    def test_profiles_respect_budget_and_rank(self):
        for p in PROFILES:
            with self.subTest(**p):
                r = recommend_gifts(**p, top_n=5)
                self.assertEqual(len(r), 5)
                self.assertTrue((r["price"] <= p["budget"]).all())
                self.assertEqual(len(set(r["name"])), len(r))
                self.assertTrue(r["match_score"].between(0, 100).all())

    def test_ranking_before_diversity_is_sorted_top(self):
        r = recommend_gifts(**PROFILES[0], top_n=5)
        self.assertEqual(r.iloc[0]["match_score"], r["match_score"].max())

    def test_relevance_interest(self):
        r = recommend_gifts("Birthday", "Friend", "gaming", "Fun", 3000, top_n=3)
        self.assertIn("Gaming", set(r["category"]))

    def test_exclude_names(self):
        first = recommend_gifts(**PROFILES[0], top_n=3)
        again = recommend_gifts(**PROFILES[0], top_n=3, exclude_names=list(first["name"]))
        self.assertFalse(set(first["name"]) & set(again["name"]))

    def test_avoid_items(self):
        r = recommend_gifts(**PROFILES[0], top_n=5, avoid_items="gaming")
        self.assertFalse(r["category"].str.lower().eq("gaming").any())

    def test_tiny_budget_does_not_exceed_budget(self):
        r = recommend_gifts("Birthday", "Friend", "art", "Fun", 100, top_n=3)
        self.assertTrue(r.empty)

    def test_invalid_inputs(self):
        with self.assertRaises(ValueError):
            recommend_gifts("Birthday", "Friend", "art", "Fun", 0)
        with self.assertRaises(ValueError):
            recommend_gifts("Birthday", "Friend", "art", "Fun", "abc")
        with self.assertRaises(ValueError):
            recommend_gifts("Birthday", "Friend", "art", "Fun", 1000, top_n=0)

    def test_gibberish_and_empty_text(self):
        r = recommend_gifts("", "", "", "", 2000, top_n=3)
        self.assertLessEqual(len(r), 3)
        r = recommend_gifts("zzz", "qqq", "xyzzy plugh", "???", 2000, top_n=3)
        self.assertGreater(len(r), 0)


class CoachTests(unittest.TestCase):
    def test_advice(self):
        r = recommend_gifts(**PROFILES[0], top_n=5)
        a = generate_gift_advice("Sam", 25, "Best Friend", "Birthday", "gaming", "Fun", 2000, r)
        self.assertTrue(a["best"])
        self.assertTrue(a["opening"])

    def test_empty(self):
        a = generate_gift_advice("Sam", 25, "Friend", "Birthday", "x", "Fun", 2000, load_gifts().head(0))
        self.assertIsNone(a["best"])


class DatabaseTests(unittest.TestCase):
    def test_history_crud(self):
        database.save_recommendation("A", 30, "Friend", "Birthday", "art", "Fun", 1000, "X, Y")
        rows = database.get_history(5)
        self.assertEqual(rows[0]["recipient"], "A")

    def test_favorites_crud(self):
        self.assertTrue(database.save_favorite("G1", "Art", 500, 80.5, "d", "p"))
        self.assertFalse(database.save_favorite("G1", "Art", 500, 80.5, "d", "p"))
        self.assertTrue(database.favorite_exists("G1"))
        fid = [f["id"] for f in database.get_favorites() if f["gift_name"] == "G1"][0]
        database.delete_favorite(fid)
        self.assertFalse(database.favorite_exists("G1"))

    def test_sql_injection_is_inert(self):
        database.save_recommendation("x'); DROP TABLE favorite_gifts;--", 20, "F", "B", "i", "p", 500, "s")
        database.get_favorites()  # table must still exist


class ApiTests(unittest.TestCase):
    client = TestClient(api.app)
    H = {"X-API-Key": TEST_KEY}
    good = dict(recipient="Sam", age=25, relationship="Friend", occasion="Birthday",
                interests="gaming", personality=["Fun"], budget=2000)

    def setUp(self):
        api.limiter.reset()

    def test_root_health(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/health").json()["status"], "healthy")

    def test_recommend_is_retired_and_stores_nothing(self):
        before = len(database.get_history(1000))
        for body in (self.good, {**self.good, "age": 2}, {}, {"extra_field": 1}):
            r = self.client.post("/recommend", json=body, headers=self.H)
            self.assertEqual((r.status_code, r.json()["code"]), (410, "gone"), r.text)
        self.assertEqual(len(database.get_history(1000)), before)

    def test_the_api_cannot_write_to_the_legacy_database(self):
        for name in ("save_recommendation", "recommend_gifts", "generate_gift_advice", "database"):
            self.assertFalse(hasattr(api, name), name)


class ApiSecurityTests(unittest.TestCase):
    client = TestClient(api.app)
    good = ApiTests.good

    def setUp(self):
        api.limiter.reset()

    def test_requires_key(self):
        self.assertEqual(self.client.post("/recommend", json=self.good).status_code, 401)
        r = self.client.post("/recommend", json=self.good, headers={"X-API-Key": "wrong-key-wrong-key-1"})
        self.assertEqual(r.status_code, 401)

    def test_denied_when_no_keys_configured(self):
        old = os.environ.pop("GIFTBRO_API_KEYS")
        try:
            r = self.client.post("/recommend", json=self.good, headers={"X-API-Key": TEST_KEY})
            self.assertEqual(r.status_code, 503)
        finally:
            os.environ["GIFTBRO_API_KEYS"] = old

    def test_bruteforce_is_rate_limited(self):
        codes = [self.client.post("/recommend", json=self.good, headers={"X-API-Key": "nope-nope-nope-nope"}).status_code
                 for _ in range(15)]
        self.assertIn(429, codes)

    def test_recommend_rate_limit(self):
        codes = [self.client.post("/recommend", json=self.good, headers={"X-API-Key": TEST_KEY}).status_code
                 for _ in range(api.RECOMMEND_LIMIT + 2)]
        self.assertEqual(codes[-1], 429)
        self.assertEqual(codes[0], 410)

    def test_security_headers(self):
        h = self.client.get("/health").headers
        self.assertEqual(h["x-content-type-options"], "nosniff")
        self.assertEqual(h["x-frame-options"], "DENY")
        self.assertIn("frame-ancestors 'none'", h["content-security-policy"])
        self.assertEqual(h["referrer-policy"], "no-referrer")

    def test_docs_hidden_in_production(self):
        for path in ("/docs", "/redoc", "/openapi.json"):
            self.assertEqual(self.client.get(path).status_code, 404)

    def test_no_cors_for_foreign_origin(self):
        r = self.client.options("/recommend", headers={
            "Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
        self.assertNotIn("access-control-allow-origin", r.headers)

    def test_error_does_not_leak(self):
        from discovery import api_routes
        orig = api_routes.service.handle
        api_routes.service.handle = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("secret C:/path sqlite"))
        try:
            r = self.client.post("/discover/conversations", json={}, headers={"X-API-Key": TEST_KEY})
        finally:
            api_routes.service.handle = orig
        self.assertEqual(r.status_code, 500)
        self.assertNotIn("secret", r.text)
        self.assertNotIn("sqlite", r.text)

    def test_method_not_allowed(self):
        self.assertEqual(self.client.get("/recommend").status_code, 405)
        self.assertEqual(self.client.delete("/health").status_code, 405)


class SecurityHelperTests(unittest.TestCase):
    def test_esc(self):
        from security import esc
        self.assertNotIn("<", esc("<script>alert(1)</script>"))
        self.assertNotIn('"', esc('" onmouseover="x'))

    def test_password_hashing(self):
        from security import hash_password, verify_password, password_policy_error
        h = hash_password("Correct-Horse-9")
        self.assertTrue(h.startswith("$argon2id$"))
        self.assertNotIn("Correct", h)
        self.assertTrue(verify_password(h, "Correct-Horse-9"))
        self.assertFalse(verify_password(h, "wrong"))
        self.assertFalse(verify_password("not-a-hash", "x"))
        self.assertIsNotNone(password_policy_error("short"))
        self.assertIsNone(password_policy_error("Correct-Horse-9"))

    def test_rate_limiter(self):
        from security import RateLimiter
        rl = RateLimiter()
        self.assertTrue(all(rl.check("k", 3, 60)[0] for _ in range(3)))
        self.assertFalse(rl.check("k", 3, 60)[0])
        self.assertTrue(rl.check("other", 3, 60)[0])

    def test_clean_text(self):
        from security import clean_text
        self.assertEqual(clean_text("a\x00b\n  c", 10), "ab c")
        self.assertEqual(len(clean_text("x" * 1000, 50)), 50)

    def test_db_sanitises(self):
        database.save_recommendation("<b>x</b>\x00", 20, "F", "B", "i", "p", 500, "s")
        self.assertNotIn("\x00", database.get_history(1)[0]["recipient"])
        with self.assertRaises(ValueError):
            database.save_recommendation("   ", 20, "F", "B", "i", "p", 500, "s")


if __name__ == "__main__":
    unittest.main()
