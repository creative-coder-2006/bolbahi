"""Read money the way it is spoken in a Hindi-belt SHG meeting.

Handles every number word from 1 to 99 (Hindi numbers are irregular, so each
one is listed), the multipliers सौ / हज़ार / लाख, the fraction words people
actually use for money (सवा, डेढ़, ढाई, साढ़े, पौने), digits from the speech
recogniser, and reduplication ("सौ-सौ" = a hundred each).
"""

from __future__ import annotations

from dataclasses import dataclass

from .text import norm, wordset

# value -> spellings (Devanagari first, then common Latin spellings)
_UNIT_WORDS: dict[int, tuple[str, ...]] = {
    1: ("एक", "ek"), 2: ("दो", "do"), 3: ("तीन", "teen", "tin"),
    4: ("चार", "char", "chaar"), 5: ("पांच", "पाँच", "paanch", "panch", "paach"),
    6: ("छह", "छः", "छै", "छे", "chhah", "chhe", "chah", "che"),
    7: ("सात", "saat", "sat"), 8: ("आठ", "aath", "ath"), 9: ("नौ", "nau"),
    10: ("दस", "das"), 11: ("ग्यारह", "gyarah", "gyaarah", "gyara"),
    12: ("बारह", "barah", "baarah", "bara"), 13: ("तेरह", "terah", "tera"),
    14: ("चौदह", "chaudah", "chauda"), 15: ("पंद्रह", "पन्द्रह", "pandrah", "pandra"),
    16: ("सोलह", "solah", "sola"), 17: ("सत्रह", "satrah", "satra"),
    18: ("अठारह", "atharah", "athara"), 19: ("उन्नीस", "unnees", "unnis"),
    20: ("बीस", "bees", "bis"), 21: ("इक्कीस", "ikkees", "ikkis"),
    22: ("बाईस", "baees", "bais"), 23: ("तेईस", "teis"),
    24: ("चौबीस", "chaubees", "chaubis"),
    25: ("पच्चीस", "pachchees", "pachees", "pachis", "pacchis"),
    26: ("छब्बीस", "chhabbees", "chhabbis"), 27: ("सत्ताईस", "sattaees", "sattais"),
    28: ("अट्ठाईस", "अठ्ठाईस", "atthaees", "atthais"), 29: ("उनतीस", "untees", "untis"),
    30: ("तीस", "tees", "tis"), 31: ("इकतीस", "iktees", "iktis"),
    32: ("बत्तीस", "battees", "battis"), 33: ("तैंतीस", "taintees", "taintis"),
    34: ("चौंतीस", "chauntees", "chautis"), 35: ("पैंतीस", "paintees", "paintis"),
    36: ("छत्तीस", "chhattees", "chhattis"), 37: ("सैंतीस", "saintees", "saintis"),
    38: ("अड़तीस", "adtees", "adtis"), 39: ("उनतालीस", "untaalees", "untalis"),
    40: ("चालीस", "chaalees", "chalis"), 41: ("इकतालीस", "iktaalees", "iktalis"),
    42: ("बयालीस", "bayaalees", "bayalis"), 43: ("तैंतालीस", "taintaalees", "taintalis"),
    44: ("चौवालीस", "चवालीस", "chauvaalees", "chawalis"),
    45: ("पैंतालीस", "paintaalees", "paintalis"),
    46: ("छियालीस", "chhiyaalees", "chhiyalis"), 47: ("सैंतालीस", "saintaalees", "saintalis"),
    48: ("अड़तालीस", "adtaalees", "adtalis"), 49: ("उनचास", "unchaas", "unchas"),
    50: ("पचास", "pachaas", "pachas"), 51: ("इक्यावन", "ikyaavan", "ikyavan"),
    52: ("बावन", "baavan", "bavan"), 53: ("तिरपन", "tirpan"), 54: ("चौवन", "chauvan"),
    55: ("पचपन", "pachpan"), 56: ("छप्पन", "chhappan", "chappan"),
    57: ("सत्तावन", "sattaavan", "sattavan"), 58: ("अट्ठावन", "atthaavan", "atthavan"),
    59: ("उनसठ", "unsath"), 60: ("साठ", "saath", "sath"), 61: ("इकसठ", "iksath"),
    62: ("बासठ", "baasath", "basath"), 63: ("तिरसठ", "tirsath"),
    64: ("चौंसठ", "chaunsath", "chausath"), 65: ("पैंसठ", "painsath"),
    66: ("छियासठ", "chhiyaasath"), 67: ("सड़सठ", "sadsath"), 68: ("अड़सठ", "adsath"),
    69: ("उनहत्तर", "unhattar"), 70: ("सत्तर", "sattar", "satar"),
    71: ("इकहत्तर", "ikhattar"), 72: ("बहत्तर", "bahattar"), 73: ("तिहत्तर", "tihattar"),
    74: ("चौहत्तर", "chauhattar"), 75: ("पचहत्तर", "pachhattar", "pachattar"),
    76: ("छिहत्तर", "chhihattar"), 77: ("सतहत्तर", "sathattar"),
    78: ("अठहत्तर", "athhattar"), 79: ("उन्यासी", "उनासी", "unyaasi", "unasi"),
    80: ("अस्सी", "assi"), 81: ("इक्यासी", "ikyaasi"), 82: ("बयासी", "bayaasi"),
    83: ("तिरासी", "tiraasi"), 84: ("चौरासी", "chauraasi"), 85: ("पचासी", "pachaasi"),
    86: ("छियासी", "chhiyaasi"), 87: ("सत्तासी", "sattaasi"), 88: ("अट्ठासी", "atthaasi"),
    89: ("नवासी", "navaasi"), 90: ("नब्बे", "nabbe"), 91: ("इक्यानवे", "ikyaanve"),
    92: ("बानवे", "baanve"), 93: ("तिरानवे", "tiraanve"), 94: ("चौरानवे", "chauraanve"),
    95: ("पचानवे", "pachaanve"), 96: ("छियानवे", "chhiyaanve"),
    97: ("सत्तानवे", "sattaanve"), 98: ("अट्ठानवे", "atthaanve"),
    99: ("निन्यानवे", "ninyaanve"),
}

