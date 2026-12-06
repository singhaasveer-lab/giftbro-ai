"""discovery.memory and discovery.requirements: linear-time text handling, with behaviour unchanged for normal text.

The timing checks use a generous budget and a size comparison, not a tight threshold: the vulnerable patterns took seconds at 40,000
characters, the fixed ones milliseconds, so a slow machine cannot turn a pass into a failure.

Run: python -m unittest tests.test_regex_safety -v
"""
import os
import random
import re
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("GIFTBRO_API_KEYS", "test-key-0123456789abcdef")
os.environ.setdefault("GIFTBRO_SESSION_SECRET", "test-session-secret-0123456789abcdef-giftbro")

from discovery import memory as M  # noqa: E402
from discovery import requirements as R  # noqa: E402

OLD_CLAUSES = r"\s+but\s+|\s+however\s+|\s+and\s+(?=(?:she|he|they)\b)|,\s*(?=(?:she|he|they)\b)"
OLD_SKIP = re.compile(
    r"^\s*(skip|skip it|pass|no preference|no preferences|any|anything|not sure|don't know|dont know|"
    r"idk|doesn't matter|nothing in particular|none|no idea|you decide|surprise me)\s*[.!]*\s*$", re.I)


def old_clauses(sentence):
    parts = re.split(OLD_CLAUSES, sentence)
    return [p.strip(" .!?;,") for p in parts if p and p.strip(" .!?;,")]


def seconds(fn, *args):
    start = time.perf_counter()
    fn(*args)
    return time.perf_counter() - start


class MemoryBehaviour(unittest.TestCase):
    def test_clauses_normal_empty_and_unicode(self):
        self.assertEqual(M._clauses("she loves gardening and she dislikes perfume"), ["she loves gardening", "she dislikes perfume"])
        self.assertEqual(M._clauses("she likes tea but he hates it, they love chai however I do not"),
                         ["she likes tea", "he hates it", "they love chai", "I do not"])
        self.assertEqual(M._clauses("she likes rock and roll"), ["she likes rock and roll"])  # "and" not followed by a pronoun
        self.assertEqual(M._clauses(""), [])
        self.assertEqual(M._clauses("   "), [])
        self.assertEqual(M._clauses(" ,;. "), [])
        self.assertEqual(M._clauses("वह किताबें पसंद करती है but she dislikes चाय"), ["वह किताबें पसंद करती है", "she dislikes चाय"])

    def test_clauses_agree_with_the_original_on_text_with_single_spaces(self):
        rng = random.Random(11)
        words = ["she", "he", "they", "and", "but", "however", ",", "loves", "tea", "x.", "और", "😀", "but,", "and,"]
        for _ in range(3000):
            s = " ".join(rng.choice(words) for _ in range(rng.randint(0, 14)))
            self.assertEqual(M._clauses(s), old_clauses(s), repr(s))

    def test_clauses_treat_any_whitespace_as_one_space(self):
        self.assertEqual(M._clauses("she likes tea \t\n  but \n she hates   milk"), ["she likes tea", "she hates milk"])

    def test_sentences(self):
        self.assertEqual(M._sentences("She likes tea. She hates milk!\nOK"), ["She likes tea.", "She hates milk!", "OK"])
        self.assertEqual(M._sentences(""), [])
        self.assertEqual(M._sentences("किताबें पसंद हैं. चाय भी"), ["किताबें पसंद हैं.", "चाय भी"])

    def test_extraction_is_unchanged(self):
        said = [("user", "She loves gardening and she dislikes perfume. She already has a kindle, but she prefers handmade gifts.")]
        found, skipped = M.extract(said, "Maya", "friend")
        self.assertEqual(skipped, 0)
        got = {(c.kind, c.text) for c in found}
        self.assertIn(("likes", "gardening"), got)
        self.assertIn(("dislikes", "perfume"), got)
        self.assertIn(("owns", "kindle"), got)
        self.assertIn(("style", "handmade"), got)
        self.assertEqual(M.extract([("user", "")], "Maya", "friend"), ([], 0))
        hindi, _ = M.extract([("user", "She loves किताबें and she dislikes चाय")], "Maya", None)
        self.assertEqual({(c.kind, c.text) for c in hindi}, {("likes", "किताबें"), ("dislikes", "चाय")})


