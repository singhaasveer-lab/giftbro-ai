"""Tests for resumable conversations: ownership, the read-only resume, expiry, id validation and what is (not) exposed.

A conversation lives only in server memory. `GET /discover/conversations/{id}` returns what the chat page needs to draw itself again,
but only to the anonymous session that created it, only while it has not expired, and without ever refreshing its expiry.
Everything here uses the labelled development mock retailer or no retailer at all; nothing calls Gemini or any network.
Run: python -m unittest discover -s tests -v
"""
import json
import logging
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("GIFTBRO_API_KEYS", "test-key-0123456789abcdef")
os.environ.setdefault("GIFTBRO_SESSION_SECRET", "test-session-secret-0123456789abcdef-giftbro")

import database  # noqa: E402

_TMP = tempfile.TemporaryDirectory()
database.DB_FILE = Path(_TMP.name) / "resume_test.db"  # the real giftbro.db is never opened
database.initialize_database()

from discovery.conversation import ConversationStore  # noqa: E402
from discovery.providers.dev_mock import make_dev_mocks  # noqa: E402
from discovery.schemas import TurnResult  # noqa: E402
from discovery.service import DiscoveryService  # noqa: E402

NO_LLM = dict(llm_extract=lambda *a: None, llm_plan=lambda *a: None)
BRIEF = "birthday gift for my girlfriend under 3000, she likes painting and travelling"
A_SID, B_SID = "A" * 22, "B" * 22
RESUME_KEYS = {"conversation_id", "requirement", "messages", "recommendations", "turn", "integration_available"}


# --------------------------------------------------------------------------- the store and the service

class StoreTests(unittest.TestCase):
    def test_a_conversation_is_only_visible_to_its_owner(self):
        st = ConversationStore()
        s = st.create(owner="session-a")
        self.assertIs(st.get(s.id, owner="session-a"), s)
        self.assertIsNone(st.get(s.id, owner="session-b"))  # someone else's looks exactly like a missing one
        self.assertIs(st.get(s.id), s)  # an in-process caller that passes no owner (tests, tools) is not restricted

    def test_a_refused_lookup_never_refreshes_the_expiry(self):
        st = ConversationStore()
        s = st.create(owner="session-a")
        s.updated_at -= 1000
        before = s.updated_at
        self.assertIsNone(st.get(s.id, owner="session-b"))
        self.assertEqual(s.updated_at, before)

    def test_a_read_only_lookup_does_not_slide_the_window_but_normal_use_does(self):
        st = ConversationStore()
        s = st.create(owner="a")
        s.updated_at -= 1000
        before = s.updated_at
        st.get(s.id, owner="a", touch=False)
        self.assertEqual(s.updated_at, before)
        st.get(s.id, owner="a")
        self.assertGreater(s.updated_at, before)

    def test_expiry_is_unchanged_two_hours(self):
        self.assertEqual(ConversationStore().ttl, 7200)  # GIFTBRO_CONVERSATION_TTL default
        st = ConversationStore(ttl_seconds=5)
        s = st.create(owner="a")
        s.updated_at -= 6
        self.assertIsNone(st.get(s.id, owner="a", touch=False))
        self.assertEqual(len(st), 0)

    def test_only_the_owner_can_delete(self):
        st = ConversationStore()
        s = st.create(owner="a")
        self.assertFalse(st.delete(s.id, owner="b"))
        self.assertIsNotNone(st.get(s.id, owner="a"))
        self.assertTrue(st.delete(s.id, owner="a"))

    def test_the_last_turn_is_recorded_for_every_kind_of_turn(self):
        st = ConversationStore()
        svc = DiscoveryService(providers=make_dev_mocks(), **NO_LLM)
        s = st.create()
        self.assertIsNone(s.last_turn)
        question = svc.handle(s, message="a gift for my friend")
        self.assertIs(s.last_turn, question)
        self.assertIsNotNone(question.question)
        searched = svc.handle(s, message="she likes painting, budget 3000")
        self.assertIs(s.last_turn, searched)
        compared = svc.handle(s, action="compare", payload={"product_ids": [r.product.id for r in searched.recommendations][:2]})
        self.assertIs(s.last_turn, compared)
        self.assertTrue(compared.comparison)