UNITS: dict[str, int] = {}
for _value, _spellings in _UNIT_WORDS.items():
    for _w in _spellings:
        UNITS[norm(_w)] = _value

MULTIPLIERS: dict[str, int] = {}
for _w in ("सौ", "sau", "sou", "hundred"):
    MULTIPLIERS[norm(_w)] = 100
for _w in ("हज़ार", "हजार", "hazaar", "hazar", "hajar", "hajaar", "thousand"):
    MULTIPLIERS[norm(_w)] = 1000
for _w in ("लाख", "lakh", "lac", "laakh"):
    MULTIPLIERS[norm(_w)] = 100_000

FRACTIONS: dict[str, str] = {}
for _kind, _words in {
    "sava": ("सवा", "sava", "savaa", "sawa"),
    "dedh": ("डेढ़", "डेढ", "dedh", "derh", "dedh"),
    "dhai": ("ढाई", "dhai", "dhaai", "dhaee"),
    "saadhe": ("साढ़े", "साढे", "saadhe", "sadhe", "saade", "sade"),
    "paune": ("पौने", "paune", "pone"),
}.items():
    for _w in _words:
        FRACTIONS[norm(_w)] = _kind

MONTH_WORDS = wordset("महीने", "महीना", "महीनों", "मास", "mahine", "mahina", "mahino",
                      "month", "months", "किस्तों", "kiston")
NUMBER_PREFIX = wordset("नंबर", "नम्बर", "नं", "number", "num", "nambar", "क्रमांक")
RATE_WORDS = wordset("सैकड़ा", "सैकडा", "saikda", "saikada", "percent", "प्रतिशत", "%")

# Number words that speech recognisers confuse with each other.
CONFUSABLE: dict[int, tuple[int, ...]] = {
    7: (60,), 60: (70, 7), 70: (60, 17), 17: (70,), 25: (50,), 50: (25,),
}


def is_number_token(tok: str) -> bool:
    return tok in UNITS or tok in MULTIPLIERS or tok in FRACTIONS or _is_digits(tok)


def _is_digits(tok: str) -> bool:
    try:
        float(tok)
        return True
    except ValueError:
        return False


def value_of(toks: list[str]) -> int | None:
    """Value of a run of number tokens, e.g. ['दो','हजार','पांच','सौ'] -> 2500."""
    total = 0.0
    current: float | None = None
    frac: str | None = None
    seen = False
    for t in toks:
        if _is_digits(t):
            current = (current or 0) + float(t)
            seen = True
        elif t in UNITS:
            current = (current or 0) + UNITS[t]
            seen = True
        elif t in FRACTIONS:
            frac = FRACTIONS[t]
        elif t in MULTIPLIERS:
            mult = MULTIPLIERS[t]
            base = current
            if frac == "dedh":
                base = 1.5
            elif frac == "dhai":
                base = 2.5
            elif frac == "sava":
                base = (base or 1) + 0.25
            elif frac == "saadhe":
                base = (base or 1) + 0.5
            elif frac == "paune":
                base = (base or 1) - 0.25
            elif base is None:
                base = 1
            frac = None
            seen = True
            if mult == 100:
                current = base * 100
            else:
                total += base * mult
                current = None
    if not seen:
        if frac == "dedh":
            return 1
        if frac == "dhai":
            return 2
        return None
    value = total + (current or 0)
    return int(round(value)) if value > 0 else None


