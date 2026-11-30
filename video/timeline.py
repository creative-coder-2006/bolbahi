"""The demo video's master timeline.

Every time here is a time in the FINAL video. The teleprompter is rendered from
this file, the presenter's recording is laid on it, and the app run is cut to
fit it, so audio and picture stay in sync.

    python video/timeline.py        -> writes video/timeline.json and prints the plan
"""

from __future__ import annotations

import json
import re
from pathlib import Path

NARRATE_WPS = 2.75      # English narration, words per second
COMMAND_WPS = 2.2       # Hindi lines spoken to the app
LATENCY = 0.35          # user line -> app reply (trimmed in the edit)
GAP = 0.45              # app reply -> next line

# (scene, kind, text, extra)
#   kind N = you narrate (English), C = you speak to the app (Hindi),
#        A = the app replies (stay silent; extra = seconds on screen),
#        S = silent screen action (extra = seconds)
SCRIPT = [
    ("Hook", "N", "Every week, ten crore women in India's self-help groups say their money out loud. Only one of them writes it down.", None),
    ("The problem", "N", "Many of them can't read the register. And when the books break, bank loans stop.", None),
    ("The problem", "N", "I'm Surya, and I built BolBahi: the group ledger you speak to, and that speaks back.", None),
    ("The live app", "N", "This is the live link the judges can open. One shared phone, twelve members. I hold the mic and speak Hindi.", None),

    ("Start and attendance", "C", "BolBahi, meeting shuru karo.", "BolBahi, start the meeting."),
    ("Start and attendance", "A", "दुर्गा महिला समूह की बैठक शुरू। हाज़िरी बोलिए…", 3.4),
    ("Start and attendance", "C", "Sab haazir, Savitri aur Lakshmi nahi aayi.", "Everyone's here except Savitri and Lakshmi."),
    ("Start and attendance", "A", "12 में से 10 हाज़िर। सावित्री और लक्ष्मी नहीं आईं।", 3.4),

    ("Read back, then haan", "C", "Rekha, sau rupaye bachat.", "Rekha, ₹100 savings."),
    ("Read back, then haan", "A", "रेखा, बचत, सौ रुपये। सही है?", 2.6),
    ("Read back, then haan", "C", "Haan.", "Yes."),
    ("Read back, then haan", "A", "दर्ज ✓", 1.4),
    ("Read back, then haan", "N", "Nothing is saved until the group hears it and says haan.", None),

    ("Two members, same name", "C", "Sunita, sau rupaye bachat.", "Sunita, ₹100 savings."),
    ("Two members, same name", "A", "कौन सी सुनीता, रमेश जी वाली या मोहन जी वाली?", 3.4),
    ("Two members, same name", "C", "Ramesh ji wali.", "Ramesh ji's wife."),
    ("Two members, same name", "A", "सुनीता (रमेश जी वाली), बचत, सौ रुपये। सही है?", 3.2),
    ("Two members, same name", "C", "Haan.", "Yes."),
    ("Two members, same name", "A", "दर्ज ✓", 1.4),

    ("Eight entries, one sentence", "C", "Baaki sabne sau-sau jama kiye, Geeta ne pachaas.", "Everyone else saved ₹100 each, Geeta ₹50."),
    ("Eight entries, one sentence", "A", "7 सदस्य सौ-सौ, गीता पचास। कुल 750 रुपये। सही है?", 3.8),
    ("Eight entries, one sentence", "C", "Haan.", "Yes."),
    ("Eight entries, one sentence", "A", "दर्ज ✓", 1.4),

    ("Fix a mistake", "C", "Galti, Rekha ka sau nahi, do sau.", "Mistake: Rekha's was ₹200, not ₹100."),
    ("Fix a mistake", "A", "रेखा की बचत: 100 की जगह 200। पुरानी एंट्री उलटी होगी, नई जुड़ेगी। सही है?", 4.2),
    ("Fix a mistake", "C", "Haan.", "Yes."),
    ("Fix a mistake", "A", "सुधार दर्ज ✓", 1.4),

    ("Loan instalment", "C", "Rekha ki kisht paanch sau.", "Rekha's instalment, ₹500."),
    ("Loan instalment", "A", "रेखा, किस्त 500: ब्याज 40, मूल 460। बाकी लोन 1,540। सही है?", 4.4),
    ("Loan instalment", "C", "Haan.", "Yes."),
    ("Loan instalment", "A", "दर्ज ✓", 1.4),

    ("New loan, objection window", "C", "Meena ko do hazaar, das mahine, bachche ki fees.", "₹2,000 to Meena, 10 months, for school fees."),
    ("New loan, objection window", "A", "मीना को 2,000 रुपये, दस महीने… कोई आपत्ति हो तो अभी बोलिए।", 4.2),
    ("New loan, objection window", "S", "10-second objection window (sped up)", 2.4),
    ("New loan, objection window", "A", "किसी ने आपत्ति नहीं की। लोन दर्ज ✓", 2.0),

    ("Blind cash count", "C", "Hisaab sunao.", "Read out the totals."),
    ("Blind cash count", "A", "…अब कैश गिनकर बताइए, हाथ में कितने रुपये हैं?", 4.2),
    ("Blind cash count", "C", "Saat sau.", "₹700."),
    ("Blind cash count", "A", "हिसाब 750 कहता है, आपने 700 बताया। 50 रुपये का अंतर। दोबारा गिनें?", 4.0),
    ("Blind cash count", "C", "Saadhe saat sau.", "₹750."),
    ("Blind cash count", "A", "हिसाब मिल गया: 750 रुपये ✓", 2.2),

    ("Seal the meeting", "C", "Meeting band karo.", "Close the meeting."),
    ("Seal the meeting", "A", "बैठक बंद। आज की बही पर मोहर लग गई…", 3.0),

    ("Why you can trust it", "N", "Every entry keeps the words spoken, a voice receipt and a hash chain. Change one rupee behind its back, and the ledger points straight at it.", None),
    ("Her own balance", "N", "And on any day, a missed call gets her own balance back. Only hers.", None),
    ("Her own balance", "A", "सुनीता जी, नमस्ते। आपकी बचत 2,500 रुपये है। लोन बाकी 1,500 रुपये…", 5.4),
    ("Close", "N", "No AI does the maths. Nothing can be edited. And a woman who can't read can finally check her own money. That's BolBahi.", None),
    ("Close", "S", "End card", 2.0),
]


