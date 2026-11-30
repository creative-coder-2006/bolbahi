"""The meeting conversation: hear -> parse -> read back -> "haan" -> lock.

One Dialog per group. It is a small state machine; every state has exactly one
question it is waiting on, so a silence can always be answered by asking that
question again, and a wrong answer can always be repaired in place.

Modes
  idle          no meeting open
  open          meeting open, waiting for a new entry
  confirm       read an entry back, waiting for haan / nahi
  repair        "kya galat hai, naam ya rakam?"
  ask_member    need a name
  ask_amount    need an amount
  ask_kind      bachat or kisht?
  choose_member two members match ("kaun si Sunita?")
  choose_amount recogniser unsure between two amounts ("saath ya sattar?")
  leader_ok     loan to the leader: two other members must say haan by name
  objection     10-second objection window before a loan locks
  cash_count    blind cash count at the end of the meeting
  cash_recount  count did not match the books
"""

from __future__ import annotations

import time
from collections import deque
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone

from . import db as D
from . import ledger as L
from .ledger import (Ledger, check_loan, compute_books, meeting_totals, present_members,
                     reversed_seqs, split_repayment)
from .numbers import confusable_partners, hindi_words, parse_amount
from .parser import REPAY, SAVINGS, Parsed, parse
from .text import rupees

LOW_CONFIDENCE = 0.85
OBJECTION_SECONDS = 10
DEFAULT_LOAN_MONTHS = 10
MONTHS_HI = ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर",
             "अक्टूबर", "नवंबर", "दिसंबर"]
TYPE_HI = {L.SAVINGS: "बचत", L.REPAYMENT: "किस्त", L.LOAN_OUT: "लोन"}
TYPE_EN = {L.SAVINGS: "savings", L.REPAYMENT: "instalment", L.LOAN_OUT: "loan"}
MONEY_KINDS = ("savings", "repayment", "loan", "correction", "bulk_savings")


@dataclass
class Utterance:
    text: str
    confidence: float | None = None
    alternatives: list[dict] = field(default_factory=list)   # [{"text", "confidence"}]
    audio_sha: str | None = None
    source: str = "voice"                                     # voice | typed | button | guided (the Start-here demo)


@dataclass
class Say:
    hi: str
    en: str
    tone: str = "info"          # info | ask | ok | warn | error


@dataclass
class Proposal:
    kind: str | None
    member_id: int | None = None
    amount: int | None = None
    meta: dict = field(default_factory=dict)
    transcript: str = ""
    confidence: float | None = None
    audio_sha: str | None = None
    double_needed: bool = False
    double_done: bool = False
    note: Say | None = None


@dataclass
class Turn:
    say: Say | None
    listen: bool = False
    timer: dict | None = None
    choices: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"say": asdict(self.say) if self.say else None, "listen": self.listen,
                "timer": self.timer, "choices": self.choices}


YES_NO = [{"say": "हाँ", "hi": "हाँ", "en": "Yes"}, {"say": "नहीं", "hi": "नहीं", "en": "No"}]


