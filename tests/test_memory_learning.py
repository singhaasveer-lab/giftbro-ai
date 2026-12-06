"""Tests for gift memory / preference learning: proposing reusable recipient preferences from a conversation, and saving only what the
person explicitly approves.

The rules under test:
  * only EXPLICIT statements about the recipient become proposals; temporary instructions, inferences, first-person statements and
    health/allergy details never do, and an unclear statement is handed back to the person to write rather than guessed;
  * nothing is saved without an explicit approval of that item (as proposed, edited, or written by the person);
  * BOTH memory consents are enforced by the account service, the recipient is never client-chosen, and another account, another
    browser session or a missing CSRF token can never write or read;
  * existing memory is never overwritten, duplicated or contradicted; consent withdrawal still erases;
  * saved preferences shape later discovery, but the CURRENT request always wins over an older preference;
  * no model is involved, nothing goes to browser storage, and no personal text reaches the logs.
Every account database is a temporary file; every retailer is a labelled fixture; nothing calls Gemini or any network.
Run: python -m unittest discover -s tests -v
"""
import json
import logging
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_recipient_intelligence import (  # noqa: E402  (also sets the environment and the temporary legacy database)
    A_SID, B_SID, NO_LLM, TITLES, Catalog, HttpBase, MARKER, P, raw_profile, setUpModule, tearDownModule,  # noqa: F401
)

from accounts import textnorm  # noqa: E402
from discovery import memory as M  # noqa: E402
from discovery import requirements as R  # noqa: E402
from discovery.conversation import ConversationStore  # noqa: E402
from discovery.service import DiscoveryService  # noqa: E402

LABEL, REL = "Mum", "mother"


def user_msgs(*texts):
    return [("user", t) for t in texts]


def found(messages, label=LABEL, rel=REL):
    cands, skipped = M.extract(messages, label, rel)
    return {(c.kind, c.text) for c in cands}, skipped