def syllables(word: str) -> float:
    w = re.sub(r"[^a-zA-Z]", "", word).lower()
    groups = len(re.findall(r"[aeiouy]+", w)) or 1
    if w.endswith("e") and groups > 1 and not w.endswith(("le", "ee")):
        groups -= 1
    return float(groups)


def word_times(text: str, t0: float, t1: float) -> list[dict]:
    words = text.split()
    weights = []
    for w in words:
        wt = syllables(w)
        if w.endswith((",", ":", ";")):
            wt += 0.8
        elif w.endswith((".", "?", "!")):
            wt += 1.3
        weights.append(wt)
    # the final word's trailing pause should not stretch the highlight
    weights[-1] = syllables(words[-1]) + 0.3
    total = sum(weights)
    out, t = [], t0
    for w, wt in zip(words, weights):
        d = (t1 - t0) * wt / total
        out.append({"w": w, "t0": round(t, 3), "t1": round(t + d, 3)})
        t += d
    return out


def build() -> dict:
    items = []
    t = 0.8
    prev_kind = None
    for scene, kind, text, extra in SCRIPT:
        if prev_kind is not None:
            if prev_kind in ("C",) and kind == "A":
                t += LATENCY
            elif prev_kind == "N" and kind == "N":
                t += 0.6
            else:
                t += GAP
        if kind in ("N", "C"):
            n = len(text.split())
            dur = max(0.7, n / (NARRATE_WPS if kind == "N" else COMMAND_WPS))
            item = {"scene": scene, "kind": kind, "text": text, "start": round(t, 3),
                    "end": round(t + dur, 3), "words": word_times(text, t, t + dur)}
            if kind == "C":
                item["meaning"] = extra
        else:
            dur = float(extra)
            item = {"scene": scene, "kind": kind, "text": text, "start": round(t, 3),
                    "end": round(t + dur, 3)}
        items.append(item)
        t += dur
        prev_kind = kind
    return {"duration": round(t, 3), "items": items}


if __name__ == "__main__":
    tl = build()
    Path(__file__).with_name("timeline.json").write_text(
        json.dumps(tl, ensure_ascii=False, indent=1), encoding="utf-8")
    for it in tl["items"]:
        m, s = divmod(it["start"], 60)
        print(f"{int(m)}:{s:05.2f}  {it['kind']}  {it['text'][:70]}")
    print(f"TOTAL {tl['duration']:.1f}s = {int(tl['duration'] // 60)}:{tl['duration'] % 60:04.1f}")