class Dialog:
    def __init__(self, conn, group_id: int = 1):
        self.conn = conn
        self.gid = group_id
        self.ledger = Ledger(conn)
        self.mode = "idle"
        self.queue: list[Proposal] = []
        self.choices: list[dict] = []
        self.deadline: float | None = None
        self.silence = 0
        self.last_ask: Turn | None = None
        self.counted: int | None = None
        self.cash_counted = False
        self.leader_yes: set[int] = set()
        self.meeting_id: int | None = None
        self.log: deque = deque(maxlen=80)
        self._resume()

    # ------------------------------------------------------------------ data
    @property
    def group(self) -> dict:
        return D.group(self.conn, self.gid)

    def members(self) -> list[dict]:
        return D.members(self.conn, self.gid)

    def member(self, mid: int) -> dict:
        return next(m for m in self.members() if m["id"] == mid)

    def entries(self) -> list[L.Entry]:
        return self.ledger.entries(self.gid)

    def books(self) -> L.Books:
        return compute_books(self.entries())

    def _resume(self) -> None:
        row = self.conn.execute(
            "SELECT id FROM meetings WHERE group_id=? AND status='open' ORDER BY id DESC LIMIT 1",
            (self.gid,)).fetchone()
        if row:
            self.meeting_id = row["id"]
            self.mode = "open"
            self.cash_counted = any(e.type == L.CASH_COUNT and e.meeting_id == self.meeting_id
                                    for e in self.entries())

    def nm(self, mid: int) -> tuple[str, str]:
        """Display name; adds the husband's name when two members share a name."""
        ms = self.members()
        m = next(x for x in ms if x["id"] == mid)
        twins = [x for x in ms if x["name_hi"] == m["name_hi"]]
        if len(twins) > 1 and m.get("husband_hi"):
            return (f"{m['name_hi']} ({m['husband_hi']} जी वाली)",
                    f"{m['name_en']} (w/o {m['husband_en']})")
        return m["name_hi"], m["name_en"]

    # ------------------------------------------------------------ replying
    def _log(self, who: str, **kw) -> None:
        self.log.append({"who": who, "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), **kw})

    def _reply(self, say: Say | None, *, listen: bool = False, timer: dict | None = None,
               choices: list[dict] | None = None, ask: bool = False) -> Turn:
        t = Turn(say, listen, timer, choices or [])
        self.choices = t.choices
        if say:
            self._log("bot", hi=say.hi, en=say.en, tone=say.tone)
        if ask:
            self.last_ask = t
        return t

    def _ask(self, mode: str, say: Say, choices: list[dict] | None = None) -> Turn:
        self.mode = mode
        say.tone = "ask"
        return self._reply(say, listen=True, choices=choices, ask=True)

    def _info(self, hi: str, en: str, tone: str = "info", listen: bool = False) -> Turn:
        return self._reply(Say(hi, en, tone), listen=listen)

    # ------------------------------------------------------------- entry API
    def handle(self, u: Utterance) -> Turn:
        self.silence = 0
        text = (u.text or "").strip()
        self._log("user", text=text, confidence=u.confidence, source=u.source)
        if not text:
            return self._ask(self.mode if self.mode != "idle" else "idle",
                             Say("कुछ सुनाई नहीं दिया। फिर से बोलिए।",
                                 "I didn't catch that. Please say it again."))
        p = parse(text, self.members())
        if p.cancel and self.queue:
            return self._cancel()
        if p.intent == "help" and self.mode in ("idle", "open"):
            return self._help()
        if self.mode == "idle":
            if p.intent == "start":
                return self._start(u)
            if p.intent == "query":
                return self._query(p, u)
            return self._info("अभी कोई बैठक चालू नहीं है। 'मीटिंग शुरू करो' बोलिए।",
                              "No meeting is open. Say 'meeting shuru karo'.", "ask")
        handler = getattr(self, f"_on_{self.mode}", None)
        if handler is None or self.mode == "open":
            return self._on_open(p, u)
        return handler(p, u)

    def silence_event(self) -> Turn:
        if self.mode == "objection":
            return self._objection_tick()
        if self.mode in ("idle", "open") or not self.last_ask:
            return Turn(None)
        self.silence += 1
        if self.silence == 1:
            t = self.last_ask
            self._log("bot", hi=t.say.hi, en=t.say.en, tone="ask")
            return Turn(t.say, True, t.timer, t.choices)
        return self._reply(Say("ठीक है, जब तैयार हों तब माइक दबाकर बोलिए।",
                               "Okay. Press the mic when you're ready.", "info"),
                           choices=self.choices)

    def noise_event(self) -> Turn:
        """The browser heard loud sound but no words."""
        if self.mode == "objection":
            return self._objection_tick()
        say = Say("बहुत शोर है, फ़ोन पास लाकर बोलिए।", "It's very noisy. Bring the phone closer and speak.",
                  "warn")
        self._log("bot", hi=say.hi, en=say.en, tone=say.tone)
        asking = self.mode not in ("idle", "open")
        return Turn(say, asking, None, self.choices if asking else [])

    def objection_timeout(self) -> Turn:
        if self.mode != "objection" or not self.queue:
            return Turn(None)
        if self.deadline and time.time() < self.deadline - 1.0:
            return self._objection_tick()
        done = self._commit(self.queue[0])
        return self._then(Say("किसी ने आपत्ति नहीं की। " + done.hi,
                              "No objection. " + done.en, "ok"))

    # ---------------------------------------------------------- open state
    def _on_open(self, p: Parsed, u: Utterance) -> Turn:
        it = p.intent
        if it == "start":
            return self._info("बैठक पहले से चालू है। बोलिए।", "The meeting is already open.")
        if it == "close":
            return self._close()
        if it == "totals":
            return self._totals()
        if it == "attendance":
            return self._attendance(p, u)
        if it == "query":
            return self._query(p, u)
        if it == "correction":
            return self._correction(p, u)
        if it in ("savings", "repayment", "loan", "bulk_savings", "money_unclear"):
            return self._money(p, u)
        if it in ("yes", "no", "objection"):
            return self._info("अभी कोई सवाल नहीं पूछा गया था। नई एंट्री बोलिए।",
                              "Nothing was pending. Say a new entry.")
        return self._help(unknown=True)

    def _help(self, unknown: bool = False) -> Turn:
        pre_hi = "समझ नहीं आया। " if unknown else ""
        pre_en = "I didn't understand. " if unknown else ""
        return self._info(
            pre_hi + "ऐसे बोलिए: 'रेखा, सौ रुपये बचत'। 'रेखा की किस्त पाँच सौ'। "
                     "'मीना को दो हज़ार, दस महीने'। 'हिसाब सुनाओ'।",
            pre_en + "Try: 'Rekha, sau rupaye bachat'. 'Rekha ki kisht paanch sau'. "
                     "'Meena ko do hazaar, das mahine'. 'Hisaab sunao'.",
            "warn" if unknown else "info")

    # --------------------------------------------------------- start/close
    def _start(self, u: Utterance) -> Turn:
        cur = self.conn.execute("INSERT INTO meetings (group_id, date, status) VALUES (?,?,'open')",
                                (self.gid, date.today().isoformat()))
        self.conn.commit()
        self.meeting_id = cur.lastrowid
        self.cash_counted = False
        self.queue.clear()
        self.ledger.append(self.gid, self.meeting_id, L.MEETING_OPEN, transcript=u.text,
                           confidence=u.confidence, audio_sha=u.audio_sha)
        self.mode = "open"
        g = self.group
        return self._info(f"{g['name_hi']} की बैठक शुरू। हाज़िरी बोलिए, जैसे 'सब हाज़िर' या 'रेखा हाज़िर'।",
                          f"{g['name_en']} meeting started. Take attendance: 'sab haazir' or 'Rekha haazir'.",
                          "ok")

    def _close(self) -> Turn:
        if self.queue:
            return self._info("पहले चालू एंट्री पूरी कीजिए।", "Finish the pending entry first.", "warn")
        if not self.cash_counted:
            return self._info("बैठक बंद करने से पहले कैश गिनती ज़रूरी है। 'हिसाब सुनाओ' बोलिए।",
                              "Count the cash before closing. Say 'hisaab sunao'.", "warn")
        n = sum(1 for e in self.entries() if e.meeting_id == self.meeting_id)
        head = self.ledger.head(self.gid)
        e = self.ledger.append(self.gid, self.meeting_id, L.MEETING_SEALED,
                               meta={"sealed_head": head, "entries": n})
        self.conn.execute("UPDATE meetings SET status='sealed', seal=? WHERE id=?",
                          (e.hash, self.meeting_id))
        self.conn.commit()
        self.meeting_id = None
        self.mode = "idle"
        self.cash_counted = False
        code = e.hash[:4].upper()
        return self._info(f"बैठक बंद। आज की बही पर मोहर लग गई: {' '.join(code)}। सबको धन्यवाद!",
                          f"Meeting closed. Today's ledger is sealed: {code}. Thank you!", "ok")

    # ----------------------------------------------------------- attendance
    def _attendance(self, p: Parsed, u: Utterance) -> Turn:
        all_ids = [m["id"] for m in self.members()]
        if p.all_word:
            absent: set[int] = set()
            for mention in p.members:
                ids = self._narrow(mention.ids, p)
                if len(ids) > 1:
                    return self._info("दो सदस्यों का एक ही नाम है। नंबर के साथ बोलिए, जैसे 'सुनीता नंबर आठ'।",
                                      "Two members share that name. Add the number, e.g. 'Sunita number 8'.",
                                      "ask", listen=True)
                absent |= set(ids)
            return self._commit_attendance(sorted(set(all_ids) - absent), sorted(absent), u)
        prop = self._prop(u, "attendance")
        prop.meta["absent"] = p.absent_word
        prop.meta["_cands"] = self._candidates(p)
        return self._run([prop])

    def _commit_attendance(self, present: list[int], absent: list[int], u: Utterance | None) -> Turn:
        self.ledger.append(self.gid, self.meeting_id, L.ATTENDANCE,
                           meta={"present": present, "absent": absent},
                           transcript=u.text if u else "", confidence=u.confidence if u else None,
                           audio_sha=u.audio_sha if u else None)
        here = present_members(self.entries(), self.meeting_id)
        total = len(self.members())
        hi = f"{total} में से {len(here)} हाज़िर।"
        en = f"{len(here)} of {total} present."
        if absent:
            names = [self.nm(a) for a in absent]
            hi += " " + " और ".join(n[0] for n in names) + " नहीं आईं।"
            en += " Absent: " + ", ".join(n[1] for n in names) + "."
        elif len(present) <= 2:
            names = [self.nm(a) for a in present]
            hi = " और ".join(n[0] for n in names) + " हाज़िर। " + hi
            en = " and ".join(n[1] for n in names) + " present. " + en
        return self._info(hi, en, "ok")

    # ---------------------------------------------------------------- query
    def _query(self, p: Parsed, u: Utterance) -> Turn:
        prop = self._prop(u, "query")
        prop.meta["_cands"] = self._candidates(p)
        return self._run([prop])

    def _answer_query(self, prop: Proposal) -> Turn:
        self.queue.pop(0)
        self.mode = "open" if self.meeting_id else "idle"
        mb = self.books().m(prop.member_id)
        hi_n, en_n = self.nm(prop.member_id)
        hi = f"{hi_n}: बचत {rupees(mb.savings)} रुपये। "
        en = f"{en_n}: savings ₹{rupees(mb.savings)}. "
        if mb.loan > 0:
            hi += f"लोन बाकी {rupees(mb.loan)} रुपये।"
            en += f"Loan outstanding ₹{rupees(mb.loan)}."
        else:
            hi += "कोई लोन बाकी नहीं।"
            en += "No loan outstanding."
        return self._info(hi, en, "info")

    # ---------------------------------------------------------------- money
    def _prop(self, u: Utterance, kind: str | None) -> Proposal:
        return Proposal(kind=kind, transcript=u.text, confidence=u.confidence, audio_sha=u.audio_sha)

    def _narrow(self, ids: list[int], p: Parsed) -> list[int]:
        if len(ids) <= 1:
            return ids
        out = ids
        if p.member_no:
            out = [i for i in out if self.member(i)["number"] == p.member_no] or out
        if len(out) > 1 and p.husband_of:
            out = [i for i in out if i in p.husband_of] or out
        return out

    def _candidates(self, p: Parsed) -> list[int]:
        if p.members:
            return self._narrow(p.members[0].ids, p)
        ms = self.members()
        if p.member_no:
            return [m["id"] for m in ms if m["number"] == p.member_no]
        if p.husband_of:
            return list(p.husband_of)
        return []

    def _amount_from(self, p: Parsed, u: Utterance) -> tuple[int | None, list[int] | None]:
        """The amount, or two choices when the recogniser is unsure."""
        span = next((a for a in p.amounts if not a.each), p.amount)
        if not span:
            return None, None
        values = [span.value]
        for alt in (u.alternatives or [])[1:4]:
            a = parse_amount(alt.get("text", ""))
            if a and a not in values:
                values.append(a)
        if len(values) > 1:
            return None, values[:2]
        if u.confidence is not None and u.confidence < LOW_CONFIDENCE:
            partners = confusable_partners(span)
            if partners:
                return None, [span.value, partners[0]]
        return span.value, None

    def _money(self, p: Parsed, u: Utterance) -> Turn:
        kind = None if p.intent == "money_unclear" else p.intent
        if kind == "bulk_savings":
            return self._bulk(p, u)
        if len(p.members) > 1:
            singles = [m for m in p.members if len(m.ids) == 1]
            amounts = [a for a in p.amounts if not a.each]
            if kind in ("savings", "repayment") and len(singles) == len(p.members) == len(amounts):
                props = []
                for m, a in zip(p.members, amounts):
                    pr = self._prop(u, kind)
                    pr.member_id, pr.amount = m.ids[0], a.value
                    props.append(pr)
                return self._run(props, intro=Say(f"{len(props)} एंट्री सुनीं, एक-एक करके पूछती हूँ।",
                                                  f"Heard {len(props)} entries; confirming one at a time."))
            return self._info("एक साथ कई नाम सुने। एक-एक करके बोलिए, जैसे 'रेखा, सौ रुपये बचत'।",
                              "Heard several names at once. Please say one entry at a time.", "warn")
        prop = self._prop(u, kind)
        prop.meta["_cands"] = self._candidates(p)
        if p.months:
            prop.meta["months"] = p.months
        if p.purpose:
            prop.meta["purpose"] = p.purpose
        prop.amount, choices = self._amount_from(p, u)
        if choices:
            prop.meta["_amount_choices"] = choices
        return self._run([prop])

    def _bulk(self, p: Parsed, u: Utterance) -> Turn:
        entries = self.entries()
        here = present_members(entries, self.meeting_id)
        if not here:
            return self._info("पहले हाज़िरी लीजिए। 'सब हाज़िर' बोलिए।",
                              "Take attendance first. Say 'sab haazir'.", "warn", listen=True)
        rev = reversed_seqs(entries)
        paid = {e.member_id for e in entries if e.meeting_id == self.meeting_id
                and e.type == L.SAVINGS and e.seq not in rev}
        each_span = next((a for a in p.amounts if a.each), None)
        others = [a for a in p.amounts if not a.each]
        each = each_span.value if each_span else (others.pop(0).value if others and not p.members else None)
        if each is None:
            return self._ask("open", Say("हर सदस्य ने कितना जमा किया? जैसे 'सबने सौ-सौ जमा किए'।",
                                         "How much did each member save? e.g. 'sabne sau-sau'."))
        exceptions: dict[int, int] = {}
        for mention in p.members:
            ids = self._narrow(mention.ids, p)
            nxt = next((a for a in others if a.start > mention.pos), None)
            if len(ids) == 1 and nxt:
                exceptions[ids[0]] = nxt.value
                others.remove(nxt)
        items = []
        for m in self.members():
            if m["id"] in here and m["id"] not in paid:
                items.append([m["id"], exceptions.get(m["id"], each)])
        for mid, amt in exceptions.items():
            if mid not in here and mid not in paid:
                items.append([mid, amt])
        if not items:
            return self._info("आज सब हाज़िर सदस्यों की बचत पहले से दर्ज है।",
                              "Savings are already recorded for everyone present.", "warn")
        prop = self._prop(u, "bulk_savings")
        prop.amount = sum(a for _, a in items)
        prop.meta = {"items": items, "each": each}
        return self._run([prop])

    def _correction(self, p: Parsed, u: Utterance) -> Turn:
        cands = self._candidates(p)
        if len(cands) != 1:
            return self._info("किसकी एंट्री सुधारनी है? नाम के साथ बोलिए, जैसे 'गलती, रेखा का सौ नहीं, दो सौ'।",
                              "Whose entry? e.g. 'galti, Rekha ka sau nahi, do sau'.", "ask", listen=True)
        mid = cands[0]
        vals = [a.value for a in p.amounts]
        old, new = (vals[0], vals[1]) if len(vals) >= 2 else (None, vals[0] if vals else None)
        entries = self.entries()
        rev = reversed_seqs(entries)
        target = None
        for e in reversed(entries):
            if (e.meeting_id == self.meeting_id and e.member_id == mid and e.seq not in rev
                    and e.type in (L.SAVINGS, L.REPAYMENT, L.LOAN_OUT)
                    and (old is None or e.amount == old)):
                target = e
                break
        hi_n, en_n = self.nm(mid)
        if not target:
            o = f"{rupees(old)} वाली " if old else ""
            return self._info(f"आज {hi_n} की {o}कोई एंट्री नहीं मिली।",
                              f"No entry{' of ₹' + rupees(old) if old else ''} for {en_n} today.", "warn")
        prop = self._prop(u, "correction")
        prop.member_id = mid
        prop.amount = new
        prop.meta = {"target_seq": target.seq, "target_type": target.type, "old": target.amount}
        return self._run([prop])

    # ------------------------------------------------------ queue / slots
    def _run(self, props: list[Proposal], intro: Say | None = None) -> Turn:
        self.queue = props
        t = self._advance()
        if intro and t.say:
            t.say = Say(intro.hi + " " + t.say.hi, intro.en + " " + t.say.en, t.say.tone)
        return t

    def _advance(self) -> Turn:
        if not self.queue:
            self.mode = "open" if self.meeting_id else "idle"
            return Turn(None)
        prop = self.queue[0]
        if prop.member_id is None and prop.kind != "bulk_savings":
            cands = prop.meta.get("_cands") or []
            if len(cands) > 1:
                return self._choose_member(cands)
            if len(cands) == 1:
                prop.member_id = cands[0]
            else:
                return self._ask("ask_member", Say("किसकी? नाम बोलिए।", "Whose? Say the name."))
        if prop.kind in MONEY_KINDS and prop.amount is None:
            amb = prop.meta.pop("_amount_choices", None)
            if amb:
                return self._choose_amount(amb)
            return self._ask("ask_amount", Say("कितने रुपये? फिर से बोलिए।", "How many rupees? Please say it again."))
        if prop.kind is None:
            return self._ask("ask_kind", Say("बचत है या किस्त?", "Savings or loan instalment?"),
                             [{"say": "बचत", "hi": "बचत", "en": "Savings"},
                              {"say": "किस्त", "hi": "किस्त", "en": "Instalment"}])
        return self._readback(prop)

    def _choose_member(self, cands: list[int]) -> Turn:
        choices = []
        for mid in cands:
            m = self.member(mid)
            hi_n, en_n = self.nm(mid)
            choices.append({"say": f"नंबर {m['number']}", "hi": f"{hi_n} · नं. {m['number']}",
                            "en": f"{en_n} · #{m['number']}"})
        m0 = self.member(cands[0])
        opts_hi = " या ".join(f"{self.member(c)['husband_hi']} जी वाली" for c in cands)
        return self._ask("choose_member",
                         Say(f"कौन सी {m0['name_hi']}, {opts_hi}?",
                             f"Which {m0['name_en']}? " + " or ".join(
                                 f"w/o {self.member(c)['husband_en']}" for c in cands) + "?"),
                         choices)

    def _choose_amount(self, values: list[int]) -> Turn:
        a, b = values[0], values[1]
        choices = [{"say": str(v), "hi": f"{hindi_words(v)} · {rupees(v)}", "en": f"₹{rupees(v)}"}
                   for v in (a, b)]
        return self._ask("choose_amount",
                         Say(f"{hindi_words(a)} या {hindi_words(b)}?",
                             f"₹{rupees(a)} or ₹{rupees(b)}?"), choices)

    # --------------------------------------------------------- readbacks
    def _readback(self, prop: Proposal) -> Turn:
        g = self.group
        if prop.kind == "attendance":
            self.queue.pop(0)
            mid = prop.member_id
            if prop.meta.get("absent"):
                return self._commit_attendance([], [mid], None)
            return self._commit_attendance([mid], [], None)
        if prop.kind == "query":
            return self._answer_query(prop)

        books = self.books()
        if prop.kind == "bulk_savings":
            items, each = prop.meta["items"], prop.meta["each"]
            n_each = sum(1 for _, a in items if a == each)
            ex = [(mid, a) for mid, a in items if a != each]
            ex_hi = "".join(f", {self.nm(mid)[0]} {hindi_words(a)}" for mid, a in ex)
            ex_en = "".join(f", {self.nm(mid)[1]} ₹{rupees(a)}" for mid, a in ex)
            w = hindi_words(each)
            say = Say(f"{n_each} सदस्य {w}-{w}{ex_hi}। कुल {rupees(prop.amount)} रुपये। सही है?",
                      f"{n_each} members ₹{rupees(each)} each{ex_en}. Total ₹{rupees(prop.amount)}. Correct?")
            if any(a > g["savings_default"] * g["unusual_multiple"] for _, a in items):
                prop.double_needed = True
            return self._confirm(prop, say)

        mid = prop.member_id
        hi_n, en_n = self.nm(mid)
        a = prop.amount
        m = self.member(mid)
        mb = books.m(mid)

        if prop.kind == "savings":
            if a > g["savings_default"] * g["unusual_multiple"]:
                prop.double_needed = True
            if self._saved_today(mid):
                prop.note = Say(f"ध्यान दें: {hi_n} की बचत आज पहले से दर्ज है।",
                                f"Note: {en_n}'s savings are already recorded today.", "warn")
            return self._confirm(prop, Say(f"{hi_n}, बचत, {hindi_words(a)} रुपये। सही है?",
                                           f"{en_n}, savings, ₹{rupees(a)}. Correct?"))

        if prop.kind == "repayment":
            if mb.loan <= 0:
                self.queue.pop(0)
                self.mode = "open"
                return self._info(f"{hi_n} का कोई लोन बाकी नहीं है। बचत हो तो 'बचत' के साथ बोलिए।",
                                  f"{en_n} has no loan outstanding. If it's savings, say 'bachat'.",
                                  "warn")
            interest, principal, new, rate = split_repayment(books, g, mid, a)
            if principal > mb.loan:
                prop.amount = None
                return self._ask("ask_amount", Say(
                    f"किस्त बकाया से ज़्यादा है। बाकी लोन {rupees(mb.loan)} और ब्याज {rupees(interest)} है। सही रकम बोलिए।",
                    f"That's more than she owes: ₹{rupees(mb.loan)} plus ₹{rupees(interest)} interest. Say the right amount."))
            prop.meta.update(interest=interest, principal=principal, rate=rate)
            return self._confirm(prop, Say(
                f"{hi_n}, किस्त {rupees(a)}: ब्याज {rupees(interest)}, मूल {rupees(principal)}। "
                f"बाकी लोन {rupees(new)}। सही है?",
                f"{en_n}, instalment ₹{rupees(a)}: interest ₹{rupees(interest)}, principal "
                f"₹{rupees(principal)}. Loan left ₹{rupees(new)}. Correct?"))

        if prop.kind == "loan":
            prop.meta.setdefault("months", DEFAULT_LOAN_MONTHS)
            prop.meta["rate"] = g["rate_monthly"]
            reasons = check_loan(books, g, m, a)
            if reasons:
                self.queue.pop(0)
                self.mode = "open"
                return self._info(f"{hi_n} को {rupees(a)} का लोन नहीं दे सकते। " + " ".join(r.hi for r in reasons),
                                  f"Can't give {en_n} a ₹{rupees(a)} loan. " + " ".join(r.en for r in reasons),
                                  "error")
            if m["role"] == "leader" and not prop.meta.get("_leader_ok"):
                self.leader_yes = set()
                return self._ask("leader_ok", Say(
                    f"{hi_n} अध्यक्ष हैं। उनके लोन के लिए दो और सदस्य अपना नाम लेकर 'हाँ' बोलें, जैसे 'रेखा, हाँ'।",
                    f"{en_n} is the leader. Two other members must say their name and 'haan'."))
            return self._objection_window(prop)

        if prop.kind == "correction":
            t = prop.meta["target_type"]
            return self._confirm(prop, Say(
                f"{hi_n} की {TYPE_HI[t]}: {rupees(prop.meta['old'])} की जगह {rupees(a)}। "
                f"पुरानी एंट्री उलटी होगी, नई जुड़ेगी। सही है?",
                f"{en_n}'s {TYPE_EN[t]}: ₹{rupees(a)} instead of ₹{rupees(prop.meta['old'])}. "
                f"The old entry is reversed and a new one added. Correct?"))
        raise ValueError(prop.kind)

    def _confirm(self, prop: Proposal, say: Say) -> Turn:
        if prop.note:
            say = Say(prop.note.hi + " " + say.hi, prop.note.en + " " + say.en)
        return self._ask("confirm", say, YES_NO)

    def _saved_today(self, mid: int) -> bool:
        entries = self.entries()
        rev = reversed_seqs(entries)
        return any(e.meeting_id == self.meeting_id and e.member_id == mid and e.type == L.SAVINGS
                   and e.seq not in rev for e in entries)

    def _objection_window(self, prop: Proposal) -> Turn:
        hi_n, en_n = self.nm(prop.member_id)
        mo = prop.meta["months"]
        pct = round(prop.meta["rate"] * 100, 2)
        purpose = prop.meta.get("purpose")
        self.mode = "objection"
        self.deadline = time.time() + OBJECTION_SECONDS
        say = Say(f"{hi_n} को {rupees(prop.amount)} रुपये, {hindi_words(mo)} महीने, {pct:g}% ब्याज"
                  f"{', ' + purpose if purpose else ''}। कोई आपत्ति हो तो अभी बोलिए।",
                  f"Loan to {en_n}: ₹{rupees(prop.amount)}, {mo} months, {pct:g}% a month"
                  f"{' (' + purpose + ')' if purpose else ''}. Any objection? Speak now.", "ask")
        return self._reply(say, listen=True,
                           timer={"seconds": OBJECTION_SECONDS, "event": "objection_timeout"},
                           choices=[{"say": "आपत्ति", "hi": "आपत्ति", "en": "Object"}], ask=True)

    def _objection_tick(self) -> Turn:
        remaining = max(1, int(round((self.deadline or time.time()) - time.time())))
        return Turn(None, True, {"seconds": remaining, "event": "objection_timeout"}, self.choices)

    # ---------------------------------------------------------- sub-modes
    def _on_confirm(self, p: Parsed, u: Utterance) -> Turn:
        prop = self.queue[0]
        if p.no or p.objection:
            if p.amounts and prop.kind in ("savings", "repayment", "loan", "correction"):
                prop.amount, choices = self._amount_from(p, u)
                if choices:
                    prop.meta["_amount_choices"] = choices
                prop.double_done = False
                return self._advance()
            if p.members and prop.kind in ("savings", "repayment", "loan"):
                prop.member_id = None
                prop.meta["_cands"] = self._candidates(p)
                return self._advance()
            return self._ask("repair", Say("क्या गलत है, नाम या रकम?", "What's wrong: the name or the amount?"),
                             [{"say": "नाम", "hi": "नाम", "en": "Name"},
                              {"say": "रकम", "hi": "रकम", "en": "Amount"},
                              {"say": "रद्द", "hi": "रद्द करें", "en": "Cancel"}])
        if p.yes:
            if prop.double_needed and not prop.double_done:
                prop.double_done = True
                return self._ask("confirm", Say(
                    f"{rupees(prop.amount)} रुपये आम से बहुत ज़्यादा है। पक्का सही है?",
                    f"₹{rupees(prop.amount)} is far above the usual. Are you sure?"), YES_NO)
            return self._then(self._commit(prop))
        return self._ask("confirm", Say("'हाँ' या 'नहीं' बोलिए।", "Please say 'haan' or 'nahi'."), YES_NO)

    def _on_repair(self, p: Parsed, u: Utterance) -> Turn:
        prop = self.queue[0]
        if p.members:
            prop.member_id = None
            prop.meta["_cands"] = self._candidates(p)
            return self._advance()
        if p.amounts:
            prop.amount, choices = self._amount_from(p, u)
            if choices:
                prop.meta["_amount_choices"] = choices
            prop.double_done = False
            return self._advance()
        if p.says_name:
            prop.member_id = None
            prop.meta.pop("_cands", None)
            return self._ask("ask_member", Say("सही नाम बोलिए।", "Say the right name."))
        if p.says_amount:
            prop.amount = None
            return self._ask("ask_amount", Say("सही रकम बोलिए।", "Say the right amount."))
        return self._ask("repair", Say("नाम गलत है या रकम?", "Is the name wrong, or the amount?"), self.choices)

    def _on_ask_member(self, p: Parsed, u: Utterance) -> Turn:
        cands = self._candidates(p)
        if not cands:
            return self._ask("ask_member", Say("यह नाम समूह में नहीं है। फिर से बोलिए।",
                                               "That name isn't in the group. Please say it again."))
        if not self.queue:
            self.mode = "open" if self.meeting_id else "idle"
            return self._on_open(p, u)
        self.queue[0].meta["_cands"] = cands
        return self._advance()

    def _on_choose_member(self, p: Parsed, u: Utterance) -> Turn:
        prop = self.queue[0]
        cands = prop.meta.get("_cands") or []
        pick = [c for c in cands if p.member_no and self.member(c)["number"] == p.member_no]
        if not pick and p.husband_of:
            pick = [c for c in cands if c in p.husband_of]
        if not pick and p.amounts:     # "teen" / "aath" said on its own
            pick = [c for c in cands if self.member(c)["number"] == p.amounts[0].value]
        if len(pick) == 1:
            prop.member_id = pick[0]
            return self._advance()
        return self._ask("choose_member", self.last_ask.say, self.choices)

    def _on_ask_amount(self, p: Parsed, u: Utterance) -> Turn:
        prop = self.queue[0]
        amount, choices = self._amount_from(p, u)
        if choices:
            return self._choose_amount(choices)
        if amount is None:
            return self._ask("ask_amount", Say("रकम समझ नहीं आई। कितने रुपये?", "I didn't get the amount. How many rupees?"))
        prop.amount = amount
        prop.double_done = False
        return self._advance()

    def _on_choose_amount(self, p: Parsed, u: Utterance) -> Turn:
        if p.amounts:
            self.queue[0].amount = p.amounts[0].value
            return self._advance()
        return self._ask("choose_amount", self.last_ask.say, self.choices)

    def _on_ask_kind(self, p: Parsed, u: Utterance) -> Turn:
        S = set(p.toks)
        if S & SAVINGS:
            self.queue[0].kind = "savings"
        elif S & REPAY:
            self.queue[0].kind = "repayment"
        else:
            return self._ask("ask_kind", self.last_ask.say, self.choices)
        return self._advance()

    def _on_leader_ok(self, p: Parsed, u: Utterance) -> Turn:
        prop = self.queue[0]
        if p.no or p.objection:
            return self._hold_loan(prop, u)
        if p.yes:
            for mention in p.members:
                ids = self._narrow(mention.ids, p)
                if len(ids) == 1 and ids[0] != prop.member_id:
                    self.leader_yes.add(ids[0])
        if len(self.leader_yes) >= 2:
            prop.meta["_leader_ok"] = True
            prop.meta["approved_by"] = sorted(self.leader_yes)
            return self._objection_window(prop)
        need = 2 - len(self.leader_yes)
        return self._ask("leader_ok", Say(f"{hindi_words(need)} और सदस्य नाम लेकर 'हाँ' बोलें।",
                                          f"{need} more member(s) must say their name and 'haan'."))

    def _on_objection(self, p: Parsed, u: Utterance) -> Turn:
        prop = self.queue[0]
        if p.objection or p.no:
            return self._hold_loan(prop, u)
        if p.yes:
            return self._then(self._commit(prop))
        t = self._objection_tick()
        t.say = Say("आपत्ति हो तो 'आपत्ति' बोलिए।", "To object, say 'aapatti'.", "ask")
        return t

    def _hold_loan(self, prop: Proposal, u: Utterance) -> Turn:
        self.ledger.append(self.gid, self.meeting_id, L.LOAN_HELD, member_id=prop.member_id,
                           amount=prop.amount or 0, meta={"months": prop.meta.get("months"),
                                                          "reason": "objection"},
                           transcript=u.text, confidence=u.confidence, audio_sha=u.audio_sha)
        self.queue.pop(0)
        self.mode = "open"
        hi_n, en_n = self.nm(prop.member_id)
        return self._info(f"{hi_n} का लोन रोका गया। चर्चा के बाद दोबारा बोलिए।",
                          f"{en_n}'s loan is on hold. Discuss, then say it again.", "warn")

    # ---------------------------------------------------------- cash count
    def _totals(self) -> Turn:
        if self.queue:
            return self._info("पहले चालू एंट्री पूरी कीजिए।", "Finish the pending entry first.", "warn")
        t = meeting_totals(self.entries(), self.meeting_id)
        return self._ask("cash_count", Say(
            f"आज बचत {rupees(t['savings'])} रुपये, किस्त {rupees(t['repayments'])} "
            f"(ब्याज {rupees(t['interest'])}), नया लोन {rupees(t['loans'])}। "
            f"अब कैश गिनकर बताइए, हाथ में कितने रुपये हैं?",
            f"Today: savings ₹{rupees(t['savings'])}, instalments ₹{rupees(t['repayments'])} "
            f"(interest ₹{rupees(t['interest'])}), new loans ₹{rupees(t['loans'])}. "
            f"Now count the cash: how much is in hand?"))

    def _on_cash_count(self, p: Parsed, u: Utterance) -> Turn:
        if not p.amounts:
            return self._ask("cash_count", Say("कितने रुपये गिने? रकम बोलिए।", "How much did you count?"))
        counted = p.amounts[0].value
        expected = self.books().cash
        if counted == expected:
            self._record_count(counted, expected, u)
            return self._info(f"हिसाब मिल गया: {rupees(counted)} रुपये। अब 'मीटिंग बंद करो' बोलिए।",
                              f"Cash matches the books: ₹{rupees(counted)}. Now say 'meeting band karo'.",
                              "ok")
        self.counted = counted
        diff = abs(expected - counted)
        return self._ask("cash_recount", Say(
            f"हिसाब {rupees(expected)} कहता है, आपने {rupees(counted)} बताया। "
            f"{rupees(diff)} रुपये का अंतर। दोबारा गिनें?",
            f"The books say ₹{rupees(expected)}, you counted ₹{rupees(counted)}. "
            f"A ₹{rupees(diff)} difference. Count again?"), YES_NO)

    def _on_cash_recount(self, p: Parsed, u: Utterance) -> Turn:
        if p.amounts:
            return self._on_cash_count(p, u)
        if p.no:
            expected = self.books().cash
            self._record_count(self.counted or 0, expected, u)
            diff = expected - (self.counted or 0)
            return self._info(f"{rupees(abs(diff))} रुपये का अंतर दर्ज कर लिया। यह फेडरेशन की रिपोर्ट में दिखेगा।",
                              f"₹{rupees(abs(diff))} difference recorded. It will show in the federation report.",
                              "warn")
        if p.yes:
            return self._ask("cash_count", Say("ठीक है, फिर से गिनकर बताइए।", "Okay, count again and tell me."))
        return self._ask("cash_recount", self.last_ask.say, YES_NO)

    def _record_count(self, counted: int, expected: int, u: Utterance) -> None:
        self.ledger.append(self.gid, self.meeting_id, L.CASH_COUNT, amount=0,
                           meta={"counted": counted, "expected": expected,
                                 "variance": counted - expected},
                           transcript=u.text, confidence=u.confidence, audio_sha=u.audio_sha)
        self.cash_counted = True
        self.mode = "open"

    # --------------------------------------------------------------- commit
    def _commit(self, prop: Proposal) -> Say:
        g = self.group
        kw = dict(transcript=prop.transcript, confidence=prop.confidence, audio_sha=prop.audio_sha)
        app = lambda typ, **k: self.ledger.append(self.gid, self.meeting_id, typ, **{**kw, **k})  # noqa: E731
        self.queue.pop(0)
        if prop.kind == "bulk_savings":
            for mid, amt in prop.meta["items"]:
                app(L.SAVINGS, member_id=mid, amount=amt, meta={"bulk": True})
            n = len(prop.meta["items"])
            return Say(f"दर्ज: {n} सदस्यों की बचत, कुल {rupees(prop.amount)} रुपये।",
                       f"Locked: savings for {n} members, total ₹{rupees(prop.amount)}.", "ok")
        hi_n, en_n = self.nm(prop.member_id)
        a = prop.amount
        if prop.kind == "savings":
            app(L.SAVINGS, member_id=prop.member_id, amount=a)
            return Say(f"दर्ज: {hi_n} की बचत {rupees(a)} रुपये।",
                       f"Locked: {en_n}, savings ₹{rupees(a)}.", "ok")
        if prop.kind == "repayment":
            interest, principal, new, rate = split_repayment(self.books(), g, prop.member_id, a)
            app(L.REPAYMENT, member_id=prop.member_id, amount=a,
                meta={"interest": interest, "principal": principal, "rate": rate})
            return Say(f"दर्ज: {hi_n} की किस्त {rupees(a)}। बाकी लोन {rupees(new)}।",
                       f"Locked: {en_n}, instalment ₹{rupees(a)}. Loan left ₹{rupees(new)}.", "ok")
        if prop.kind == "loan":
            meta = {k: v for k, v in prop.meta.items() if not k.startswith("_")}
            meta["objection_window_s"] = OBJECTION_SECONDS
            app(L.LOAN_OUT, member_id=prop.member_id, amount=a, meta=meta)
            return Say(f"लोन दर्ज: {hi_n} को {rupees(a)} रुपये।",
                       f"Loan locked: ₹{rupees(a)} to {en_n}.", "ok")
        if prop.kind == "correction":
            t_seq, t_type, old = prop.meta["target_seq"], prop.meta["target_type"], prop.meta["old"]
            app(L.REVERSAL, member_id=prop.member_id, amount=old,
                meta={"reverses": t_seq, "reason": "spoken correction"})
            if t_type == L.REPAYMENT:
                interest, principal, _, rate = split_repayment(self.books(), g, prop.member_id, a)
                app(L.REPAYMENT, member_id=prop.member_id, amount=a,
                    meta={"interest": interest, "principal": principal, "rate": rate, "corrects": t_seq})
            else:
                app(t_type, member_id=prop.member_id, amount=a, meta={"corrects": t_seq})
            return Say(f"सुधार दर्ज: {hi_n} की {TYPE_HI[t_type]} अब {rupees(a)} रुपये।",
                       f"Correction locked: {en_n}'s {TYPE_EN[t_type]} is now ₹{rupees(a)}.", "ok")
        raise ValueError(prop.kind)

    def _then(self, done: Say) -> Turn:
        if self.queue:
            t = self._advance()
            if t.say:
                t.say = Say(done.hi + " अगली: " + t.say.hi, done.en + " Next: " + t.say.en, t.say.tone)
            return t
        self.mode = "open" if self.meeting_id else "idle"
        return self._reply(done)

    def _cancel(self) -> Turn:
        self.queue.pop(0)
        if self.queue:
            t = self._advance()
            if t.say:
                t.say = Say("रद्द कर दिया। अगली: " + t.say.hi, "Cancelled. Next: " + t.say.en, t.say.tone)
            return t
        self.mode = "open" if self.meeting_id else "idle"
        return self._info("ठीक है, रद्द कर दिया।", "Okay, cancelled.", "warn")

    # ------------------------------------------------------------- phone
    def phone_callback(self, member_id: int) -> Say:
        """What the missed-call callback says. Only this member's own data."""
        mb = self.books().m(member_id)
        m = self.member(member_id)
        today = date.today()
        day = self.group["meeting_day"]
        due = today.replace(day=day) if today.day < day else (
            date(today.year + (today.month == 12), today.month % 12 + 1, day))
        hi = f"{m['name_hi']} जी, नमस्ते। आपकी बचत {rupees(mb.savings)} रुपये है।"
        en = f"Namaste {m['name_en']} ji. Your savings are ₹{rupees(mb.savings)}."
        if mb.loan > 0:
            hi += f" लोन बाकी {rupees(mb.loan)} रुपये। अगली किस्त {due.day} {MONTHS_HI[due.month - 1]} को।"
            en += f" Loan outstanding ₹{rupees(mb.loan)}. Next instalment on {due.strftime('%d %B')}."
        else:
            hi += " कोई लोन बाकी नहीं है।"
            en += " No loan outstanding."
        return Say(hi + " धन्यवाद।", en + " Thank you.", "info")

    # ------------------------------------------------------------ snapshot
    def snapshot(self) -> dict:
        entries = self.entries()
        books = compute_books(entries)
        rev = reversed_seqs(entries)
        mid = self.meeting_id
        totals = meeting_totals(entries, mid) if mid else None
        here = present_members(entries, mid) if mid else set()
        attendance_taken = any(e.type == L.ATTENDANCE and e.meeting_id == mid for e in entries)
        pending_ids: set[int] = set()
        for prop in self.queue:
            if prop.member_id:
                pending_ids.add(prop.member_id)
            pending_ids |= set(prop.meta.get("_cands") or [])
            for item in prop.meta.get("items", []):
                pending_ids.add(item[0])
        members = []
        for m in self.members():
            mb = books.m(m["id"])
            today = []
            held = False
            for e in entries:
                if e.meeting_id != mid or e.member_id != m["id"] or mid is None:
                    continue
                if e.type == L.LOAN_HELD:
                    held = True
                if e.type in (L.SAVINGS, L.REPAYMENT, L.LOAN_OUT) and e.seq not in rev:
                    today.append({"type": e.type, "amount": e.amount, "seq": e.seq})
            if m["id"] in pending_ids:
                status = "pending"
            elif held:
                status = "held"
            elif today:
                status = "locked"
            elif mid and attendance_taken and m["id"] not in here:
                status = "absent"
            else:
                status = "idle"
            hi_n, en_n = self.nm(m["id"])
            members.append({
                "id": m["id"], "number": m["number"], "name_hi": m["name_hi"], "name_en": m["name_en"],
                "display_hi": hi_n, "display_en": en_n, "role": m["role"],
                "husband_hi": m["husband_hi"], "husband_en": m["husband_en"],
                "phone_masked": (m["phone"] or "")[:2] + "xxxxx" + (m["phone"] or "")[-3:],
                "savings": mb.savings, "loan": mb.loan, "present": m["id"] in here,
                "today": today, "status": status,
            })
        verify = self.ledger.verify(self.gid)
        g = self.group
        return {
            "group": {k: g[k] for k in ("id", "name_hi", "name_en", "village_hi", "village_en",
                                        "savings_default", "rate_monthly", "meeting_day")},
            "meeting": {"id": mid, "open": mid is not None, "cash_counted": self.cash_counted,
                        "date": date.today().isoformat()},
            "mode": self.mode,
            "totals": {**(totals or {"savings": 0, "repayments": 0, "interest": 0, "loans": 0}),
                       "cash": books.cash, "present": len(here), "members": len(members)},
            "members": members,
            "choices": self.choices,
            "log": list(self.log)[-30:],
            "ledger": {"ok": verify.ok, "entries": verify.checked if verify.ok else len(entries),
                       "broken_seq": verify.broken_seq, "head": self.ledger.head(self.gid)},
        }