# =============================================================================================== extraction (pure)
class ExtractionTests(unittest.TestCase):
    def test_explicit_statements_about_the_recipient_become_proposals(self):
        cases = {
            "She loves gardening.": {("likes", "gardening")},
            "Mum enjoys baking and knitting": {("likes", "baking"), ("likes", "knitting")},
            "my mother is really into yoga": {("likes", "yoga")},
            "She also absolutely adores jazz": {("likes", "jazz")},
            "she is a big fan of cricket": {("likes", "cricket")},
            "She doesn't like strong fragrances": {("dislikes", "strong fragrances")},
            "mum hates clutter": {("dislikes", "clutter")},
            "She can't stand loud music": {("dislikes", "loud music")},
            "she is not a fan of chocolate": {("dislikes", "chocolate")},
            "She prefers handmade gifts": {("style", "handmade")},
            "she prefers practical things": {("style", "practical")},
            "she prefers tea": {("likes", "tea")},
            "She already has a Kindle": {("owns", "kindle")},
            "she already owns a yoga mat": {("owns", "yoga mat")},
            "she loves gardening and she dislikes perfume": {("likes", "gardening"), ("dislikes", "perfume")},
            "She loves gardening. She prefers handmade gifts. She doesn't like strong fragrances.":
                {("likes", "gardening"), ("style", "handmade"), ("dislikes", "strong fragrances")},
        }
        for text, expected in cases.items():
            with self.subTest(text):
                self.assertEqual(found(user_msgs(text))[0], expected)

    def test_the_subject_must_be_the_recipient(self):
        for text in ("I love gardening", "my sister loves chess", "my husband likes tea", "We both enjoy hiking", "The shop loves gardening",
                     "my boss doesn't like perfume", "Priya hates clutter"):
            with self.subTest(text):
                self.assertEqual(found(user_msgs(text))[0], set())
        self.assertEqual(found(user_msgs("Dad loves cricket"), "Dad", "father")[0], {("likes", "cricket")})  # other labels work
        self.assertEqual(found(user_msgs("Mum loves cricket"), "Dad", "father")[0], set())  # ... for THEIR recipient only

    def test_temporary_instructions_are_never_memory(self):
        for text in ("Find something under ₹2,000", "Budget is 3000", "nothing in jewellery", "I want something modern", "Find something modern and minimalist",
                     "make it more romantic", "more affordable please", "birthday gift for her", "show me alternatives", "only on Amazon",
                     "She wants something unusual this time", "she likes tea this year", "she loves chocolate at the moment",
                     "She is currently into baking", "she likes a nice watch for her birthday", "Not jewellery for now",
                     "avoid perfume", "I don't want candles", "she needs a gift under 500 right now"):
            with self.subTest(text):
                self.assertEqual(found(user_msgs(text))[0], set())

    def test_inferences_and_guesses_are_never_memory(self):
        for text in ("She probably enjoys outdoor activities", "I think she likes tea", "Maybe she loves painting", "she might enjoy gardening",
                     "does she like jazz?", "She seems to love reading", "she used to love chess", "I guess she enjoys cooking",
                     "She's a gardener", "she must be into yoga", "perhaps she hates perfume", "I'm not sure but she likes cricket",
                     "if she likes tea I will buy it", "she could enjoy baking", "she would probably love a plant", "she is outdoorsy"):
            with self.subTest(text):
                self.assertEqual(found(user_msgs(text))[0], set())

    def test_health_medical_and_allergy_details_are_never_proposed_or_inferred(self):
        for text in ("she is allergic to peanuts", "She hates her diabetes medication", "she likes gluten-free food", "she avoids lactose",
                     "She loves her therapy sessions", "she can't stand hospital food", "she doesn't like mental health talks",
                     "she is lactose intolerant"):
            with self.subTest(text):
                cands, skipped = found(user_msgs(text))
                self.assertEqual(cands, set())
                self.assertGreaterEqual(skipped, 1)  # deliberately held back, and counted so the person can be told
        self.assertEqual(found(user_msgs("she loves gardening. she is allergic to peanuts"))[0], {("likes", "gardening")})
        for kind in ("allergy", "note"):  # no such proposals exist at all
            self.assertNotIn(kind, M.KINDS)

    def test_answers_to_the_questions_gift_asked_are_proposals(self):
        convo = [("assistant", "Who is the gift for? What do they enjoy?"), ("user", "Gardening and reading"),
                 ("assistant", "Nice. How would you describe their style?"), ("user", "Minimalist")]
        self.assertEqual(found(convo)[0], {("likes", "gardening"), ("likes", "reading"), ("style", "minimalist")})
        for answer in ("skip", "no preference", "not sure"):
            self.assertEqual(found([("assistant", "What do they enjoy?"), ("user", answer)])[0], set(), answer)
        self.assertEqual(found([("assistant", "What do they enjoy?"), ("user", "Probably gardening, I think")])[0], set())  # hedged
        # an answer to a question about THIS gift is not about the recipient
        self.assertEqual(found([("assistant", "What's the occasion?"), ("user", "Birthday")])[0], set())
        self.assertEqual(found([("assistant", "What's your budget? A rough range is fine."), ("user", "under 2000")])[0], set())
        self.assertEqual(found([("assistant", "Is there anything I should avoid?"), ("user", "Jewellery")])[0], set())  # ambiguous: not guessed

    def test_only_the_message_right_after_a_question_is_an_answer(self):
        convo = [("assistant", "What do they enjoy?"), ("user", "Gardening"), ("user", "Find something modern and minimalist"), ("user", "Reading")]
        self.assertEqual(found(convo)[0], {("likes", "gardening")})

    def test_an_explicit_but_unclear_statement_is_handed_back_to_the_person(self):
        cands, _ = M.extract(user_msgs("she loves spending every weekend at the plant nursery buying things"), LABEL, REL)
        self.assertEqual(len(cands), 1)
        self.assertTrue(cands[0].needs_edit)  # the person must write it; nothing is guessed
        self.assertEqual(cands[0].kind, "likes")
        for c in M.extract(user_msgs("She loves gardening"), LABEL, REL)[0]:
            self.assertFalse(c.needs_edit)

    def test_repeats_collapse_and_ids_are_stable(self):
        a, _ = M.extract(user_msgs("She loves gardening", "she LOVES gardening!", "She also loves gardening"), LABEL, REL)
        self.assertEqual(len(a), 1)
        self.assertEqual(a[0].id, M.candidate_id("likes", "Gardening "))
        self.assertEqual(M.extract(user_msgs("She loves gardening"), LABEL, REL)[0][0].id, a[0].id)
        self.assertNotEqual(M.candidate_id("likes", "gardening"), M.candidate_id("dislikes", "gardening"))

    def test_evidence_is_the_persons_own_words(self):
        c = M.extract(user_msgs("She doesn't like strong fragrances."), LABEL, REL)[0][0]
        self.assertEqual(c.evidence, "She doesn't like strong fragrances")
        self.assertEqual(c.source, "said")

    def test_no_model_or_network_code_is_involved(self):
        src = (ROOT / "discovery" / "memory.py").read_text(encoding="utf-8")
        imports = "\n".join(l for l in src.splitlines() if re.match(r"\s*(from|import)\s", l))
        for forbidden in ("llm", "genai", "google", "gemini", "requests", "httpx", "urllib", "socket", "openai", "anthropic"):
            self.assertNotRegex(imports, rf"\b{forbidden}\b", forbidden)
        self.assertNotIn("generate_json", src)


class SaveRulesTests(unittest.TestCase):
    def test_what_may_be_saved(self):
        self.assertEqual(M.normalize_for_save("likes", "  Gardening!! "), "gardening")
        self.assertEqual(M.normalize_for_save("dislikes", "Strong <b>fragrances</b>"), "strong fragrances")  # tags are dropped, not kept as letters
        self.assertEqual(M.normalize_for_save("likes", "<script>alert(1)</script>gardening"), "alert 1 gardening")  # nothing executable survives
        self.assertEqual(M.normalize_for_save("owns", "A Kindle"), "a kindle")
        self.assertEqual(M.normalize_for_save("style", "We like handmade things"), "handmade")

    def test_what_may_not(self):
        cases = [("likes", "", "invalid_text"), ("likes", "!!!", "invalid_text"), ("likes", "one two three four five", "too_long"),
                 ("likes", "x" * 80, "too_long"), ("likes", "peanut allergy", "sensitive"), ("dislikes", "gluten", "sensitive"),
                 ("owns", "her medication", "sensitive"), ("style", "shiny", "invalid_style"),
                 ("allergy", "peanuts", "invalid_memory"), ("note", "anything", "invalid_memory")]
        for kind, text, code in cases:
            with self.subTest(kind=kind, text=text):
                with self.assertRaises(ValueError) as cm:
                    M.normalize_for_save(kind, text)
                self.assertEqual(cm.exception.args[0], code)
                self.assertTrue(cm.exception.args[1])  # a person-readable reason

    def test_sensitive_detection_is_shared_by_the_account_layer(self):
        self.assertTrue(textnorm.is_sensitive("Peanut allergy"))
        self.assertFalse(textnorm.is_sensitive("gardening"))
        self.assertEqual(textnorm.pieces("Gardening, reading and cooking"), ["gardening", "reading", "cooking"])


