"""Turn one spoken sentence into a structured intent.

The parser is deterministic on purpose: it never guesses money. It finds who,
how much and what kind, and leaves anything missing or ambiguous for the dialog
to ask about. Hindi, Bhojpuri-flavoured Hindi, Hinglish and Latin-script input
are all normalised first (see text.py), so "रेखा की EMI 500" and
"rekha ki kisht paanch sau" parse the same way.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .numbers import MONTH_WORDS, NUMBER_PREFIX, RATE_WORDS, NumberSpan, find_numbers
from .numbers import is_number_token
from .text import norm, sounds_like, wordset

YES = wordset("हां", "हाँ", "हा", "हान", "हांजी", "जी", "सही", "ठीक", "बिल्कुल", "बिलकुल",
              "पक्का", "हम्म", "haan", "han", "ha", "haa", "haanji", "ji", "sahi", "theek",
              "thik", "ok", "okay", "yes", "pakka", "bilkul", "हो", "ho")
NO = wordset("नहीं", "नही", "नहि", "ना", "नई", "गलत", "nahi", "nahin", "nai", "na", "no",
             "galat", "nope", "mat")
OBJECTION = wordset("आपत्ति", "आपत्ती", "रुको", "रुकिए", "रुकिये", "रुक", "ठहरो", "aapatti",
                    "apatti", "aapatti", "ruko", "rukiye", "ruk", "stop", "objection")
CANCEL = wordset("रद्द", "छोड़ो", "छोडो", "रहने", "cancel", "radd", "chhodo", "rehne", "rahne")
NAME_WORDS = wordset("नाम", "naam", "name")
AMOUNT_WORDS = wordset("रकम", "राशि", "पैसे", "पैसा", "अमाउंट", "rakam", "raqam", "amount",
                       "paise", "paisa", "rashi")

START = wordset("शुरू", "शुरु", "चालू", "आरंभ", "shuru", "start", "chalu", "begin")
CLOSE = wordset("बंद", "खत्म", "ख़त्म", "समाप्त", "band", "khatam", "close", "end", "finish")
MEETING = wordset("मीटिंग", "मिटिंग", "बैठक", "सभा", "meeting", "baithak", "sabha")
TOTALS = wordset("हिसाब", "हिस्साब", "hisaab", "hisab", "total", "टोटल")
CORRECTION = wordset("गलती", "गल्ती", "सुधार", "सुधारो", "galti", "galati", "sudhar",
                     "correction", "mistake")
QUERY = wordset("कितना", "कितने", "कितनी", "kitna", "kitne", "kitni", "how")
ATTEND = wordset("हाजिर", "हाज़िर", "हाज़र", "हाजर", "हाजिरी", "हाज़री", "हाजरी", "उपस्थित", "present", "haazar", "hazar",
                 "haazir", "hazir", "haajir", "haazri", "hajri", "upasthit")
ABSENT = wordset("गैरहाजिर", "अनुपस्थित", "absent", "गायब")
ALL = wordset("सब", "सबने", "सभी", "सबकी", "सबका", "सबके", "sab", "sabne", "sabhi", "sabki",
              "sabka", "everyone", "all")
LOAN = wordset("लोन", "कर्ज", "कर्ज़", "कर्जा", "उधार", "ऋण", "loan", "karz", "karj", "karza",
               "udhaar", "udhar", "rin")
REPAY = wordset("किस्त", "किश्त", "किसत", "क़िस्त", "ईएमआई", "वापसी", "लौटाए", "लौटाया",
                "लौटाई", "चुकाया", "चुकाए", "चुकाई", "kisht", "kist", "kisth", "qist", "emi",
                "wapsi", "vapsi", "repay", "repayment", "installment", "instalment")
SAVINGS = wordset("बचत", "जमा", "सेविंग", "बचाया", "bachat", "bachaat", "jama", "saving",
                  "savings", "deposit")
INTEREST = wordset("ब्याज", "byaaj", "byaj", "interest", "सूद", "sood")
HELP = wordset("मदद", "help", "madad", "क्या", "kya")

# Words that must never be read as a member's name.
_STOP = wordset("का", "की", "के", "को", "ने", "ka", "ki", "ke", "ko", "ne", "और", "aur",
                "है", "हैं", "hai", "rupaye", "रुपये", "रुपए", "रुपया", "rupees", "rupay", "rs",
                "आज", "aaj", "बाकी", "baaki", "baki", "वाली", "wali", "vali", "जी", "ji",
                "दीदी", "didi", "बहन", "behen", "आई", "आईं", "आयी", "aayi", "किए", "किया",
                "kiye", "kiya", "दिया", "दिए", "diya", "diye", "महीने", "महीना")
_KEYWORDS = (YES | NO | OBJECTION | CANCEL | NAME_WORDS | AMOUNT_WORDS | START | CLOSE | MEETING
             | TOTALS | CORRECTION | QUERY | ATTEND | ABSENT | ALL | LOAN | REPAY | SAVINGS
             | INTEREST | MONTH_WORDS | NUMBER_PREFIX | RATE_WORDS | _STOP)


@dataclass
class MemberMention:
    pos: int
    ids: list[int]
    word: str


@dataclass
class Parsed:
    text: str
    toks: list[str]
    intent: str = "unknown"
    members: list[MemberMention] = field(default_factory=list)
    amounts: list[NumberSpan] = field(default_factory=list)
    months: int | None = None
    member_no: int | None = None
    husband_of: list[int] = field(default_factory=list)   # member ids whose husband was named
    yes: bool = False
    no: bool = False
    objection: bool = False
    cancel: bool = False
    says_name: bool = False
    says_amount: bool = False
    all_word: bool = False
    absent_word: bool = False
    purpose: str = ""

    @property
    def amount(self) -> NumberSpan | None:
        return self.amounts[0] if self.amounts else None

    def member_ids(self) -> list[int]:
        out: list[int] = []
        for m in self.members:
            for i in m.ids:
                if i not in out:
                    out.append(i)
        return out


def _name_variants(name: str) -> list[str]:
    return [name] + [w for w in norm(name).split() if len(w) > 2]


def match_members(toks: list[str], members: list[dict]) -> tuple[list[MemberMention], list[int]]:
    """Find member names (and husbands' names) in the tokens."""
    mentions: list[MemberMention] = []
    husband_of: list[int] = []
    for pos, tok in enumerate(toks):
        if tok in _KEYWORDS or is_number_token(tok) or len(tok) < 2:
            continue
        cands = [tok]
        if tok.endswith("जी") and len(tok) > 3:
            cands.append(tok[:-2])
        ids = [m["id"] for m in members
               if any(sounds_like(c, n) for c in cands
                      for n in _name_variants(m["name_hi"]) + _name_variants(m["name_en"]))]
        if ids:
            mentions.append(MemberMention(pos, ids, tok))
            continue
        hus = [m["id"] for m in members
               if any(sounds_like(c, n) for c in cands
                      for n in (m.get("husband_hi") or "", m.get("husband_en") or "") if n)]
        husband_of.extend(h for h in hus if h not in husband_of)
    return mentions, husband_of


def parse(text: str, members: list[dict]) -> Parsed:
    toks = norm(text).split()
    p = Parsed(text=text, toks=toks)
    S = set(toks)
    spans = find_numbers(toks)
    p.amounts = [s for s in spans if s.kind == "amount"]
    for s in spans:
        if s.kind == "months" and p.months is None:
            p.months = s.value
        elif s.kind == "member_no" and p.member_no is None:
            p.member_no = s.value
    p.members, p.husband_of = match_members(toks, members)
    p.yes = bool(S & YES)
    p.no = bool(S & NO)
    p.objection = bool(S & OBJECTION)
    p.cancel = bool(S & CANCEL)
    p.says_name = bool(S & NAME_WORDS)
    p.says_amount = bool(S & AMOUNT_WORDS)
    p.all_word = bool(S & ALL)
    p.absent_word = bool(S & ABSENT) or ("नहीं" in S and bool(S & wordset("आई", "आईं", "आयी", "आए")))

    # loan purpose: whatever is said after the number of months
    month_span = next((s for s in spans if s.kind == "months"), None)
    if month_span:
        rest = [t for t in toks[month_span.end + 1:] if t not in MONTH_WORDS]
        while rest and rest[0] in _STOP:
            rest.pop(0)
        p.purpose = " ".join(rest)[:60]

    p.intent = _intent(p, S)
    return p


def _intent(p: Parsed, S: set[str]) -> str:
    has_member = bool(p.members)
    has_amount = bool(p.amounts)
    if S & CLOSE and S & MEETING:
        return "close"
    if S & START and S & MEETING:
        return "start"
    if S & TOTALS and not has_member and not has_amount:
        return "totals"
    if S & CORRECTION:
        return "correction"
    if S & ATTEND or (p.absent_word and (has_member or p.all_word)):
        return "attendance"
    if (S & QUERY or S & TOTALS) and not has_amount:
        return "query"
    if S & LOAN or (p.months and has_member and has_amount):
        return "loan"
    if S & REPAY:
        return "repayment"
    if p.all_word and (any(a.each for a in p.amounts) or S & SAVINGS):
        return "bulk_savings"
    if S & SAVINGS:
        return "savings"
    if has_member and has_amount:
        return "money_unclear"
    if p.objection:
        return "objection"
    if p.no:
        return "no"
    if p.yes:
        return "yes"
    if S & HELP:
        return "help"
    return "unknown"
