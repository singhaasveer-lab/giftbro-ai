"""accounts.textnorm: behaviour is unchanged from the original regular expressions, and no input can make it slow.

Run: python -m unittest tests.test_textnorm -v
"""
import random
import re
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from accounts import textnorm  # noqa: E402


# The original implementation, kept only as the reference the new one must agree with.
def old_clean(text, limit=60):
    no_tags = re.sub(r"<[^>]*>", " ", text or "")
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s'&-]", " ", no_tags)).strip()[:limit]


def old_pieces(text):
    raw = re.split(r"\s*(?:,|;|/|&|\band\b|\bor\b)\s*", text or "", flags=re.I)
    out = []
    for p in raw:
        p = old_clean(p).lower()
        if p and p not in out:
            out.append(p)
    return out[: textnorm.MAX_PIECES]


class Behaviour(unittest.TestCase):
    def test_normal_inputs(self):
        self.assertEqual(textnorm.clean("  Dev's <b>Cool</b>   mug!! "), "Dev's Cool mug")
        self.assertEqual(textnorm.clean("a<script>alert(1)</script>b"), "a alert 1 b")
        self.assertEqual(textnorm.pieces("Gardening, reading and cooking"), ["gardening", "reading", "cooking"])
        self.assertEqual(textnorm.pieces("tea; coffee / chai & biscuits or cake"), ["tea", "coffee", "chai", "biscuits", "cake"])
        self.assertEqual(textnorm.pieces("Brandy and sandals"), ["brandy", "sandals"])  # "and" inside a word is not a separator

    def test_empty_and_none(self):
        for empty in ("", None, "   ", "<>", ",,,"):
            self.assertEqual(textnorm.clean(empty), "")
            self.assertEqual(textnorm.pieces(empty), [])

    def test_limits(self):
        self.assertEqual(len(textnorm.clean("word " * 100, 60)), 60)
        self.assertEqual(len(textnorm.pieces(", ".join(f"item{i}" for i in range(30)))), textnorm.MAX_PIECES)
        self.assertEqual(textnorm.pieces("tea, TEA, Tea"), ["tea"])

    def test_unicode_and_hindi(self):
        self.assertEqual(textnorm.clean("किताबें  पढ़ना"), "किताबें पढ़ना")
        # Hindi vowel signs are combining marks. The original pattern removed them ("किताबें" became "क त ब"); they are now kept.
        self.assertEqual(textnorm.pieces("किताबें, चाय और संगीत"), ["किताबें", "चाय और संगीत"])  # Hindi "और" is not an ASCII-word separator
        self.assertEqual(textnorm.pieces("चाय, कॉफ़ी; mithai aur chai, tea and café"), ["चाय", "कॉफ़ी", "mithai aur chai", "tea", "café"])
        self.assertEqual(textnorm.clean("<b>पढ़ना</b>, पुस्तकें!"), "पढ़ना पुस्तकें")
        self.assertEqual(textnorm.clean("naïve café – 😀 ☕ ünïcode"), old_clean("naïve café – 😀 ☕ ünïcode"))
        self.assertEqual(textnorm.clean("a b　c d"), "a b c d")  # Unicode spaces collapse as before

    def test_unclosed_and_odd_tags(self):
        for s in ("a < b", "x <y", "<<>>", "<a><b", "5 > 3 < 4", "<", ">", "<a\nb>c"):
            self.assertEqual(textnorm.clean(s), old_clean(s), s)

    def test_sensitive_detection_is_unchanged(self):
        self.assertTrue(textnorm.is_sensitive("Peanut allergy"))
        self.assertFalse(textnorm.is_sensitive("gardening"))

    def test_agrees_with_the_original_on_random_text(self):
        rng = random.Random(7)
        alphabet = list("ab c,;/&<>'-_ \t\n.!") + ["and", " or ", "और", "é", "😀", " ", "<b>", "</b>"]
        for _ in range(4000):
            s = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 40)))
            self.assertEqual(textnorm.clean(s), old_clean(s), repr(s))
            self.assertEqual(textnorm.clean(s, 15), old_clean(s, 15), repr(s))
            self.assertEqual(textnorm.pieces(s), old_pieces(s), repr(s))


class Bounded(unittest.TestCase):
    """Each input is the shape that made the old patterns quadratic. 200,000 characters used to take many seconds; now it is milliseconds."""
    N = 200_000
    BUDGET = 1.0  # seconds; generous for a slow CI machine, far below the old behaviour

    def timed(self, fn, text):
        start = time.perf_counter()
        fn(text)
        return time.perf_counter() - start

    def test_adversarial_inputs_finish_quickly(self):
        cases = {
            "unclosed tags": "<" * self.N,
            "unclosed tags with words": "<a " * (self.N // 3),
            "many closed tags": "<a>" * (self.N // 3),
            "whitespace only": " " * self.N,
            "whitespace then word": " " * self.N + "x",
            "tabs and newlines": "\t\n" * (self.N // 2) + "z",
            "separators": "," * self.N,
            "and/or chain": "and or " * (self.N // 7),
            "almost and": "an" * (self.N // 2),
            "punctuation": "!@#$%^*()" * (self.N // 9),
            "unicode spaces": " 　" * (self.N // 2) + "x",
            "hindi": "चाय और " * (self.N // 7),
            "emoji": "😀" * self.N,
            "ampersands": "&" * self.N,
        }
        for name, text in cases.items():
            for fn in (textnorm.clean, textnorm.pieces, textnorm.is_sensitive):
                took = self.timed(fn, text)
                self.assertLess(took, self.BUDGET, f"{fn.__name__} on {name}: {took:.2f}s")

    def test_long_input_is_cut_before_any_matching(self):
        self.assertEqual(textnorm.clean("a" * 50_000, 20), "a" * 20)
        self.assertEqual(textnorm.pieces("x, " * 50_000), ["x"])
        # content beyond the bound is not read at all
        self.assertEqual(textnorm.pieces("tea" + " " * textnorm.MAX_INPUT + ", coffee"), ["tea"])


if __name__ == "__main__":
    unittest.main()