class ReviewTests(unittest.TestCase):
    def go(self, messages, saved=(), dismissed=(), section=False):
        return M.review(messages, label=LABEL, relationship=REL, saved=list(saved), dismissed=set(dismissed), section_dismissed=section)

    def test_already_saved_preferences_are_not_proposed_again(self):
        saved = [{"kind": "likes", "text": "Gardening, reading"}, {"kind": "style", "text": "Practical and minimalist"}, {"kind": "owns", "text": "Kindle"}]
        r = self.go(user_msgs("She loves gardening. She loves cooking. She prefers practical things. She already has a kindle."), saved)
        self.assertEqual({(c["kind"], c["text"]) for c in r["candidates"]}, {("likes", "cooking")})

    def test_a_contradiction_is_held_back_and_reported_not_offered(self):
        saved = [{"kind": "likes", "text": "gardening"}, {"kind": "dislikes", "text": "perfume"}]
        r = self.go(user_msgs("She hates gardening. She loves perfume. She loves tea."), saved)
        self.assertEqual({c["text"] for c in r["candidates"]}, {"tea"})
        self.assertEqual({(x["text"], x["saved_kind"]) for x in r["conflicts"]}, {("gardening", "likes"), ("perfume", "dislikes")})

    def test_dismissed_proposals_stay_dismissed_and_the_section_can_be_dismissed(self):
        msgs = user_msgs("She loves gardening. She loves reading.")
        first = self.go(msgs)
        self.assertEqual(len(first["candidates"]), 2)
        gone = first["candidates"][0]["id"]
        again = self.go(msgs, dismissed={gone})
        self.assertEqual([c["id"] for c in again["candidates"]], [first["candidates"][1]["id"]])
        self.assertEqual(self.go(msgs, section=True), {"candidates": [], "conflicts": [], "skipped_sensitive": 0})


class OverrideUnitTests(unittest.TestCase):
    def test_negated_styles(self):
        cases = {"Find something modern and minimalist, even if it isn't handmade": {"handmade"}, "not handmade please": {"handmade"},
                 "no romantic stuff": {"romantic"}, "something practical rather than creative": {"creative"},
                 "handmade is fine": set(), "something handmade and practical": set(), "it doesn't have to be handmade": {"handmade"},
                 "not only handmade but also modern": set(), "not too practical": {"practical"}}
        for text, expected in cases.items():
            with self.subTest(text):
                self.assertEqual(R.negated_styles(text), expected)

    def test_a_negated_style_is_not_read_as_wanted_even_without_a_profile(self):
        svc, s = DiscoveryService(providers=[Catalog()], **NO_LLM), ConversationStore().create()
        t = svc.handle(s, message="birthday gift for my sister under 2000, she likes painting, even if it isn't handmade")
        self.assertNotIn("handmade", t.requirement.gift_style)
        t = svc.handle(s, message="actually handmade would be lovely")
        self.assertIn("handmade", t.requirement.gift_style)  # a positive request still works


# =============================================================================================== over HTTP
class LearningBase(HttpBase):
    TALK = "She loves gardening. She prefers handmade gifts. She doesn't like strong fragrances."

    def converse(self, user=None, memories=(), say=None, **rec_kw):
        user = user or self.user()
        rec = self.recipient(user["id"], memories=list(memories), **rec_kw)
        cid = self.start(user=user)["conversation_id"]
        self.assertEqual(self.use(cid, rec["id"], user=user).status_code, 200)
        for text in ([self.TALK] if say is None else say):
            r = self.c.post(f"/discover/conversations/{cid}/messages", json={"message": text}, headers=self.H(user=user))
            self.assertEqual(r.status_code, 200, r.text)
        return user, rec, cid

    def cands(self, cid, **kw):
        return self.c.get(f"/discover/conversations/{cid}/memory", headers=self.H(**kw))

    def save(self, cid, kind, text, candidate_id=None, **kw):
        body = {"kind": kind, "text": text, **({"candidate_id": candidate_id} if candidate_id else {})}
        return self.c.post(f"/discover/conversations/{cid}/memory", json=body, headers=self.H(**kw))

    def dismiss(self, cid, **body):
        kw = {k: body.pop(k) for k in ("user", "anon", "csrf") if k in body}
        return self.c.post(f"/discover/conversations/{cid}/memory/dismiss", json=body, headers=self.H(**kw))

    def pairs(self, review):
        return {(c["kind"], c["text"]) for c in review["candidates"]}

    def memories(self, user, rec):
        return [(m["kind"], m["text"]) for m in self.acc.list_memories(user["id"], rec["id"])]


