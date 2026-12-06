"""Requirement extraction, refinement and adaptive questioning.

Deterministic and fully testable. Gemini (see llm.py) may add structured extraction on top,
but its output is merged through the same validated path and never overrides explicit numbers.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from .schemas import Question, Requirement

MAX_QUESTIONS = 4

RELATIONSHIPS = {
    "girlfriend": "girlfriend", "gf": "girlfriend", "boyfriend": "boyfriend", "bf": "boyfriend",
    "wife": "wife", "husband": "husband", "partner": "partner", "fiance": "partner", "fiancee": "partner",
    "mom": "mother", "mum": "mother", "mother": "mother", "mummy": "mother", "amma": "mother",
    "dad": "father", "father": "father", "papa": "father", "daddy": "father",
    "sister": "sister", "brother": "brother", "bro": "brother", "sis": "sister",
    "friend": "friend", "best friend": "best friend", "bestie": "best friend",
    "colleague": "colleague", "coworker": "colleague", "co-worker": "colleague", "boss": "boss",
    "manager": "boss", "mentor": "mentor", "teacher": "teacher", "grandmother": "grandmother",
    "grandma": "grandmother", "grandfather": "grandfather", "grandpa": "grandfather",
    "daughter": "daughter", "son": "son", "uncle": "uncle", "aunt": "aunt", "cousin": "cousin",
    "neighbour": "neighbour", "neighbor": "neighbour", "classmate": "classmate", "parents": "parents",
}

OCCASIONS = {
    "birthday": "birthday", "bday": "birthday", "anniversary": "anniversary", "wedding": "wedding",
    "housewarming": "housewarming", "house warming": "housewarming", "graduation": "graduation",
    "farewell": "farewell", "valentine": "valentine's day", "valentines": "valentine's day",
    "diwali": "diwali", "raksha bandhan": "raksha bandhan", "rakhi": "raksha bandhan",
    "christmas": "christmas", "thank you": "thank you", "thanks": "thank you", "promotion": "promotion",
    "retirement": "retirement", "baby shower": "baby shower", "engagement": "engagement",
    "mother's day": "mother's day", "father's day": "father's day", "eid": "eid", "holi": "holi",
    "just because": "just because", "new job": "new job", "get well": "get well",
}

RETAILERS = {"amazon": "amazon", "flipkart": "flipkart", "myntra": "myntra", "nykaa": "nykaa"}

STYLE_CUES = {
    "romantic": "romantic", "sentimental": "sentimental", "handmade": "handmade", "hand made": "handmade",
    "artisan": "handmade", "practical": "practical", "useful": "practical", "funny": "funny",
    "quirky": "quirky", "creative": "creative", "artistic": "creative", "thoughtful": "sentimental",
    "minimal": "minimalist", "minimalist": "minimalist", "luxury": "premium",
    "classy": "classy", "personalised": "personalised", "personalized": "personalised",
    "engraved": "personalised", "customised": "personalised", "customized": "personalised",
    "eco": "eco-friendly", "sustainable": "eco-friendly", "traditional": "traditional", "trendy": "trendy",
}

EXCL_STOP = {
    "sure", "idea", "preference", "preferences", "limit", "budget", "problem", "worries", "thanks",
    "thank", "need", "particular", "specific", "restriction", "restrictions", "one", "worry", "doubt",
}

SKIP_WORDS = re.compile(
    r"^\s*(skip|skip it|pass|no preference|no preferences|any|anything|not sure|don't know|dont know|"
    r"idk|doesn't matter|nothing in particular|none|no idea|you decide|surprise me)\s*(?:[.!]+\s*)?$", re.I)  # = whitespace, optional dots, whitespace; one \s* per position, so no retry cascade

# A number starts where a run of digits starts (`(?<!\d)`) and has at most 6 comma groups. Without that, a long run of digits made the
# range pattern in parse_budget retry from every digit inside the run (quadratic and worse: seconds on a few thousand characters), and
# `(?:,\d{2,3})+` backtracked over every group count. Very long numbers still parse (and are then capped at MAX_BUDGET).
_NUM = r"((?<!\d)\d{1,3}(?:,\d{2,3}){1,6}|(?<!\d)\d+(?:\.\d+)?)"
_MULT = r"\s*(k|thousand|lakh|lac|l)?\b"
_CUR = r"(?:₹|rs\.?|inr|rupees?)\s*"


MAX_BUDGET = 10_000_000  # whole rupees: the same ceiling as `Requirement.budget_max`


def _to_int(num: str, mult: Optional[str]) -> int:
    v = float(num.replace(",", ""))
    m = (mult or "").lower()
    if m in ("k", "thousand"):
        v *= 1_000
    elif m in ("lakh", "lac", "l"):
        v *= 100_000
    return int(round(min(v, MAX_BUDGET)))  # an absurdly large amount (even one too long for a number) becomes the largest GiftBro handles


@dataclass
class Extraction:
    updates: dict = field(default_factory=dict)  # field -> value (lists are *additions*)
    remove: dict = field(default_factory=dict)  # field -> items to remove
    intents: set = field(default_factory=set)
    compare_refs: list = field(default_factory=list)
    changes: list = field(default_factory=list)
    skipped_field: Optional[str] = None


def parse_budget(text: str, bare_ok: bool = False) -> Optional[tuple[Optional[int], Optional[int]]]:
    """Return (min, max) in rupees, or None when no budget is present."""
    t = " ".join(text.lower().split())[:1000].replace("–", "-").replace("—", "-")  # a chat message is at most 1,000 characters
    # explicit range: "1000-3000", "between 1,000 and 3,000", "1000 to 3000"
    m = re.search(
        rf"(?:between\s+)?(?:{_CUR})?{_NUM}{_MULT}\s*(?:-|to|and)\s*(?:{_CUR})?{_NUM}{_MULT}", t)
    if m and (re.search(_CUR, t) or "budget" in t or "between" in t or bare_ok or m.group(2) or m.group(4)
              or "-" in t):
        lo = _to_int(m.group(1), m.group(2) or m.group(4))
        hi = _to_int(m.group(3), m.group(4))
        if lo > hi:
            lo, hi = hi, lo
        if hi >= 50:
            return lo, hi
    pat = rf"(?:{_CUR})?{_NUM}{_MULT}(\+)?"
    cue_max = re.search(rf"(?:under|below|less than|up ?to|upto|within|max(?:imum)?|at most|not more than|"
                        rf"cheaper than|around|about|approx(?:imately)?|roughly)\s*(?:{_CUR})?{_NUM}{_MULT}", t)
    if cue_max:
        return None, _to_int(cue_max.group(1), cue_max.group(2))
    cue_min = re.search(rf"(?:above|over|at least|minimum|min|more than|starting at)\s*(?:{_CUR})?{_NUM}{_MULT}", t)
    if cue_min:
        return _to_int(cue_min.group(1), cue_min.group(2)), None
    plus = re.search(rf"(?:{_CUR})?{_NUM}{_MULT}\s*\+", t)
    if plus:
        return _to_int(plus.group(1), plus.group(2)), None
    cur = re.search(rf"{_CUR}{_NUM}{_MULT}", t)
    if cur:
        return None, _to_int(cur.group(1), cur.group(2))
    kform = re.search(rf"\b{_NUM}\s*(k|thousand|lakh|lac)\b", t)
    if kform:
        return None, _to_int(kform.group(1), kform.group(2))
    if "budget" in t:
        b = re.search(rf"budget[^\d]{{0,20}}{_NUM}{_MULT}", t)
        if b:
            return None, _to_int(b.group(1), b.group(2))
    if bare_ok:
        b = re.fullmatch(rf"\s*{_NUM}{_MULT}\s*[.!]?\s*", t)
        if b:
            return None, _to_int(b.group(1), b.group(2))
    return None


# A captured phrase often runs on into the next clause ("jewellery anymore", "jewellery and find something
# under"). Items are cut at the first clause word and dropped when they start with a verb/pronoun/filler.
_TRAIL = re.compile(
    r"\b(anymore|any more|any longer|again|please|instead|though|either|preferably|ideally|under|below|above|over|"
    r"around|about|within|upto|up to|for|from|that|which|because|since|so|if|when|now|at all|too|this time|"
    r"these days|budget|rs|inr|rupees|is fine|are fine|is ok|is okay)\b.*$")
_LEAD_STRIP = re.compile(r"^(?:(?:the|a|an|any|some|her|his|their|to|into|in|more|no|not|things like|stuff like|anything in|"
                         r"anything like|like)\s+)+")
_LEAD_DROP = re.compile(
    r"^(find|show|get|give|search|look|make|keep|suggest|recommend|something|anything|everything|it|i|me|my|we|you|"
    r"your|want|need|less|than|is|are|was|be|them|those|these|this|that|sure|really|just|also|then|have|has|"
    r"gifts?|things?|stuff|items?|products?|brand|options?|ideas?)\b")


_NOT_A_THING = re.compile(
    r"\b(what|would|should|could|how|why|who|whom|where|suit|know|think|clue|idea|way|chance|point|reason|rush|"
    r"worries|problem|thanks|matter|longer|one else|doubt|yet|really|sure|much|many|enough)\b")


def _clean_item(p: str) -> Optional[str]:
    p = p.strip().lower().strip(" .!?;:'\"-")
    p = _LEAD_STRIP.sub("", p)
    p = _TRAIL.sub("", p).strip(" .!?;:'\"-,")
    p = _LEAD_STRIP.sub("", p)
    if not (1 < len(p) <= 40) or p in EXCL_STOP or p.startswith("http") or _LEAD_DROP.match(p):
        return None
    # A real category or interest is a short noun phrase. Clause fragments ("clue what would suit someone")
    # are rejected instead of being stored as a preference.
    if len(p.split()) > 3 or _NOT_A_THING.search(p):
        return None
    return p


def _split_items(chunk: str) -> list[str]:
    chunk = re.sub(r"\b(and|&|or|as well as|plus|nor)\b", ",", chunk, flags=re.I)
    items = []
    for p in chunk.split(","):
        c = _clean_item(p)
        if c and c not in items:
            items.append(c)
    return items


def budget_text(lo: Optional[int], hi: Optional[int]) -> str:
    if lo and hi:
        return f"₹{lo:,} to ₹{hi:,}"
    if hi is not None:
        return f"up to ₹{hi:,}"
    if lo:
        return f"from ₹{lo:,}"
    return "no limit"


def _find_word(text: str, table: dict) -> Optional[str]:
    low = text.lower()
    best = None
    for key in sorted(table, key=len, reverse=True):
        if re.search(rf"(?<![a-z']){re.escape(key)}(?![a-z])", low):
            best = table[key]
            break
    return best


_NEGATORS = re.compile(
    r"\bnot\b|\bisn'?t\b|\baren'?t\b|\bno\b|\bnever\b|\bwithout\b|\bnor\b|\brather than\b|\binstead of\b|\bdoesn'?t have to be\b|"
    r"\bdoes not have to be\b|\bneedn'?t be\b|\bneed not be\b|\bdon'?t need\b|\bdo not need\b|\bforget\b")


def negated_styles(text: str) -> set[str]:
    """Gift styles the message says it does NOT want ("even if it isn't handmade", "not too romantic", "no personalised stuff").

    `extract` finds a style word anywhere in a message, so a negated one would be read as wanted. The conversation uses this to leave a
    negated style out, and to drop a saved style the person has just said they do not want this time."""
    out: set[str] = set()
    for clause in re.split(r"[.;!?]|,|\bbut\b", " ".join(text.lower().split())):
        for cue, style in STYLE_CUES.items():
            m = re.search(rf"(?<![a-z]){re.escape(cue)}", clause)
            if not m or style in ("premium", "personalised"):
                continue
            before = clause[: m.start()][-40:]
            if _NEGATORS.search(before) and not re.search(r"\bnot only\b", before):
                out.add(style)
    return out


def extract(text: str, expecting: Optional[str] = None) -> Extraction:
    """Extract requirement updates and intents from one user message."""
    ex = Extraction()
    t = " ".join(text.split())[:1000]
    low = t.lower()

    # --- intents
    if re.search(r"\b(start over|new search|reset|begin again)\b", low):
        ex.intents.add("reset")
    if re.search(r"\bcompare\b", low):
        ex.intents.add("compare")
        counts = {"two": 2, "2": 2, "three": 3, "3": 3, "four": 4, "4": 4, "both": 2}
        m = re.search(r"\b(?:first|top|these|those)\s+(two|three|four|2|3|4)\b", low) or re.search(r"\b(both)\b", low)
        if m:
            # "the first two" means the first N results, not just "first"
            ex.compare_refs += ["first", "second", "third", "fourth"][: counts[m.group(1)]]
        else:
            for ref in re.findall(r"\b(first|second|third|fourth|1st|2nd|3rd|4th|\d)\b", low):
                ex.compare_refs.append(ref)
    if re.search(r"\b(alternatives?|something else|different options?|other options?|show more|more options)\b", low):
        ex.intents.add("alternatives")
    if re.search(r"\b(search now|go ahead|just search|show me (?:the )?(?:gifts|options|products|results)|"
                 r"find (?:it|them|gifts)|start searching)\b", low):
        ex.intents.add("search")

    # --- skip answer
    if expecting and SKIP_WORDS.match(t):
        ex.skipped_field = expecting
        ex.intents.add("skip")
        return ex
    if expecting == "exclusions" and re.match(r"^\s*nothing( in particular)?\s*[.!]*$", low):
        ex.skipped_field = "exclusions"
        ex.intents.add("skip")
        return ex

    # --- budget
    b = parse_budget(t, bare_ok=(expecting == "budget"))
    if b:
        lo, hi = b
        # Only the bounds the user actually stated are recorded; apply() decides what they replace:
        #   max only ("under 2,000")   -> max set, any earlier minimum is cleared
        #   min only ("at least 1,000") -> min set, an earlier maximum is kept only if still valid
        #   both ("2,000 to 3,500")     -> the whole range is replaced
        if lo is not None:
            ex.updates["budget_min"] = lo
        if hi is not None:
            ex.updates["budget_max"] = hi

    # --- relationship / occasion
    rel = _find_word(t, RELATIONSHIPS)
    if rel:
        ex.updates["relationship"] = rel
    elif expecting == "relationship" and 1 < len(t) <= 40 and not parse_budget(t):
        ex.updates["relationship"] = low.strip(" .!?")
    occ = _find_word(t, OCCASIONS)
    if occ:
        ex.updates["occasion"] = occ
    elif expecting == "occasion" and 1 < len(t) <= 40 and not parse_budget(t):
        ex.updates["occasion"] = low.strip(" .!?")

    # --- age
    m = re.search(r"\b(\d{1,2})[- ]?(?:year|yr)s?[- ]?old\b", low) or re.search(r"\bturn(?:s|ing)\s+(\d{1,2})\b", low) \
        or re.search(r"\b(?:age|aged)\s+(\d{1,2})\b", low) or re.search(r"\b(?:she|he|they)(?: is|'s|s)\s+(\d{2})\b", low)
    if m and 3 <= int(m.group(1)) <= 100:
        a = int(m.group(1))
        ex.updates["age_min"] = ex.updates["age_max"] = a
    m = re.search(r"\bin (?:her|his|their) (\d)0s\b", low)
    if m:
        ex.updates["age_min"], ex.updates["age_max"] = int(m.group(1)) * 10, int(m.group(1)) * 10 + 9

    # --- exclusions ("not jewellery", "nothing in perfumes", "avoid candles and mugs")
    # The capture stops at ANY character outside letters/space/comma (a full stop, a digit, the rupee sign),
    # so "exclude jewellery and find something under ₹2,000" still yields "jewellery".
    from .filters import term_excluded

    # --- excluded brands ("avoid the brand Acme", "nothing from Acme")
    brands: list[str] = []
    for m in re.finditer(r"(?:\bavoid\b|\bexclude\b|\bno\b|\bnot\b|\bskip\b)\s+(?:the\s+)?brand\s+([a-z0-9][a-z0-9 &'-]{1,30}?)"
                         r"(?=[^a-z0-9 &'-]|\band\b|\bbut\b|$)", low):
        brands.append(m.group(1).strip())
    for m in re.finditer(r"\bno(?:thing)?\s+(?:products?\s+)?from\s+(?:the\s+brand\s+)?([a-z0-9][a-z0-9 &'-]{1,30}?)"
                         r"(?=[^a-z0-9 &'-]|\band\b|\bbut\b|$)", low):
        if m.group(1).strip() not in RETAILERS:
            brands.append(m.group(1).strip())
    if brands:
        ex.updates["excluded_brands"] = list(dict.fromkeys(brands))

    excl: list[str] = []
    for m in re.finditer(
            r"(?:\bnothing in\b|\bno longer wants?\b|\bno\b|\bnot\b|\bavoid\b|\bwithout\b|\bexcept\b|\bexclude\b|"
            r"\bskip\b|\bremove\b|\bleave out\b|\bdrop\b|\bdon'?t (?:want|show|include|suggest)\b|"
            r"\bdo not (?:want|show|include|suggest)\b|\bdoes ?n'?t (?:like|want)\b|\bhates?\b|\bdislikes?\b|"
            r"\ballergic to\b|\bstop showing\b)\s+(?:me\s+)?(?:any\s+|in\s+)?"
            r"([a-z][a-z\s,&/'-]{1,60}?)(?=[^a-z\s,&/'-]|\bbut\b|$)", low):
        excl += _split_items(m.group(1))
    if expecting == "exclusions" and not excl and not ex.skipped_field:
        excl += _split_items(low)
    excl = [e for e in excl if not re.search(r"\b(budget|price|cost|less|expensive|cheap|limit)\b", e)
            and not re.fullmatch(r"(amazon|flipkart|myntra|nykaa)", e) and e not in brands
            and not e.startswith("brand ")]
    excl = list(dict.fromkeys(excl))
    if excl:
        ex.updates["excluded_categories"] = excl

    # --- interests / hobbies
    ints: list[str] = []
    for m in re.finditer(
            r"(?:\blikes?\b|\bloves?\b|\benjoys?\b|\binto\b|\bpassionate about\b|\bfan of\b|"
            r"\binterested in\b|\bhobbies (?:are|include)\b|\bhobby is\b|\bobsessed with\b|\bfond of\b|"
            r"\balso likes?\b)\s+([a-z][a-z\s,&/'-]{1,80}?)(?=[^a-z\s,&/'-]|\bbut\b|\bnot\b|\bno\b|"
            r"\bnothing\b|\bavoid\b|\bexcept\b|\bexclude\b|$)", low):
        ints += _split_items(m.group(1))
    if expecting == "interests" and not ints:
        ints += _split_items(re.sub(r"^(she|he|they)\s+(likes?|loves?|enjoys?)\s+", "", low))
    # an exclusion stated in the same message wins over an interest from that message
    ints = [i for i in dict.fromkeys(ints) if not term_excluded(i, excl)]
    if ints:
        ex.updates["interests"] = ints

    # --- style, novelty, price preference, personalization
    styles = []
    for key, val in STYLE_CUES.items():
        if re.search(rf"(?<![a-z]){re.escape(key)}", low) and val not in ("premium", "personalised"):
            styles.append(val)
    if re.search(r"\b(premium|luxury|luxurious|high[- ]end|splurge)\b", low):
        ex.updates["price_preference"] = "premium"
    if re.search(r"\b(more affordable|cheaper|cheap|budget[- ]friendly|inexpensive|low cost)\b", low):
        ex.updates["price_preference"] = "affordable"
        ex.updates["_cheaper_request"] = True
    if re.search(r"\b(unusual|unique|nobody|no one|different|unconventional|offbeat|creative)\b", low) \
            and not re.search(r"different (options?|categor)", low):
        ex.updates["novelty"] = "unusual"
    if re.search(r"\b(personali[sz]ed|engraved|custom(?:i[sz]ed)?|monogram)\b", low):
        ex.updates["personalization"] = "wanted"
    if styles:
        ex.updates["gift_style"] = list(dict.fromkeys(styles))
    if expecting == "personality" and not styles:
        words = _split_items(low)
        if words:
            ex.updates["personality"] = words
    m = re.search(r"\b(minimal(?:ist)?|adventurous|creative|romantic|practical|sentimental|introverted|"
                  r"extroverted|stylish|intellectual|funny|techie|classic|trendy)\b", low)
    if m and expecting == "personality":
        ex.updates["personality"] = [m.group(1)]

    # --- retailer restriction ("only on Amazon and Flipkart")
    m = re.search(r"\bonly\b[^.!?]{0,40}\b(?:on|from|at|in)\b([^.!?]*)", low)
    if m:
        found = [v for k, v in RETAILERS.items() if re.search(rf"\b{k}\b", m.group(1))]
        if found:
            ex.updates["only_retailers"] = found

    # --- delivery location
    m = re.search(r"\b(?:deliver(?:y|ed)?|ship(?:ped)?)\s+(?:it\s+)?(?:to|in)\s+([a-z][a-z ]{2,30}?)(?=[.,!?]|$)", low)
    if m:
        ex.updates["delivery_location"] = m.group(1).strip().title()
    m = re.search(r"\b(\d{6})\b", low)
    if m and re.search(r"pin ?code|deliver", low):
        ex.updates["delivery_location"] = m.group(1)

    # --- remove an exclusion ("actually, jewellery is fine again", "you can include jewellery", "allow perfume")
    allow: list[str] = []
    for m in re.finditer(r"\b([a-z]+) (?:is|are) (?:fine|ok|okay|allowed|back|good)\b", low):
        allow.append(m.group(1))
    for m in re.finditer(r"\b(?:allow|include|bring back|add back|you can (?:show|include|suggest))\s+"
                         r"([a-z][a-z\s,&/'-]{1,40}?)(?=[^a-z\s,&/'-]|$)", low):
        allow += _split_items(m.group(1))
    # "don't include jewellery" is an exclusion, not a permission
    allow = [a for a in dict.fromkeys(allow)
             if a not in ("it", "that", "this", "everything", "anything") and not term_excluded(a, excl)]
    if allow:
        ex.remove["excluded_categories"] = allow
        ex.remove["excluded_brands"] = allow
    return ex


def apply(req: Requirement, ex: Extraction) -> tuple[Requirement, list[str]]:
    """Merge an extraction into a requirement. Returns (new requirement, human-readable changes)."""
    data = req.model_dump()
    changes: list[str] = []
    u = dict(ex.updates)

    def set_scalar(key: str, label: str, fmt=lambda v: str(v)):
        if key in u and u[key] is not None and data.get(key) != u[key]:
            data[key] = u[key]
            changes.append(f"{label}: {fmt(u[key])}")

    set_scalar("relationship", "Recipient")
    set_scalar("occasion", "Occasion")
    set_scalar("delivery_location", "Delivery location")
    set_scalar("personalization", "Personalisation", lambda v: "wanted")
    if "novelty" in u and u["novelty"] != data["novelty"]:
        data["novelty"] = u["novelty"]
        changes.append("Style: more unusual")
    if "price_preference" in u and u["price_preference"] != data["price_preference"]:
        data["price_preference"] = u["price_preference"]
        changes.append(f"Price preference: {u['price_preference']}")
    if "age_min" in u:
        data["age_min"], data["age_max"] = u["age_min"], u.get("age_max", u["age_min"])
        changes.append(f"Age: {data['age_min']}" + (f"-{data['age_max']}" if data["age_max"] != data["age_min"] else ""))

    # ---- budget: the newest statement replaces what it contradicts; min can never exceed max
    old_budget = (data["budget_min"], data["budget_max"])
    new_min, new_max = u.get("budget_min"), u.get("budget_max")
    if new_min is not None and new_max is not None:  # explicit range replaces everything
        data["budget_min"], data["budget_max"] = min(new_min, new_max), max(new_min, new_max)
    elif new_max is not None:  # "under 2,000": a maximum only, so any earlier minimum is cleared
        data["budget_min"], data["budget_max"] = None, new_max
    elif new_min is not None:  # "at least 1,000": keep an earlier maximum only if it is still valid
        data["budget_min"] = new_min
        if data["budget_max"] is not None and data["budget_max"] < new_min:
            data["budget_max"] = None
    elif u.get("_cheaper_request") and data.get("budget_max"):
        data["budget_max"] = max(100, int(round(data["budget_max"] * 0.7, -1)))
        if data["budget_min"] and data["budget_min"] > data["budget_max"]:
            data["budget_min"] = None
    if (data["budget_min"], data["budget_max"]) != old_budget:
        changes.append(f"Budget: {budget_text(data['budget_min'], data['budget_max'])}")

    from .filters import term_excluded

    # ---- exclusions removed ("jewellery is fine again"); synonyms and plurals count
    for key in ("excluded_categories", "excluded_brands"):
        items = ex.remove.get(key) or []
        if not items:
            continue
        gone = [x for x in data[key] if term_excluded(x, items) or term_excluded(" ".join(items), [x])]
        if gone:
            data[key] = [x for x in data[key] if x not in gone]
            changes.append(f"No longer avoiding: {', '.join(gone)}")

    # ---- list fields (union)
    for key, label in (("interests", "Interests"), ("excluded_categories", "Avoiding"),
                       ("excluded_brands", "Avoiding brands"),
                       ("gift_style", "Style"), ("personality", "Personality"),
                       ("only_retailers", "Retailers"), ("preferred_brands", "Brands")):
        adds = [a for a in u.get(key, []) if a.lower() not in [x.lower() for x in data[key]]]
        if adds:
            data[key] = data[key] + adds
            changes.append(f"{label}: {', '.join(adds)}")

    # ---- newest instruction wins. Interests are kept as history; an ACTIVE exclusion suppresses them
    # (Requirement.active_interests). If the user now says they LIKE something they had excluded,
    # the older exclusion is lifted instead.
    new_interests = [i for i in u.get("interests", [])]
    new_exclusions = [e for e in u.get("excluded_categories", [])]
    if new_interests:
        lifted = [e for e in data["excluded_categories"]
                  if e not in new_exclusions and any(term_excluded(i, [e]) for i in new_interests)]
        if lifted:
            data["excluded_categories"] = [e for e in data["excluded_categories"] if e not in lifted]
            changes.append(f"No longer avoiding: {', '.join(lifted)}")

    if ex.skipped_field:
        sk = "exclusions" if ex.skipped_field == "exclusions" else ex.skipped_field
        if sk not in data["skipped"]:
            data["skipped"] = data["skipped"] + [sk]
    return Requirement(**data), changes


# ----------------------------------------------------------------------------- questions

QUESTIONS = [
    ("relationship", "Who is the gift for?", ["Partner", "Parent", "Friend", "Sibling", "Colleague"]),
    ("occasion", "What's the occasion?", ["Birthday", "Anniversary", "Housewarming", "Thank you", "Just because"]),
    ("budget", "What's your budget? A rough range is fine.",
     ["Under ₹1,000", "₹1,000-₹3,000", "₹3,000-₹5,000", "₹5,000+"]),
    ("interests", "What do they enjoy?", ["Reading", "Painting", "Cooking", "Travel", "Music", "Fitness", "Tech"]),
    ("personality", "How would you describe their style?", ["Minimalist", "Romantic", "Practical", "Adventurous", "Creative"]),
    ("exclusions", "Is there anything I should avoid?", ["Jewellery", "Perfume", "Clothing", "Electronics", "Nothing in particular"]),
]


def is_filled(req: Requirement, fld: str) -> bool:
    if fld in req.skipped:
        return True
    return {
        "relationship": bool(req.relationship),
        "occasion": bool(req.occasion),
        "budget": req.budget_max is not None or req.budget_min is not None,
        "interests": bool(req.interests),
        "personality": bool(req.personality or req.gift_style),
        "exclusions": bool(req.excluded_categories),
    }[fld]


def missing_fields(req: Requirement) -> list[str]:
    return [f for f, _, _ in QUESTIONS if not is_filled(req, f)]


def ready_to_search(req: Requirement, questions_asked: int) -> bool:
    has_target = bool(req.relationship or req.interests or req.preferred_categories)
    budget_known = is_filled(req, "budget")
    # Interests (or an occasion) drive search quality, so a skipped occasion alone is not enough to search:
    # the next question (interests) is asked first. Once MAX_QUESTIONS were asked, search with what is known.
    if has_target and budget_known and (req.occasion or req.interests):
        return True
    if questions_asked >= MAX_QUESTIONS and (has_target or req.occasion):
        return True
    return False


def next_question(req: Requirement, asked: list[str]) -> Optional[Question]:
    """The single most useful missing question. Never repeats, never asks what was given or skipped."""
    for fld, text, chips in QUESTIONS:
        if fld in asked or is_filled(req, fld):
            continue
        return Question(field=fld, text=text, chips=chips)
    return None
