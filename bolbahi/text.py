"""Text normalisation shared by the parser, number reader and name matcher.

Speech recognisers return Hindi in Devanagari, in Latin script, as digits, or as
a mix of all three ("रेखा 100 रुपए बचत", "Rekha ki EMI 500"). Everything is
normalised to one form first, so each lexicon only needs a word once per script.
"""

from __future__ import annotations

import re
import unicodedata

NUKTA = "़"          # ़  (ज़ -> ज, ड़ -> ड)
CHANDRABINDU = "ँ"   # ँ  -> ं
ANUSVARA = "ं"
_DEV_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def norm(text: str) -> str:
    """Normalise an utterance: one script form, no punctuation, single spaces."""
    t = unicodedata.normalize("NFD", text or "")
    t = t.replace(NUKTA, "").replace(CHANDRABINDU, ANUSVARA)
    t = unicodedata.normalize("NFC", t)
    t = t.translate(_DEV_DIGITS).lower()
    t = re.sub(r"(?<=\d),(?=\d)", "", t)                 # 1,540 -> 1540
    t = re.sub(r"(?<!\d)\.|\.(?!\d)", " ", t)            # keep 2.5, drop full stops
    t = re.sub(r"[-–—‑]", " ", t)                        # सौ-सौ, 100-100, "100 – 100": no minus signs in speech
    t = t.replace("₹", " ")
    t = re.sub(r"(?<=\d)(?=[^\d\s.])", " ", t)           # 100रुपये -> 100 रुपये
    t = re.sub(r"[।॥,!?;:\"'“”‘’()\[\]{}/]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def tokens(text: str) -> list[str]:
    return norm(text).split()


def wordset(*words: str) -> frozenset[str]:
    """Build a lexicon set whose entries are normalised exactly like input."""
    return frozenset(norm(w) for w in words)


# --- phonetic key for fuzzy name matching ---------------------------------

_DEV_LONG_TO_SHORT = str.maketrans({
    "ी": "ि", "ू": "ु", "ई": "इ", "ऊ": "उ", "ं": "", "ॉ": "ो", "ै": "े", "ौ": "ो",
})


def phonetic_key(word: str) -> str:
    """Collapse spellings that sound alike: Suneeta = Sunita, सुनीता = सुनिता."""
    w = norm(word)
    if re.search(r"[ऀ-ॿ]", w):
        return w.translate(_DEV_LONG_TO_SHORT)
    w = w.replace("ee", "i").replace("oo", "u").replace("aa", "a")
    w = w.replace("w", "v").replace("ph", "f").replace("z", "j")
    w = re.sub(r"(?<=[bcdgjklmnprstv])h", "", w)        # kh->k, sh->s, th->t
    w = re.sub(r"(.)\1+", r"\1", w)                       # double letters
    return w


def edit_distance(a: str, b: str) -> int:
    if a == b:
        return 0
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def sounds_like(a: str, b: str) -> bool:
    ka, kb = phonetic_key(a), phonetic_key(b)
    if ka == kb:
        return True
    if min(len(ka), len(kb)) >= 4:
        return edit_distance(ka, kb) <= 1
    return False


def rupees(n: int) -> str:
    """Indian digit grouping: 123456 -> 1,23,456."""
    sign = "-" if n < 0 else ""
    s = str(abs(int(n)))
    if len(s) <= 3:
        return sign + s
    head, tail = s[:-3], s[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return sign + ",".join(groups + [tail])