class ProposalTests(LearningBase):
    def test_candidates_need_a_login_and_a_chosen_recipient(self):
        user = self.user()
        cid = self.start(user=user)["conversation_id"]
        self.assertEqual(self.cands(cid).status_code, 401)
        self.assertEqual(self.cands(cid, user={"token": "not-a-session", "csrf": "x"}).status_code, 401)
        r = self.cands(cid, user=user)  # signed in, but no recipient chosen for this conversation
        self.assertEqual((r.status_code, r.json()), (200, {"available": False, "reason": "no_profile"}))

    def test_explicit_preferences_are_proposed_and_temporary_or_inferred_ones_are_not(self):
        user, rec, cid = self.converse(say=[self.TALK, "birthday gift under 2000", "I think she probably enjoys hiking", "nothing in jewellery"])
        r = self.cands(cid, user=user)
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(self.pairs(body), {("likes", "gardening"), ("style", "handmade"), ("dislikes", "strong fragrances")})
        self.assertNotIn("hiking", json.dumps(body["candidates"]))
        self.assertNotIn("jewellery", json.dumps(body["candidates"]))
        self.assertNotIn("2000", json.dumps(body["candidates"]))
        # the three kinds of information are kept apart: new proposals, already saved, and this-gift-only instructions
        self.assertTrue({"Budget: Up to ₹2,000", "Occasion: birthday", "Avoiding for now: jewellery"} <= set(body["temporary"]))
        self.assertEqual(body["already_saved"], [])
        self.assertEqual(body["label"], "Mum")
        self.assertEqual(body["memory"], {"consent": True, "recipient_enabled": True, "enabled": True})
        c = next(x for x in body["candidates"] if x["text"] == "gardening")
        self.assertEqual((c["source"], c["evidence"], c["needs_edit"]), ("said", "She loves gardening", False))

    def test_asking_for_proposals_saves_nothing(self):
        user, rec, cid = self.converse()
        for _ in range(3):
            self.assertEqual(self.cands(cid, user=user).status_code, 200)
        self.assertEqual(self.memories(user, rec), [])
        self.assertEqual(self.sql("SELECT COUNT(*) FROM audit_log WHERE action = 'recipient_memory_learned'")[0][0], 0)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM recipient_memories")[0][0], 0)

    def test_already_saved_preferences_are_listed_separately_and_never_proposed_again(self):
        user, rec, cid = self.converse(memories=[("likes", "gardening"), ("dislikes", "strong fragrances")])
        body = self.cands(cid, user=user).json()
        self.assertEqual(self.pairs(body), {("style", "handmade")})
        self.assertEqual({(m["kind"], m["text"]) for m in body["already_saved"]}, {("likes", "gardening"), ("dislikes", "strong fragrances")})

    def test_a_contradiction_of_something_saved_is_held_back_not_offered(self):
        user, rec, cid = self.converse(memories=[("likes", "gardening")], say=["She hates gardening. She loves tea."])
        body = self.cands(cid, user=user).json()
        self.assertEqual(self.pairs(body), {("likes", "tea")})
        self.assertEqual(body["conflicts"], [{"text": "gardening", "kind": "dislikes", "saved_kind": "likes"}])

    def test_health_details_are_never_proposed_and_the_person_is_told_one_was_held_back(self):
        user, rec, cid = self.converse(say=["She loves gardening. She is allergic to peanuts."])
        body = self.cands(cid, user=user).json()
        self.assertEqual(self.pairs(body), {("likes", "gardening")})
        self.assertEqual(body["skipped_sensitive"], 1)
        # Never proposed, never offered for saving. (The brief's own existing exclusion for THIS search may still be echoed under
        # "for this gift only"; that is the conversation's state, not memory.)
        for part in ("candidates", "conflicts", "already_saved"):
            self.assertNotIn("peanut", json.dumps(body[part]))
        self.assertEqual(self.save(cid, "dislikes", "peanuts, allergic", user=user).status_code, 422)

    def test_an_answer_to_what_do_they_enjoy_is_proposed(self):
        user = self.user()
        rec = self.recipient(user["id"], memories=[])
        cid = self.start(user=user)["conversation_id"]
        self.use(cid, rec["id"], user=user)

        def say(text):
            return self.c.post(f"/discover/conversations/{cid}/messages", json={"message": text}, headers=self.H(user=user)).json()

        self.assertEqual(say("skip")["question"]["field"], "budget")  # GiftBro asked for the occasion; skipped
        reply = say("under 2000")
        self.assertEqual(reply["question"]["field"], "interests")  # a skipped occasion alone is not enough: it asks what they enjoy
        self.assertEqual(self.cands(cid, user=user).json()["candidates"], [])
        say("Reading and cooking")  # a direct answer about the recipient
        body = self.cands(cid, user=user).json()
        self.assertEqual(self.pairs(body), {("likes", "reading"), ("likes", "cooking")})
        self.assertEqual({c["source"] for c in body["candidates"]}, {"answered"})
        self.assertIn("What do they enjoy?", body["candidates"][0]["evidence"])

    def test_memory_off_means_no_proposals_and_the_reason(self):
        user, rec, cid = self.converse(memory=False)  # no consent, memory off for the recipient
        body = self.cands(cid, user=user).json()
        self.assertEqual((body["candidates"], body["already_saved"], body["memory"]["enabled"]), ([], [], False))
        self.assertIn("memory is switched on", body["note"])