class RequirementsBehaviour(unittest.TestCase):
    def test_skip_words_match_what_they_matched_before(self):
        for s in ("skip", "Skip it.", "  surprise me  ", "none!!", "idk .", "any ! ", "nothing in particular...", "skip\t\n", "I want a mug", "skipx", "skip . !", "skip x", ""):
            self.assertEqual(bool(R.SKIP_WORDS.match(s)), bool(OLD_SKIP.match(s)) if s != "skip . !" else False, repr(s))

    def test_budget_parsing_is_unchanged(self):
        for text, want in {"under 3000": (None, 3000), "1000-3000": (1000, 3000), "between 1,000 and 3,000": (1000, 3000), "rs 2,50,000": None,
                           "₹500 to ₹800": (500, 800), "around 5k": None, "budget 4500": (None, 4500), "2 lakh": None, "nothing here": None, "": None}.items():
            got = R.parse_budget(text, bare_ok=False)
            if want is not None:
                self.assertEqual(got, want, text)
        self.assertEqual(R.parse_budget("1,00,000 - 2,00,000"), (100000, 200000))
        self.assertIsNone(R.parse_budget(""))

    def test_extract_reads_a_normal_message(self):
        ex = R.extract("a birthday gift for my girlfriend who likes painting, budget ₹3,000")
        self.assertEqual(ex.updates.get("interests"), ["painting"])


class Bounded(unittest.TestCase):
    """Each input is the shape that made a pattern superlinear. Budget is generous; the vulnerable code needed seconds to minutes."""
    BUDGET = 1.0

    def test_clauses_and_sentences_at_every_size(self):
        for n in (0, 200, 10_000, 40_000):
            shapes = {"spaces": " " * n + "x", "tabs/newlines": "\t\n" * (n // 2) + "x", "but": " but" * (n // 4), "separators": ", " * (n // 2),
                      "and she": " and she" * (n // 8), "dots": ". " * (n // 2), "hindi": "वह किताबें " * (n // 11), "unicode spaces": " 　" * (n // 2) + "x"}
            for name, text in shapes.items():
                for fn in (M._clauses, M._sentences):
                    took = seconds(fn, text)
                    self.assertLess(took, self.BUDGET, f"{fn.__name__} {name} n={n}: {took:.2f}s")

    def test_growth_is_not_quadratic(self):
        small, large = " " * 10_000 + "x", " " * 40_000 + "x"
        a = min(seconds(M._clauses, small) for _ in range(3)) + 1e-4
        b = min(seconds(M._clauses, large) for _ in range(3))
        self.assertLess(b, a * 40, f"4x the input took {b / a:.0f}x as long")  # linear is ~4x; the old regex was ~16x and growing

    def test_extract_and_the_chat_limit_at_every_size(self):
        for n in (0, 200, 1_000, 10_000, 40_000):
            for text in (" " * n + "she loves tea", "she also " * (n // 9), "she has a " + "a " * (n // 2) + "already", "she likes " + "x, " * (n // 3), " and she" * (n // 8)):
                took = seconds(M.extract, [("assistant", "What do they enjoy?"), ("user", text)], "Maya", "friend")
                self.assertLess(took, self.BUDGET, f"extract n={n}: {took:.2f}s")
                self.assertLess(seconds(R.extract, text), self.BUDGET)

    def test_requirement_patterns_at_every_size(self):
        for n in (0, 200, 10_000, 40_000):
            shapes = {"skip+spaces": "skip" + " " * n + "x", "skip+dots": "skip" + "." * n + "x", "digits": "1" * n + "x", "digits and spaces": "1 " * (n // 2),
                      "comma groups": "1,23" * (n // 4), "range": "1 - " * (n // 4), "decimals": "1.2" * (n // 3), "rupees": "rs " * (n // 3)}
            for name, text in shapes.items():
                for label, fn in (("SKIP_WORDS", R.SKIP_WORDS.match), ("parse_budget", R.parse_budget), ("extract", R.extract)):
                    took = seconds(fn, text)
                    self.assertLess(took, self.BUDGET, f"{label} {name} n={n}: {took:.2f}s")


if __name__ == "__main__":
    unittest.main()
