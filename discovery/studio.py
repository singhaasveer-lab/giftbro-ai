"""Gift Studio: build a personal gift CONCEPT (not a product) and write messages to go with it. Deterministic: no model, no network.

Everything a concept says about the recipient comes from what the person typed in the Studio or, for a signed-in person who chose a recipient,
from that recipient's approved profile (read on the server with ownership and both memory consents enforced). Nothing is invented: a
"memory" concept with no memory supplied asks for one instead of making one up. Money is only ever a SUGGESTED allocation of the budget.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Optional

THEMES = {
    "gift_box": "Curated gift box", "diy_combo": "DIY combination", "handmade": "Handmade gift", "memory": "Memory-based gift",
    "experience": "Experience", "surprise": "Surprise", "card": "Card & note", "wrapping": "Wrapping & presentation", "plan": "Themed plan",
}
MESSAGE_KINDS = {"birthday": "Birthday message", "gift_card": "Gift card message", "letter": "Letter", "note": "Short note", "caption": "Photo caption"}
TONES = ("warm", "playful", "heartfelt", "formal")
MIN_BUDGET = 50


@dataclass
class Brief:
    theme: str = "gift_box"
    budget: int = 1000  # whole rupees
    label: Optional[str] = None
    relationship: Optional[str] = None
    occasion: Optional[str] = None
    interests: list[str] = field(default_factory=list)
    details: list[str] = field(default_factory=list)  # things the person told us about the recipient, verbatim
    memories: list[str] = field(default_factory=list)  # approved saved memories (signed in, chosen recipient, both consents)
    excluded: list[str] = field(default_factory=list)
    variant: int = 0


def _who(b: Brief) -> str:
    return b.label or (f"your {b.relationship}" if b.relationship else "them")


def _int(b: Brief) -> str:
    return b.interests[0] if b.interests else ""


def _pick(options: list, variant: int):
    return options[variant % len(options)]


# Each template: title, description, materials, steps, presentation, personalisation, difficulty, minutes, components (name, weight)
# {i} = the first interest or a neutral phrase, {w} = who it is for, {o} = the occasion phrase.
_T = {
    "gift_box": [
        dict(title="A {i} comfort box", desc="A small box of a few things around {i}, chosen to be used rather than stored.",
             materials=["A sturdy gift box", "Tissue or paper shreds", "A handwritten card"], difficulty="Easy", minutes=45,
             comps=[("A main {i} item", 2.0), ("A small treat to go with it", 1.0), ("A useful extra", 1.0), ("The box and filling", 0.6)],
             steps=["Pick the one main item and let the rest support it.", "Add a small treat and one practical extra.", "Line the box and arrange the items so the main one shows first.", "Write the card last, once you see how the box looks."]),
        dict(title="The {i} starter box", desc="Everything someone needs to begin or enjoy {i}, in one box.",
             materials=["A box or tray", "Ribbon or twine", "A short how-to note"], difficulty="Easy", minutes=60,
             comps=[("The essential {i} item", 2.0), ("A beginner-friendly extra", 1.0), ("A small accessory", 1.0), ("Box and ribbon", 0.5)],
             steps=["List what a beginner would actually need.", "Choose the best of each; skip duplicates.", "Write a three-line how-to note.", "Pack it so it opens in a sensible order."]),
    ],
    "diy_combo": [
        dict(title="Make-it-together {i} set", desc="A DIY kit you assemble from ordinary parts, so {w} can make something with you.",
             materials=["The main supplies", "A small tray", "Instructions you write yourself"], difficulty="Moderate", minutes=90,
             comps=[("Main supplies for {i}", 2.0), ("Tools or extras", 1.0), ("A finishing touch", 0.8), ("Tray and packaging", 0.6)],
             steps=["Decide what the finished thing will be.", "Gather the supplies and test one step yourself.", "Write simple numbered instructions.", "Pack it with the supplies in the order they are used."]),
        dict(title="DIY {i} pairing", desc="Two things that belong together, one to make and one to use.",
             materials=["Two complementary items", "A label", "Wrapping"], difficulty="Moderate", minutes=75,
             comps=[("The thing to make", 2.0), ("The thing to use it with", 1.5), ("Label and wrapping", 0.5)],
             steps=["Choose the item to make.", "Choose a companion that makes it better.", "Add a label saying how they go together.", "Wrap them as a pair."]),
    ],
    "handmade": [
        dict(title="A handmade {i} keepsake", desc="Something you make yourself, shaped around {i} and kept simple enough to finish well.",
             materials=["Basic materials for the craft", "A finishing material", "A small card"], difficulty="Involved", minutes=180,
             comps=[("Craft materials", 2.0), ("Finishing materials", 1.0), ("Packaging", 0.6)],
             steps=["Choose a craft you can finish in the time you have.", "Make a small test piece first.", "Make the real one, slowly.", "Add a note about why you made it."]),
        dict(title="Hand-lettered {i} gift", desc="A hand-lettered piece (a frame, jar label or print) that carries something personal.",
             materials=["Good paper or a plain frame", "Pens", "A mat or backing"], difficulty="Moderate", minutes=120,
             comps=[("Frame or surface", 1.5), ("Pens and paper", 1.0), ("Packaging", 0.5)],
             steps=["Draft the words on scrap paper.", "Practise the lettering.", "Write it out for real and let it dry.", "Mount it and wrap it flat."]),
    ],
    "memory": [
        dict(title="A memory jar", desc="A jar of short written memories, each one a small gift to open.",
             materials=["A jar", "Slips of paper", "Ribbon"], difficulty="Easy", minutes=60,
             comps=[("A jar and ribbon", 1.0), ("Good paper and a pen", 1.0), ("A small extra to go with it", 1.5)],
             steps=["Write each memory in a sentence or two.", "Number them or leave them in any order.", "Fold, fill the jar, and tie the ribbon.", "Add a card saying how to use it (one a day, one a week)."]),
        dict(title="A small photo story", desc="A short photo story from pictures you already have.",
             materials=["A few printed photos", "A folder or small album", "A pen"], difficulty="Easy", minutes=60,
             comps=[("Printing", 1.5), ("Album or folder", 1.0), ("A caption pen and extras", 0.7)],
             steps=["Choose a handful of photos, not all of them.", "Put them in an order that tells a story.", "Write one line under each.", "Wrap it flat."]),
    ],
    "experience": [
        dict(title="A planned {i} outing", desc="An afternoon or evening you plan and pay for, built around {i}.",
             materials=["A booking or plan", "A printed invitation", "Anything needed on the day"], difficulty="Moderate", minutes=60,
             comps=[("The main activity", 2.5), ("Food or a treat", 1.0), ("Travel or small costs", 0.8), ("Invitation", 0.2)],
             steps=["Choose a day that suits {w}.", "Book or check availability.", "Write an invitation with the date and what to bring.", "Keep a small plan B."]),
        dict(title="A hosted {i} afternoon at home", desc="An at-home experience you host: {i}, good food and no rush.",
             materials=["Supplies for the activity", "Food and drink", "A simple playlist"], difficulty="Easy", minutes=90,
             comps=[("Supplies for the activity", 1.5), ("Food and drink", 1.5), ("Setting the space", 0.6)],
             steps=["Pick the activity and the time.", "Prepare food and supplies the day before.", "Set up the space.", "Leave room for talking."]),
    ],
    "surprise": [
        dict(title="A small surprise in three parts", desc="Three small things delivered at different moments, so the day keeps giving.",
             materials=["Three small gifts", "Three tags", "A hiding plan"], difficulty="Moderate", minutes=75,
             comps=[("The first small gift", 1.0), ("The middle one", 1.0), ("The last, best one", 2.0), ("Tags and wrapping", 0.4)],
             steps=["Choose three small things around {i} or a shared joke.", "Number the tags 1 to 3.", "Plan when each one appears.", "Keep the last one for the end of the day."]),
    ],
    "card": [
        dict(title="A card worth keeping", desc="A card that says something specific, with a small extra tucked inside.",
             materials=["Good card stock", "A pen", "A small flat extra"], difficulty="Easy", minutes=30,
             comps=[("Card and envelope", 1.0), ("A small flat extra", 1.0)],
             steps=["Write three real sentences on scrap paper first.", "Copy the best version onto the card.", "Tuck the extra inside.", "Seal it only when you are happy."]),
    ],
    "wrapping": [
        dict(title="Wrapping that is part of the gift", desc="Wrapping chosen around {i}, so opening it is part of the present.",
             materials=["Paper or fabric", "Ribbon or twine", "A small tag"], difficulty="Easy", minutes=30,
             comps=[("Paper or fabric", 1.0), ("Ribbon, twine and a tag", 0.8), ("A small decoration", 0.6)],
             steps=["Choose paper that is not generic: a map, a page, or fabric.", "Wrap with sharp folds.", "Tie it with something natural.", "Write the tag by hand."]),
    ],
    "plan": [
        dict(title="A {i} weekend plan", desc="A themed plan for a day or weekend: a list of small things, all around {i}.",
             materials=["A printed plan", "Anything needed for each item", "A small bag or envelope"], difficulty="Moderate", minutes=120,
             comps=[("The main activity", 2.0), ("Meals or treats", 1.5), ("Small extras", 1.0), ("Printed plan", 0.3)],
             steps=["Pick a theme from what {w} loves.", "Choose four or five small things to fit in.", "Write them as a short schedule.", "Hand it over in an envelope."]),
    ],
}


# where the interest sits in front of a noun ("A {i} comfort box"), it is simply left out when none is known
_BEFORE_NOUN = re.compile(r"\{i\} (?=(?:comfort|starter|set|pairing|keepsake|gift|outing|afternoon|weekend|item)\b)")


def _fmt(text: str, b: Brief) -> str:
    interest = _int(b)
    if not interest:
        text = _BEFORE_NOUN.sub("", text)
    return text.format(i=interest or "something they love", w=_who(b), o=b.occasion or "the occasion")


def _why(b: Brief) -> list[str]:
    out: list[str] = []
    for i in b.interests[:3]:
        out.append(f"You told us {_who(b)} likes {i}")
    for m in b.memories[:2]:
        out.append(f"You saved this about {_who(b)}: {m}")
    for d in b.details[:2]:
        out.append(f"You mentioned: {d}")
    if b.occasion:
        out.append(f"It suits the occasion you chose: {b.occasion}")
    out.append(f"It fits your budget of ₹{b.budget:,}")
    return out


def _personalisation(b: Brief, memory_theme: bool) -> list[str]:
    ideas = ["Add a handwritten note", "Use their name or initials", "Choose colours they like"]
    if b.details or b.memories:
        ideas.insert(0, "Weave in one of the details you gave us")
    if memory_theme and not (b.details or b.memories):
        ideas.insert(0, "Add a memory only you two share (we did not make one up)")
    return ideas


def concept(b: Brief) -> dict:
    if b.theme not in THEMES:
        raise ValueError("unknown_theme")
    if b.budget < MIN_BUDGET:
        raise ValueError("budget_too_small")
    tpl = _pick(_T[b.theme], b.variant)
    comps = [(_fmt(n, b), w) for n, w in tpl["comps"]]
    comps = [(n, w) for n, w in comps if not any(x.lower() in n.lower() for x in b.excluded if x)] or comps
    # weighted shares that still add up to exactly the budget (never more)
    total_w = sum(w for _, w in comps)
    step = 10 if b.budget >= len(comps) * 100 else 1
    shares = [int(b.budget * w / total_w) // step * step for _, w in comps]
    shares[0] += b.budget - sum(shares)
    components = [{"title": n, "allocation_minor": s * 100} for (n, _), s in zip(comps, shares)]
    needs = b.theme == "memory" and not (b.details or b.memories)
    pres = [_fmt(p, b) for p in ("Wrap it in something they can reuse.", "Tie on a handwritten tag with their name.", "Hand it over in person if you can.")]
    cid = hashlib.sha256(f"{b.theme}|{tpl['title']}|{b.variant}".encode()).hexdigest()[:12]
    return {"id": cid, "theme": b.theme, "theme_label": THEMES[b.theme], "title": _fmt(tpl["title"], b), "description": _fmt(tpl["desc"], b),
            "why": _why(b), "materials": [_fmt(m, b) for m in tpl["materials"]], "difficulty": tpl["difficulty"], "minutes": tpl["minutes"],
            "components": components, "budget_minor": b.budget * 100, "personalisation": _personalisation(b, b.theme == "memory"),
            "steps": [_fmt(s, b) for s in tpl["steps"]], "presentation": pres, "needs_details": needs,
            "note": "Amounts are suggested shares of your budget, not prices. This is a concept to make or arrange yourself, not a product."}


# ---------------------------------------------------------------------------------------------------------------- messages
_OPEN = {"warm": "Dear {w},", "playful": "Hey {w}!", "heartfelt": "{w}, my dear,", "formal": "Dear {w},"}
_SIGN = {"warm": "With love,", "playful": "Cheers (and hugs),", "heartfelt": "Always yours,", "formal": "With best wishes,"}


def _detail_line(details: list[str], tone: str) -> str:
    if not details:
        return "[Add one specific thing you love about them: a real moment, not a general compliment.]"
    d = details[0].rstrip(".")
    return {"playful": f"I can't think of you without remembering this: {d}.", "formal": f"I was reminded of the following: {d}.",
            "warm": f"I keep thinking about this: {d}.", "heartfelt": f"What stays with me is this: {d}."}[tone]


def message(kind: str, *, label: Optional[str], relationship: Optional[str], occasion: Optional[str], sender: Optional[str], details: list[str],
            tone: str = "warm", variant: int = 0) -> dict:
    if kind not in MESSAGE_KINDS:
        raise ValueError("unknown_kind")
    if tone not in TONES:
        raise ValueError("unknown_tone")
    w = label or (relationship or "you").capitalize()
    occ = (occasion or "").strip()
    line = _detail_line(details, tone)
    sign = f"{_SIGN[tone]}\n{sender}" if sender else _SIGN[tone]
    opener = _OPEN[tone].format(w=w)
    reason = f" for your {occ}" if occ else ""
    bodies = {
        "birthday": [f"{opener}\n\nHappy {occ or 'birthday'}! {line} I hope today gives you exactly the kind of day you would pick for yourself.\n\n{sign}",
                     f"{opener}\n\nA small gift{reason}, and a bigger thank-you. {line}\n\n{sign}"],
        "gift_card": [f"{opener}\n\nThis comes with a promise: it is yours to spend on whatever makes you smile. {line}\n\n{sign}",
                      f"{opener}\n\nI wanted you to choose this one yourself. {line}\n\n{sign}"],
        "letter": [f"{opener}\n\nI have been meaning to put this in writing{reason}. {line}\n\nThank you for being you; I hope you read this when you have a quiet minute.\n\n{sign}",
                   f"{opener}\n\nSome things are easier to say on paper. {line}\n\n{sign}"],
        "note": [f"{opener} {line} {sign.replace(chr(10), ' ')}", f"{opener} A small note{reason}. {line}"],
        "caption": [(details[0].rstrip(".") if details else "[Add the moment this photo caught]") + (f" · {occ}" if occ else ""),
                    f"For {w}: " + (details[0].rstrip(".") if details else "[Add what this photo means to you]")],
    }[kind]
    text = _pick(bodies, variant)
    return {"kind": kind, "kind_label": MESSAGE_KINDS[kind], "tone": tone, "text": text, "needs_details": not details,
            "note": "A draft to edit. It only uses what you typed; bracketed prompts mark where your own words should go."}