class ApprovalTests(LearningBase):
    def test_approving_a_proposal_saves_exactly_that_and_nothing_else(self):
        user, rec, cid = self.converse()
        proposals = self.cands(cid, user=user).json()
        c = next(x for x in proposals["candidates"] if x["text"] == "gardening")
        r = self.save(cid, c["kind"], c["text"], c["id"], user=user)
        self.assertEqual(r.status_code, 200, r.text)
        out = r.json()
        self.assertEqual(out["saved"], {"kind": "likes", "text": "gardening"})
        self.assertEqual(self.memories(user, rec), [("likes", "gardening")])  # the other two proposals were NOT saved
        self.assertEqual(self.pairs(out["review"]), {("style", "handmade"), ("dislikes", "strong fragrances")})
        self.assertEqual([(m["kind"], m["text"]) for m in out["review"]["already_saved"]], [("likes", "gardening")])
        self.assertIn("gardening", out["profile"]["interests"])  # the profile card now lists it, truthfully, as saved
        self.assertEqual(self.pairs(self.cands(cid, user=user).json()), {("style", "handmade"), ("dislikes", "strong fragrances")})
        self.assertEqual(self.sql("SELECT action, object_type, object_id, meta FROM audit_log WHERE action = 'recipient_memory_learned'"),
                         [("recipient_memory_learned", "recipient", rec["id"], None)])  # an action, never the content

    def test_an_edited_proposal_is_saved_as_edited_and_the_original_is_not_offered_again(self):
        user, rec, cid = self.converse()
        c = next(x for x in self.cands(cid, user=user).json()["candidates"] if x["text"] == "strong fragrances")
        r = self.save(cid, "dislikes", "  Perfume!! ", c["id"], user=user)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.memories(user, rec), [("dislikes", "perfume")])
        self.assertNotIn("strong fragrances", self.pairs(self.cands(cid, user=user).json()) and {t for _, t in self.pairs(self.cands(cid, user=user).json())})

    def test_a_proposal_the_person_rewrote_to_something_else_entirely_is_still_just_their_choice(self):
        user, rec, cid = self.converse()
        self.assertEqual(self.save(cid, "likes", "watercolour painting", user=user).status_code, 200)  # written by the person, not proposed
        self.assertEqual(self.memories(user, rec), [("likes", "watercolour painting")])

    def test_rejecting_a_proposal_saves_nothing_and_it_is_not_offered_again(self):
        user, rec, cid = self.converse()
        c = next(x for x in self.cands(cid, user=user).json()["candidates"] if x["text"] == "handmade")
        r = self.dismiss(cid, candidate_id=c["id"], user=user)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.pairs(r.json()), {("likes", "gardening"), ("dislikes", "strong fragrances")})
        self.assertEqual(self.memories(user, rec), [])
        self.assertNotIn(("style", "handmade"), self.pairs(self.cands(cid, user=user).json()))

    def test_dismissing_the_whole_section_hides_every_proposal_and_saves_nothing(self):
        user, rec, cid = self.converse()
        r = self.dismiss(cid, dismiss_all=True, user=user)
        self.assertEqual((r.status_code, r.json()["candidates"], r.json()["dismissed"]), (200, [], True))
        self.assertEqual(self.cands(cid, user=user).json()["candidates"], [])
        self.assertEqual(self.memories(user, rec), [])
        # and a proposal that comes up later in the same conversation is also held back: the person said "not now"
        self.c.post(f"/discover/conversations/{cid}/messages", json={"message": "she also loves cooking"}, headers=self.H(user=user))
        self.assertEqual(self.cands(cid, user=user).json()["candidates"], [])

    def test_dismiss_needs_exactly_one_of_a_proposal_or_everything(self):
        user, rec, cid = self.converse()
        for body in ({}, {"dismiss_all": False}, {"candidate_id": "0123456789ab", "dismiss_all": True}, {"candidate_id": "XYZ"}, {"candidate_id": "0123456789ab", "x": 1}):
            self.assertEqual(self.dismiss(cid, user=user, **body).status_code, 422, body)

    def test_duplicates_are_refused_and_existing_memory_is_never_changed(self):
        user, rec, cid = self.converse(memories=[("likes", "gardening, reading")])
        before = self.sql("SELECT id, kind, text, created_at, updated_at FROM recipient_memories")
        for text in ("gardening", "Reading", " GARDENING!"):
            r = self.save(cid, "likes", text, user=user)
            self.assertEqual((r.status_code, r.json()["code"]), (409, "duplicate"), text)
        r = self.save(cid, "dislikes", "gardening", user=user)
        self.assertEqual((r.status_code, r.json()["code"]), (409, "conflict"))
        self.assertEqual(self.sql("SELECT id, kind, text, created_at, updated_at FROM recipient_memories"), before)  # untouched, byte for byte
        self.assertEqual(self.save(cid, "likes", "cooking", user=user).status_code, 200)  # something genuinely new is fine
        self.assertEqual(len(self.sql("SELECT id FROM recipient_memories")), 2)
        self.assertEqual(self.sql("SELECT id, text FROM recipient_memories WHERE id = ?", before[0][0])[0][1], "gardening, reading")

    def test_saving_twice_never_creates_two_rows(self):
        user, rec, cid = self.converse()
        self.assertEqual(self.save(cid, "likes", "gardening", user=user).status_code, 200)
        self.assertEqual(self.save(cid, "likes", "gardening", user=user).status_code, 409)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM recipient_memories")[0][0], 1)

    def test_only_the_learnable_kinds_and_clean_text_can_be_saved(self):
        user, rec, cid = self.converse()
        cases = [({"kind": "allergy", "text": "peanuts"}, 422, None), ({"kind": "note", "text": "private"}, 422, None),
                 ({"kind": "likes", "text": "peanut allergy"}, 422, "sensitive"), ({"kind": "dislikes", "text": "her medication"}, 422, "sensitive"),
                 ({"kind": "style", "text": "shiny"}, 422, "invalid_style"), ({"kind": "likes", "text": "one two three four five six"}, 422, "too_long"),
                 ({"kind": "likes", "text": "!!!"}, 422, "invalid_text"), ({"kind": "likes", "text": ""}, 422, None), ({"kind": "likes"}, 422, None)]
        for body, status, code in cases:
            r = self.c.post(f"/discover/conversations/{cid}/memory", json=body, headers=self.H(user=user))
            self.assertEqual(r.status_code, status, body)
            if code:
                self.assertEqual(r.json()["code"], code, body)
        self.assertEqual(self.memories(user, rec), [])
        # the account layer enforces the same rules on its own, whatever any caller does
        for kind, text in (("allergy", "peanuts"), ("note", "x"), ("likes", "gluten free")):
            with self.assertRaises(Exception):
                self.acc.add_memory(user["id"], rec["id"], kind, text, learned=True)
        self.assertEqual(self.memories(user, rec), [])

    def test_the_person_can_keep_a_style_only_if_gift_understands_it(self):
        user, rec, cid = self.converse()
        self.assertEqual(self.save(cid, "style", "We like handmade things", user=user).status_code, 200)
        self.assertEqual(self.memories(user, rec), [("style", "handmade")])

    def test_the_profile_card_and_a_resumed_page_show_the_new_memory_as_saved(self):
        user, rec, cid = self.converse()
        self.save(cid, "likes", "gardening", user=user)
        got = self.resume(cid, user=user).json()
        self.assertIn("gardening", got["turn"]["profile"]["interests"])

    def test_the_conversation_must_have_a_chosen_recipient(self):
        user = self.user()
        self.recipient(user["id"])
        cid = self.start(user=user)["conversation_id"]
        for r in (self.save(cid, "likes", "gardening", user=user), self.dismiss(cid, dismiss_all=True, user=user)):
            self.assertEqual((r.status_code, r.json()["code"]), (409, "no_profile"))


