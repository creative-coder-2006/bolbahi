"""The ledger: append-only, hash-chained, and the only place money maths happens.

Design rules (these are the product's guardrails, not just code style):
  * Entries are never edited or deleted. SQLite triggers refuse UPDATE/DELETE.
    A mistake is fixed by a *reversal* entry plus a new entry.
  * Every entry stores sha256(previous hash + this entry), so changing any past
    row breaks the chain and `verify()` points at the first bad entry.
  * Each entry keeps the words that created it and, when available, the sha256
    of the voice clip, so a dispute is settled by replaying who said what.
  * All arithmetic is deterministic Python on integers. No model does maths.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone

GENESIS = "0" * 64

# entry types
OPENING_CASH = "opening_cash"
OPENING_SAVINGS = "opening_savings"
OPENING_LOAN = "opening_loan"
MEETING_OPEN = "meeting_open"
ATTENDANCE = "attendance"
SAVINGS = "savings"
REPAYMENT = "repayment"
LOAN_OUT = "loan_out"
REVERSAL = "reversal"
LOAN_HELD = "loan_held"
CASH_COUNT = "cash_count"
MEETING_SEALED = "meeting_sealed"

MONEY_TYPES = {OPENING_CASH, OPENING_SAVINGS, OPENING_LOAN, SAVINGS, REPAYMENT,
               LOAN_OUT, REVERSAL}


@dataclass
class Entry:
    seq: int
    group_id: int
    meeting_id: int | None
    ts: str
    type: str
    member_id: int | None
    amount: int
    meta: dict
    transcript: str
    confidence: float | None
    audio_sha: str | None
    prev_hash: str
    hash: str

    def body(self) -> dict:
        return {
            "seq": self.seq, "group_id": self.group_id, "meeting_id": self.meeting_id,
            "ts": self.ts, "type": self.type, "member_id": self.member_id,
            "amount": self.amount, "meta": self.meta, "transcript": self.transcript,
            "confidence": self.confidence, "audio_sha": self.audio_sha,
        }

    def to_dict(self) -> dict:
        return {**self.body(), "prev_hash": self.prev_hash, "hash": self.hash}


def canonical(body: dict) -> str:
    return json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def chain_hash(prev_hash: str, body: dict) -> str:
    return hashlib.sha256((prev_hash + canonical(body)).encode("utf-8")).hexdigest()


def _row_to_entry(r: sqlite3.Row) -> Entry:
    return Entry(
        seq=r["seq"], group_id=r["group_id"], meeting_id=r["meeting_id"], ts=r["ts"],
        type=r["type"], member_id=r["member_id"], amount=r["amount"],
        meta=json.loads(r["meta"] or "{}"), transcript=r["transcript"] or "",
        confidence=r["confidence"], audio_sha=r["audio_sha"],
        prev_hash=r["prev_hash"], hash=r["hash"],
    )


@dataclass
class VerifyResult:
    ok: bool
    checked: int
    broken_seq: int | None = None
    head: str = GENESIS


class Ledger:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def entries(self, group_id: int) -> list[Entry]:
        rows = self.conn.execute(
            "SELECT * FROM entries WHERE group_id=? ORDER BY seq", (group_id,)).fetchall()
        return [_row_to_entry(r) for r in rows]

    def head(self, group_id: int) -> str:
        r = self.conn.execute(
            "SELECT hash FROM entries WHERE group_id=? ORDER BY seq DESC LIMIT 1",
            (group_id,)).fetchone()
        return r["hash"] if r else GENESIS

    def append(self, group_id: int, meeting_id: int | None, type: str, *,
               member_id: int | None = None, amount: int = 0, meta: dict | None = None,
               transcript: str = "", confidence: float | None = None,
               audio_sha: str | None = None, ts: str | None = None) -> Entry:
        if type in MONEY_TYPES and type != REVERSAL and amount <= 0:
            raise ValueError("money entries must have a positive amount")
        if confidence is not None:
            confidence = round(float(confidence), 3)
        r = self.conn.execute("SELECT COALESCE(MAX(seq), 0) + 1 AS n FROM entries").fetchone()
        seq = r["n"]
        prev = self.head(group_id)
        e = Entry(seq=seq, group_id=group_id, meeting_id=meeting_id,
                  ts=ts or datetime.now(timezone.utc).isoformat(timespec="seconds"),
                  type=type, member_id=member_id, amount=int(amount), meta=meta or {},
                  transcript=transcript or "", confidence=confidence,
                  audio_sha=audio_sha, prev_hash=prev, hash="")
        e.hash = chain_hash(prev, e.body())
        self.conn.execute(
            "INSERT INTO entries (seq, group_id, meeting_id, ts, type, member_id, amount,"
            " meta, transcript, confidence, audio_sha, prev_hash, hash)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (e.seq, e.group_id, e.meeting_id, e.ts, e.type, e.member_id, e.amount,
             canonical(e.meta), e.transcript, e.confidence, e.audio_sha, e.prev_hash, e.hash))
        self.conn.commit()
        return e

    def verify(self, group_id: int) -> VerifyResult:
        prev = GENESIS
        entries = self.entries(group_id)
        for i, e in enumerate(entries):
            if e.prev_hash != prev or chain_hash(prev, e.body()) != e.hash:
                return VerifyResult(False, i, e.seq, prev)
            prev = e.hash
        return VerifyResult(True, len(entries), None, prev)


# --------------------------------------------------------------------------
# Books: balances derived from entries. Pure functions, easy to test.
# --------------------------------------------------------------------------

@dataclass
class MemberBook:
    savings: int = 0
    loan: int = 0
    loan_rate: float = 0.0
    loan_months: int = 0
    interest_paid: int = 0


@dataclass
class Books:
    members: dict[int, MemberBook] = field(default_factory=dict)
    cash: int = 0
    interest_income: int = 0

    def m(self, member_id: int) -> MemberBook:
        return self.members.setdefault(member_id, MemberBook())


def _effect(e: Entry, by_seq: dict[int, Entry], sign: int = 1):
    """(member_id, d_savings, d_loan, d_cash, d_interest) for one entry."""
    a = e.amount * sign
    if e.type == OPENING_CASH:
        return (None, 0, 0, a, 0)
    if e.type == OPENING_SAVINGS:
        return (e.member_id, a, 0, 0, 0)
    if e.type == OPENING_LOAN:
        return (e.member_id, 0, a, 0, 0)
    if e.type == SAVINGS:
        return (e.member_id, a, 0, a, 0)
    if e.type == REPAYMENT:
        principal = int(e.meta.get("principal", e.amount)) * sign
        interest = int(e.meta.get("interest", 0)) * sign
        return (e.member_id, 0, -principal, a, interest)
    if e.type == LOAN_OUT:
        return (e.member_id, 0, a, -a, 0)
    if e.type == REVERSAL:
        target = by_seq.get(int(e.meta.get("reverses", -1)))
        if target is None:
            return (None, 0, 0, 0, 0)
        return _effect(target, by_seq, -sign)
    return (None, 0, 0, 0, 0)


def compute_books(entries: list[Entry]) -> Books:
    books = Books()
    by_seq = {e.seq: e for e in entries}
    for e in entries:
        member_id, ds, dl, dc, di = _effect(e, by_seq)
        books.cash += dc
        books.interest_income += di
        if member_id is not None:
            mb = books.m(member_id)
            mb.savings += ds
            mb.loan += dl
            mb.interest_paid += di
            if e.type in (LOAN_OUT, OPENING_LOAN) and dl > 0:
                mb.loan_rate = float(e.meta.get("rate", mb.loan_rate))
                mb.loan_months = int(e.meta.get("months", mb.loan_months))
    return books


def meeting_totals(entries: list[Entry], meeting_id: int) -> dict:
    by_seq = {e.seq: e for e in entries}
    t = {"savings": 0, "repayments": 0, "interest": 0, "principal": 0, "loans": 0,
         "reversals": 0, "entries": 0}
    for e in entries:
        if e.meeting_id != meeting_id:
            continue
        sign, target = 1, e
        if e.type == REVERSAL:
            target = by_seq.get(int(e.meta.get("reverses", -1)))
            if target is None:
                continue
            sign = -1
            t["reversals"] += 1
        if target.type == SAVINGS:
            t["savings"] += sign * target.amount
        elif target.type == REPAYMENT:
            t["repayments"] += sign * target.amount
            t["interest"] += sign * int(target.meta.get("interest", 0))
            t["principal"] += sign * int(target.meta.get("principal", target.amount))
        elif target.type == LOAN_OUT:
            t["loans"] += sign * target.amount
        else:
            continue
        t["entries"] += 1
    return t


def present_members(entries: list[Entry], meeting_id: int) -> set[int]:
    present: set[int] = set()
    for e in entries:
        if e.meeting_id == meeting_id and e.type == ATTENDANCE:
            present |= set(e.meta.get("present", []))
            present -= set(e.meta.get("absent", []))
    return present


def reversed_seqs(entries: list[Entry]) -> set[int]:
    return {int(e.meta["reverses"]) for e in entries if e.type == REVERSAL and "reverses" in e.meta}


# --------------------------------------------------------------------------
# Rules. Each returns reasons in Hindi and English, so the voice can say them.
# --------------------------------------------------------------------------

@dataclass
class Reason:
    hi: str
    en: str


def check_loan(books: Books, group: dict, member: dict, amount: int) -> list[Reason]:
    from .text import rupees
    reasons: list[Reason] = []
    mb = books.m(member["id"])
    if mb.loan > 0:
        reasons.append(Reason(
            f"{member['name_hi']} का पिछला लोन {rupees(mb.loan)} रुपये अभी बाकी है।",
            f"{member['name_en']} still owes ₹{rupees(mb.loan)} on an earlier loan."))
    if amount > books.cash:
        reasons.append(Reason(
            f"हाथ में सिर्फ़ {rupees(books.cash)} रुपये हैं।",
            f"Only ₹{rupees(books.cash)} cash in hand."))
    limit = int(mb.savings * group["max_loan_multiple"])
    if amount > limit:
        reasons.append(Reason(
            f"नियम: लोन बचत के {group['max_loan_multiple']:g} गुना तक, यानी {rupees(limit)} रुपये।",
            f"Rule: a loan can be at most {group['max_loan_multiple']:g}× her savings, ₹{rupees(limit)}."))
    return reasons


def split_repayment(books: Books, group: dict, member_id: int, amount: int):
    """Interest first (on the outstanding balance), the rest reduces the loan."""
    mb = books.m(member_id)
    rate = mb.loan_rate or group["rate_monthly"]
    interest = int(round(mb.loan * rate))
    interest = min(interest, amount)
    principal = amount - interest
    return interest, principal, mb.loan - principal, rate