@dataclass
class NumberSpan:
    start: int          # token index
    end: int            # exclusive
    value: int
    each: bool = False  # "सौ-सौ" -> a hundred each
    kind: str = "amount"  # amount | months | member_no | rate
    word: str = ""      # the spoken word, if a single word (for confusables)


def find_numbers(toks: list[str]) -> list[NumberSpan]:
    """Find every number in a token list and classify it by its neighbours."""
    spans: list[NumberSpan] = []
    i = 0
    n = len(toks)
    while i < n:
        if not is_number_token(toks[i]):
            i += 1
            continue
        # Reduplication first: "सौ सौ", "दो सौ दो सौ", "100 100".
        dup = None
        for length in (1, 2, 3):
            a, b = toks[i:i + length], toks[i + length:i + 2 * length]
            if len(a) == length and a == b and all(is_number_token(t) for t in a):
                dup = length
                break
        if dup:
            val = value_of(toks[i:i + dup])
            if val:
                spans.append(NumberSpan(i, i + 2 * dup, val, each=True,
                                        word=toks[i] if dup == 1 else ""))
            i += 2 * dup
            continue
        # "नंबर आठ, सौ रुपये": a member number is the single word after "नंबर".
        if i > 0 and toks[i - 1] in NUMBER_PREFIX and (toks[i] in UNITS or _is_digits(toks[i])):
            spans.append(NumberSpan(i, i + 1, int(float(toks[i])) if _is_digits(toks[i])
                                    else UNITS[toks[i]], kind="member_no", word=toks[i]))
            i += 1
            continue
        j = i
        while j < n and is_number_token(toks[j]):
            # Digits never merge with what came before ("2000 10" is two numbers),
            # and only continue into a multiplier ("2 हजार").
            if j > i and _is_digits(toks[j]):
                break
            if _is_digits(toks[j]) and not (j + 1 < n and toks[j + 1] in MULTIPLIERS):
                j += 1
                break
            j += 1
        # "दो हजार दस महीने": the units after the last multiplier are the months.
        if j < n and toks[j] in MONTH_WORDS:
            mults = [k for k in range(i, j) if toks[k] in MULTIPLIERS]
            if mults and mults[-1] < j - 1:
                k = mults[-1] + 1
                head, tail = value_of(toks[i:k]), value_of(toks[k:j])
                if head:
                    spans.append(NumberSpan(i, k, head))
                if tail:
                    spans.append(NumberSpan(k, j, tail, word=toks[k] if j - k == 1 else ""))
                i = j
                continue
        val = value_of(toks[i:j])
        if val:
            spans.append(NumberSpan(i, j, val, word=toks[i] if j - i == 1 else ""))
        i = j

    for s in spans:
        nxt = toks[s.end] if s.end < n else ""
        prv = toks[s.start - 1] if s.start > 0 else ""
        if nxt in MONTH_WORDS:
            s.kind = "months"
        elif prv in NUMBER_PREFIX:
            s.kind = "member_no"
        elif nxt in RATE_WORDS or (nxt in wordset("रुपये", "rupaye") and s.end + 1 < n
                                   and toks[s.end + 1] in RATE_WORDS):
            s.kind = "rate"
    return spans


def parse_amount(text: str) -> int | None:
    """Convenience: the first money amount in a sentence."""
    for s in find_numbers(norm(text).split()):
        if s.kind == "amount":
            return s.value
    return None


def hindi_words(n: int) -> str:
    """Speakable Hindi for an amount: 150 -> 'एक सौ पचास', 100 -> 'सौ'."""
    n = int(n)
    if n <= 0:
        return "शून्य"
    parts: list[str] = []
    if n >= 100_000:
        parts += [hindi_words(n // 100_000), "लाख"]
        n %= 100_000
    if n >= 1000:
        parts += [hindi_words(n // 1000), "हज़ार"]
        n %= 1000
    if n >= 100:
        bare = n == 100 and not parts           # "सौ" alone, but "एक सौ पचास"
        parts += (["सौ"] if bare else [_UNIT_WORDS[n // 100][0], "सौ"])
        n %= 100
    if n:
        parts.append(_UNIT_WORDS[n][0])
    return " ".join(parts)


def confusable_partners(span: NumberSpan) -> tuple[int, ...]:
    """Amounts this one is commonly misheard as (only for single-word numbers)."""
    if span.word and span.word in UNITS:
        return CONFUSABLE.get(span.value, ())
    return ()