class ConsentTests(LearningBase):
    def test_both_consents_are_enforced_when_saving(self):
        user, rec, cid = self.converse()
        self.sql("UPDATE consents SET granted = 0 WHERE user_id = ? AND kind = 'memory'", user["id"])  # account consent off, rows still there
        r = self.save(cid, "likes", "cooking", user=user)
        self.assertEqual((r.status_code, r.json()["code"]), (409, "memory_disabled"))
        body = self.cands(cid, user=user).json()
        self.assertEqual((body["candidates"], body["memory"]["enabled"]), ([], False))
        self.sql("UPDATE consents SET granted = 1 WHERE user_id = ? AND kind = 'memory'", user["id"])
        self.sql("UPDATE recipients SET memory_enabled = 0 WHERE id = ?", rec["id"])  # recipient switch off
        r = self.save(cid, "likes", "cooking", user=user)
        self.assertEqual((r.status_code, r.json()["code"]), (409, "memory_disabled"))
        self.assertEqual(self.sql("SELECT COUNT(*) FROM recipient_memories")[0][0], 0)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM audit_log WHERE action = 'recipient_memory_learned'")[0][0], 0)

    def test_withdrawing_consent_still_erases_memory_and_forgets_the_conversation(self):
        user, rec, cid = self.converse()
        self.assertEqual(self.save(cid, "likes", "gardening", user=user).status_code, 200)
        self.acc.set_consent(user["id"], "memory", False)  # the existing behaviour: erase memory, forget conversations that used it
        self.assertEqual(self.sql("SELECT COUNT(*) FROM recipient_memories")[0][0], 0)
        self.assertEqual(self.cands(cid, user=user).status_code, 404)
        self.assertEqual(self.save(cid, "likes", "cooking", user=user).status_code, 404)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM recipient_memories")[0][0], 0)

    def test_turning_a_recipients_memory_off_erases_learned_memory_too(self):
        user, rec, cid = self.converse()
        self.save(cid, "likes", "gardening", user=user)
        self.acc.update_recipient(user["id"], rec["id"], {"memory_enabled": False})
        self.assertEqual(self.sql("SELECT COUNT(*) FROM recipient_memories")[0][0], 0)