# --------------------------------------------------------------------------- over HTTP

class ResumeApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient

        import api
        from discovery import api_routes
        from ratelimit import get_config
        from ratelimit.identity import SESSION_HEADER, sign_session
        cls.api, cls.routes = api, api_routes
        cls.orig_service = api_routes.service
        api_routes.service = DiscoveryService(providers=make_dev_mocks(), **NO_LLM)
        cls.client = TestClient(api.app)
        cls.key = os.environ["GIFTBRO_API_KEYS"].split(",")[0]
        cls.secret = get_config().session_secret
        cls.SESSION_HEADER, cls.sign = SESSION_HEADER, staticmethod(sign_session)

    @classmethod
    def tearDownClass(cls):
        cls.routes.service = cls.orig_service

    def setUp(self):
        self.api.limiter.reset()
        import ratelimit
        ratelimit.get_service().store.reset()

    # -- helpers
    def h(self, sid=A_SID, key=True):
        out = {self.SESSION_HEADER: self.sign(self.secret, sid)} if sid else {}
        if key:
            out["X-API-Key"] = self.key
        return out

    def start(self, message=BRIEF, sid=A_SID):
        r = self.client.post("/discover/conversations", json={"message": message} if message else {}, headers=self.h(sid))
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def say(self, cid, text, sid=A_SID):
        r = self.client.post(f"/discover/conversations/{cid}/messages", json={"message": text}, headers=self.h(sid))
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def act(self, cid, body, sid=A_SID):
        r = self.client.post(f"/discover/conversations/{cid}/actions", json=body, headers=self.h(sid))
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def resume(self, cid, sid=A_SID):
        return self.client.get(f"/discover/conversations/{cid}", headers=self.h(sid))

    def state(self, cid):
        return self.routes.store.get(cid, touch=False)

    # -- the feature
    def test_resume_returns_the_last_turn_exactly_as_the_page_last_saw_it(self):
        first = self.start()
        last = self.say(first["conversation_id"], "nothing in jewellery")
        r = self.resume(first["conversation_id"])
        self.assertEqual(r.status_code, 200, r.text)
        got = r.json()
        self.assertEqual(got["turn"], last)  # brief, products, ideas, providers, notices, question: all of it
        self.assertEqual(got["requirement"], last["requirement"])
        self.assertEqual(got["recommendations"], last["recommendations"])
        self.assertTrue(got["turn"]["recommendations"] and got["turn"]["ideas"] and got["turn"]["brief"])
        roles = [m["role"] for m in got["messages"]]
        self.assertEqual(roles[0], "user")
        self.assertIn("assistant", roles)
        self.assertIn("nothing in jewellery", [m["text"] for m in got["messages"]])
        self.assertTrue(all(set(m) == {"role", "text"} for m in got["messages"]))

    def test_refining_after_a_resume_continues_the_same_conversation(self):
        first = self.start()
        cid = first["conversation_id"]
        self.say(cid, "nothing in jewellery")
        before = len(self.routes.store)
        self.assertEqual(self.resume(cid).status_code, 200)
        nxt = self.say(cid, "make it more unusual")
        self.assertEqual(nxt["conversation_id"], cid)
        self.assertEqual(len(self.routes.store), before)  # no second conversation
        req = nxt["requirement"]
        self.assertEqual(req["relationship"], "girlfriend")  # the earlier context survived
        self.assertEqual(req["budget_max"], 3000)
        self.assertIn("painting", req["interests"])
        self.assertIn("jewellery", req["excluded_categories"])
        self.assertEqual(req["novelty"], "unusual")
        self.assertEqual(self.resume(cid).json()["turn"], nxt)

    def test_a_question_in_progress_is_resumed_and_answerable(self):
        first = self.start("a gift for my friend")
        cid = first["conversation_id"]
        got = self.resume(cid).json()
        self.assertEqual(got["turn"]["question"], first["question"])
        self.assertIsNotNone(got["turn"]["question"])
        answered = self.say(cid, got["turn"]["question"]["chips"][0])
        self.assertEqual(answered["conversation_id"], cid)

    def test_dismissed_ideas_stay_dismissed_after_resuming(self):
        first = self.start()
        cid, victim = first["conversation_id"], first["ideas"][0]
        dismissed = self.act(cid, {"action": "dismiss_idea", "idea_id": victim["id"]})
        got = self.resume(cid).json()
        self.assertEqual(got["turn"]["ideas"], dismissed["ideas"])
        self.assertNotIn(victim["id"], [i["id"] for i in got["turn"]["ideas"]])
        for later in (self.act(cid, {"action": "alternatives"}), self.say(cid, "something more romantic")):
            self.assertNotIn(victim["id"], [i["id"] for i in later["ideas"]])
        self.assertIn(victim["id"], self.state(cid).dismissed_ideas)

    def test_an_empty_conversation_resumes_without_error(self):
        state = self.routes.store.create(owner=A_SID)  # created but never spoken to
        r = self.resume(state.id)
        self.assertEqual(r.status_code, 200, r.text)
        got = r.json()
        self.assertIsNone(got["turn"])
        self.assertEqual(got["messages"], [])
        self.assertEqual(got["recommendations"], [])
        # the page can carry on in the SAME conversation: starting over asks the first question
        asked = self.act(state.id, {"action": "reset"})
        self.assertEqual(asked["conversation_id"], state.id)
        self.assertEqual(asked["question"]["field"], "relationship")

    def test_resuming_creates_no_conversation(self):
        cid = self.start()["conversation_id"]
        n = len(self.routes.store)
        for _ in range(5):
            self.assertEqual(self.resume(cid).status_code, 200)
        self.assertEqual(len(self.routes.store), n)

    # -- expiry
    def test_resuming_is_read_only_and_never_extends_the_two_hours(self):
        cid = self.start()["conversation_id"]
        state = self.state(cid)
        state.updated_at -= 3600
        before = state.updated_at
        for _ in range(3):
            self.assertEqual(self.resume(cid).status_code, 200)
        self.assertEqual(state.updated_at, before)
        self.say(cid, "under 2000")  # real activity does slide the window, as it always did
        self.assertGreater(state.updated_at, before)

    def test_an_expired_conversation_cannot_be_resumed_or_continued(self):
        cid = self.start()["conversation_id"]
        self.state(cid).updated_at -= self.routes.store.ttl + 5
        gone = self.resume(cid)
        self.assertEqual(gone.status_code, 404)
        self.assertEqual(gone.json(), {"detail": "Conversation not found or expired."})
        again = self.client.post(f"/discover/conversations/{cid}/messages", json={"message": "hello there"}, headers=self.h())
        self.assertEqual(again.status_code, 404)
        self.assertIsNone(self.routes.store.get(cid, touch=False))  # and it has been forgotten

    def test_a_conversation_just_inside_the_two_hours_still_resumes(self):
        cid = self.start()["conversation_id"]
        self.state(cid).updated_at -= self.routes.store.ttl - 30
        self.assertEqual(self.resume(cid).status_code, 200)

    # -- ids
    def test_a_missing_conversation_is_404(self):
        r = self.resume("m" * 43)
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.json(), {"detail": "Conversation not found or expired."})

    def test_malformed_ids_are_refused_before_any_lookup(self):
        bad = ["abc", "x" * 19, "x" * 65, "a.b" + "x" * 40, "has%20space" + "x" * 30, "semi;colon" + "x" * 30, "dollar$" + "x" * 30]
        for cid in bad:
            with self.subTest(cid=cid):
                self.assertEqual(self.resume(cid).status_code, 422)
                self.assertEqual(self.client.delete(f"/discover/conversations/{cid}", headers=self.h()).status_code, 422)
                self.assertEqual(self.client.post(f"/discover/conversations/{cid}/messages", json={"message": "hi there"}, headers=self.h()).status_code, 422)
                self.assertEqual(self.client.post(f"/discover/conversations/{cid}/actions", json={"action": "skip"}, headers=self.h()).status_code, 422)

    def test_real_ids_use_the_documented_format(self):
        import re
        cid = self.start()["conversation_id"]
        self.assertRegex(cid, r"^[A-Za-z0-9_-]{43}$")
        self.assertTrue(re.match(self.routes.CONVERSATION_ID, cid))

    # -- ownership
    def test_another_session_cannot_resume_or_touch_a_conversation(self):
        first = self.start()
        cid = first["conversation_id"]
        state = self.state(cid)
        state.updated_at -= 500
        stamp, n_messages = state.updated_at, len(state.messages)
        missing = self.resume("m" * 43, sid=B_SID).json()
        for label, call in {
            "resume": lambda: self.resume(cid, sid=B_SID),
            "message": lambda: self.client.post(f"/discover/conversations/{cid}/messages", json={"message": "hello there"}, headers=self.h(B_SID)),
            "action": lambda: self.client.post(f"/discover/conversations/{cid}/actions", json={"action": "alternatives"}, headers=self.h(B_SID)),
            "patch": lambda: self.client.patch(f"/discover/conversations/{cid}/requirement", json={"budget_max": 900}, headers=self.h(B_SID)),
            "delete": lambda: self.client.delete(f"/discover/conversations/{cid}", headers=self.h(B_SID)),
        }.items():
            with self.subTest(label):
                r = call()
                self.assertEqual(r.status_code, 404)
                self.assertEqual(r.json(), missing)  # identical to a conversation that never existed: no way to probe an id
        self.assertEqual(state.updated_at, stamp)  # B's attempts did not keep A's conversation alive
        self.assertEqual(len(state.messages), n_messages)  # nor change it
        self.assertEqual(state.requirement.budget_max, 3000)
        still = self.resume(cid)  # A still has everything, and B's DELETE did not remove it
        self.assertEqual(still.status_code, 200)
        self.assertEqual(still.json()["turn"], first)

    def test_an_unsigned_or_forged_session_cannot_resume(self):
        cid = self.start()["conversation_id"]
        forged = {self.SESSION_HEADER: A_SID + ".AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA", "X-API-Key": self.key}
        self.assertEqual(self.client.get(f"/discover/conversations/{cid}", headers=forged).status_code, 404)
        self.assertEqual(self.client.get(f"/discover/conversations/{cid}", headers=self.h(sid=None)).status_code, 404)
        self.assertEqual(self.client.get(f"/discover/conversations/{cid}", headers={self.SESSION_HEADER: self.sign("a-different-secret-entirely-0123456789", A_SID), "X-API-Key": self.key}).status_code, 404)

    def test_resume_needs_the_api_key(self):
        cid = self.start()["conversation_id"]
        self.assertEqual(self.client.get(f"/discover/conversations/{cid}", headers=self.h(key=False)).status_code, 401)

    # -- what is exposed
    def test_the_resume_payload_exposes_nothing_internal(self):
        cid = self.start()["conversation_id"]
        got = self.resume(cid).json()
        self.assertEqual(set(got), RESUME_KEYS)
        self.assertEqual(set(got["turn"]), set(TurnResult.model_fields))
        blob = json.dumps(got).lower()
        for secret in (self.key.lower(), self.secret.lower(), A_SID.lower(), "x-api-key", "gemini", "prompt", "api_key", "owner", "traceback"):
            self.assertNotIn(secret, blob, secret)

    def test_nothing_the_user_typed_is_written_to_the_logs(self):
        records: list[str] = []

        class Capture(logging.Handler):
            def emit(self, record):
                records.append(record.getMessage() + " " + str(record.args))

        h, root = Capture(level=logging.DEBUG), logging.getLogger()
        old = root.level
        root.addHandler(h)
        root.setLevel(logging.DEBUG)
        try:
            marker = "zxqv-distinct-hobby-marker"
            first = self.start(f"gift for my girlfriend under 3000, she likes painting and {marker}")
            self.say(first["conversation_id"], f"also {marker} please")
            self.resume(first["conversation_id"])
            self.resume("m" * 43)
        finally:
            root.removeHandler(h)
            root.setLevel(old)
        self.assertEqual([r for r in records if "zxqv-distinct" in r], [])


if __name__ == "__main__":
    unittest.main()