class IsolationTests(LearningBase):
    def test_another_account_cannot_read_save_or_dismiss(self):
        user, rec, cid = self.converse()
        other = self.user("intruder@example.com")
        other_rec = self.recipient(other["id"], name="Their Mum")
        theirs_before = self.memories(other, other_rec)  # they have memories of their own: it must stay exactly as it is
        self.assertTrue(theirs_before)
        missing = self.cands("m" * 43, user=other).json()
        for label, r in {"read": self.cands(cid, user=other), "save": self.save(cid, "likes", "cooking", user=other),
                         "dismiss": self.dismiss(cid, dismiss_all=True, user=other)}.items():
            with self.subTest(label):
                self.assertEqual(r.status_code, 404)
                self.assertEqual(r.json(), missing)  # identical to a conversation that does not exist
                self.assertNotIn("gardening", r.text)
        self.assertEqual(self.memories(user, rec), [])  # unchanged: nothing was written
        self.assertEqual(self.memories(other, other_rec), theirs_before)  # nothing was written to ANY recipient
        self.assertFalse(self.state(cid).memory_section_dismissed)

    def test_another_browser_session_and_a_signed_out_caller_cannot_use_it(self):
        user, rec, cid = self.converse()
        for label, r in {"other browser": self.cands(cid, user=user, anon=B_SID), "other browser save": self.save(cid, "likes", "cooking", user=user, anon=B_SID),
                         "no login": self.cands(cid), "no login save": self.save(cid, "likes", "cooking")}.items():
            with self.subTest(label):
                self.assertIn(r.status_code, (401, 404))
                self.assertNotIn("gardening", r.text)
        self.assertEqual(self.memories(user, rec), [])

    def test_the_recipient_and_account_are_never_client_chosen(self):
        user, rec, cid = self.converse()
        other = self.user("victim@example.com")
        victim = self.recipient(other["id"], name="Victims Mum")
        victim_before = self.memories(other, victim)
        mine_before = self.memories(user, rec)
        for extra in ({"recipient_id": victim["id"]}, {"user_id": other["id"]}, {"account_id": other["id"]}, {"recipient": {"id": victim["id"]}}):
            r = self.c.post(f"/discover/conversations/{cid}/memory", json={"kind": "likes", "text": "cooking", **extra}, headers=self.H(user=user))
            self.assertEqual(r.status_code, 422, extra)
        h = self.H(user=user)
        h.update({"X-GiftBro-User": other["id"], "X-User-Id": other["id"]})
        r = self.c.post(f"/discover/conversations/{cid}/memory?user_id={other['id']}&recipient_id={victim['id']}", json={"kind": "likes", "text": "cooking"}, headers=h)
        self.assertEqual(r.status_code, 200)  # judged as the verified account, writing to the conversation's own recipient
        self.assertEqual(self.memories(user, rec), mine_before + [("likes", "cooking")])
        self.assertEqual(self.memories(other, victim), victim_before)  # the other account's recipient is untouched

    def test_the_csrf_token_is_required_for_every_write_but_not_for_reading(self):
        user, rec, cid = self.converse()
        for csrf in (False, "wrong-token"):
            self.assertEqual(self.save(cid, "likes", "cooking", user=user, csrf=csrf).status_code, 403)
            self.assertEqual(self.dismiss(cid, dismiss_all=True, user=user, csrf=csrf).status_code, 403)
        self.assertEqual(self.memories(user, rec), [])
        self.assertFalse(self.state(cid).memory_section_dismissed)
        self.assertEqual(self.cands(cid, user=user, csrf=False).status_code, 200)

    def test_the_api_key_is_still_required(self):
        user, rec, cid = self.converse()
        self.assertEqual(self.c.get(f"/discover/conversations/{cid}/memory", headers=self.H(user=user, key=False)).status_code, 401)

    def test_proposals_are_not_exposed_anywhere_else(self):
        user, rec, cid = self.converse()
        anon = self.start(anon=B_SID)
        public = [json.dumps(anon), self.c.get("/discover/providers", headers=self.H(anon=B_SID)).text, self.c.get("/health").text,
                  self.resume(anon["conversation_id"], anon=B_SID).text]
        for text in public:
            for word in ("candidates", "strong fragrances", "already_saved", "skipped_sensitive"):
                self.assertNotIn(word, text)
        owner = self.resume(cid, user=user).text  # even the owner's resume does not carry proposals: they are computed on request
        for word in ("candidates", "already_saved", "skipped_sensitive", "temporary"):
            self.assertNotIn(f'"{word}"', owner)


class PrivacyTests(LearningBase):
    def test_no_personal_text_reaches_the_logs(self):
        records: list[str] = []

        class Capture(logging.Handler):
            def emit(self, record):
                records.append(record.getMessage() + " " + str(record.args))

        h, root = Capture(level=logging.DEBUG), logging.getLogger()
        old = root.level
        root.addHandler(h)
        root.setLevel(logging.DEBUG)
        try:
            user, rec, cid = self.converse(say=[f"She loves {MARKER}-hobby. She doesn't like {MARKER}-dislike. She prefers handmade gifts."])
            body = self.cands(cid, user=user).json()
            self.assertTrue(body["candidates"])
            self.save(cid, "likes", f"{MARKER}-hobby", user=user)
            self.save(cid, "likes", f"{MARKER}-hobby", user=user)  # a duplicate: an error path
            self.save(cid, "likes", "peanut allergy", user=user)  # a refused one
            self.dismiss(cid, dismiss_all=True, user=user)
            self.cands(cid, user=self.user("log.intruder@example.com"))
        finally:
            root.removeHandler(h)
            root.setLevel(old)
        joined = "\n".join(records)
        for secret in (MARKER, "peanut", "strong fragrances", rec["id"], user["id"], user["token"], user["csrf"], "log.intruder@example.com"):
            self.assertNotIn(secret, joined, secret)

    def test_no_model_is_called_to_extract_or_process_memory(self):
        calls: list[str] = []

        def boom(*a, **k):
            calls.append("model")
            raise AssertionError("memory must never reach a model")

        import discovery.llm as llm
        orig = (llm.generate_json, llm.extract_requirement, llm.plan_queries)
        llm.generate_json = llm.extract_requirement = llm.plan_queries = boom
        self.routes.service = DiscoveryService(providers=[self.catalog], llm_extract=boom, llm_plan=boom)
        try:
            user, rec, cid = self.converse()
            self.cands(cid, user=user)
            self.save(cid, "likes", "gardening", user=user)
            self.dismiss(cid, dismiss_all=True, user=user)
            self.c.post(f"/discover/conversations/{cid}/messages", json={"message": "birthday gift under 2000, hmm what would be a really thoughtful thing"}, headers=self.H(user=user))
        finally:
            llm.generate_json, llm.extract_requirement, llm.plan_queries = orig
        self.assertEqual(calls, [])


class FutureDiscoveryTests(LearningBase):
    def test_approved_preferences_shape_the_next_conversation(self):
        titles = TITLES + ["Fixture Handmade Gardening Planter", "Fixture Minimalist Desk Organiser"]
        self.routes.service = DiscoveryService(providers=[Catalog(titles)], **NO_LLM)
        user, rec, cid = self.converse()
        for kind, text in (("likes", "gardening"), ("dislikes", "strong fragrances"), ("style", "handmade")):
            self.assertEqual(self.save(cid, kind, text, user=user).status_code, 200)
        # a brand-new conversation, with the same profile chosen again
        cid2 = self.start(user=user)["conversation_id"]
        out = self.use(cid2, rec["id"], user=user).json()
        r = out["requirement"]
        self.assertEqual((r["interests"], r["excluded_categories"], r["gift_style"]), (["gardening"], ["scents"], ["practical", "handmade"]))
        said = self.c.post(f"/discover/conversations/{cid2}/messages", json={"message": "birthday gift under 3000"}, headers=self.H(user=user)).json()
        self.assertTrue(said["recommendations"])
        for p in said["recommendations"]:
            self.assertNotRegex(p["product"]["title"], re.compile(r"scent|perfume|aroma|incense", re.I))  # the saved dislike filters products
        for i in said["ideas"]:
            self.assertNotRegex(i["title"], re.compile(r"scent|perfume|aroma|incense|candle", re.I))  # ... and generated ideas
        ideas = " ".join(x for i in said["ideas"] for x in i["reasons"])
        products = " ".join(x for p in said["recommendations"] for x in p["reasons"])
        self.assertIn("Mum's saved interest in gardening", ideas)
        self.assertIn("Mum's saved interest in gardening", products)
        self.assertIn("Mum's saved handmade preference", ideas + " " + products)  # ranking and ideas use the saved style

    def test_the_current_request_always_wins_over_an_older_preference(self):
        user, rec, cid = self.converse(memories=[("style", "handmade")], say=["birthday gift under 3000"])
        turn = self.resume(cid, user=user).json()["turn"]
        self.assertIn("handmade", turn["requirement"]["gift_style"])  # the saved preference applies by default
        self.assertIn("Mum's saved handmade preference", " ".join(x for i in turn["ideas"] for x in i["reasons"]))
        said = self.c.post(f"/discover/conversations/{cid}/messages", headers=self.H(user=user),
                           json={"message": "Find something modern and minimalist, even if it isn't handmade"}).json()
        style = said["requirement"]["gift_style"]
        self.assertIn("minimalist", style)
        self.assertNotIn("handmade", style)  # the current instruction overrides the saved preference
        self.assertEqual(said["profile"]["overridden"], ["style: handmade"])  # and the card says so, rather than silently dropping it
        self.assertNotIn("handmade", " ".join(x for i in said["ideas"] for x in i["reasons"]).lower())
        self.assertNotIn("handmade", " ".join(x for p in said["recommendations"] for x in p["reasons"]).lower())
        # asking for it again brings it back, and the note goes away
        again = self.c.post(f"/discover/conversations/{cid}/messages", json={"message": "actually handmade would be lovely"}, headers=self.H(user=user)).json()
        self.assertIn("handmade", again["requirement"]["gift_style"])
        self.assertEqual(again["profile"]["overridden"], [])

    def test_a_different_style_request_sets_a_saved_style_preference_aside_but_not_a_saved_trait(self):
        user, rec, cid = self.converse(memories=[("style", "handmade")], say=["birthday gift under 3000"])
        said = self.c.post(f"/discover/conversations/{cid}/messages", json={"message": "something minimalist please"}, headers=self.H(user=user)).json()
        style = said["requirement"]["gift_style"]
        self.assertEqual(sorted(style), ["minimalist", "practical"])  # handmade (a saved preference) set aside; practical (a saved trait) kept
        self.assertEqual(said["profile"]["overridden"], ["style: handmade"])

    def test_without_a_current_style_request_the_saved_style_still_applies(self):
        user, rec, cid = self.converse(memories=[("style", "handmade")], say=["birthday gift under 3000"])
        said = self.c.post(f"/discover/conversations/{cid}/messages", json={"message": "make it under 2500"}, headers=self.H(user=user)).json()
        self.assertIn("handmade", said["requirement"]["gift_style"])
        self.assertEqual(said["profile"]["overridden"], [])

    def test_a_current_instruction_never_removes_a_saved_dislike_or_interest(self):
        user, rec, cid = self.converse(memories=[("likes", "gardening"), ("dislikes", "strong fragrances"), ("style", "handmade")], say=["birthday gift under 3000"])
        said = self.c.post(f"/discover/conversations/{cid}/messages", json={"message": "something modern and minimalist"}, headers=self.H(user=user)).json()
        self.assertEqual(said["requirement"]["interests"], ["gardening"])
        self.assertEqual(said["requirement"]["excluded_categories"], ["scents"])


if __name__ == "__main__":
    unittest.main()
