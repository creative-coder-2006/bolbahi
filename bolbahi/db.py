"""SQLite storage, schema and the demo group.

One SQLite file per deployment; every table carries group_id, and each group's
ledger is its own hash chain, so groups can be sharded independently later.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from . import ledger as L

SCHEMA = """
CREATE TABLE IF NOT EXISTS groups (
    id INTEGER PRIMARY KEY,
    name_hi TEXT NOT NULL, name_en TEXT NOT NULL,
    village_hi TEXT, village_en TEXT,
    savings_default INTEGER NOT NULL,      -- rupees per meeting
    rate_monthly REAL NOT NULL,            -- 0.02 = "do rupaye saikda"
    meeting_day INTEGER NOT NULL,          -- day of month instalments fall due
    max_loan_multiple REAL NOT NULL,       -- loan <= this x her savings
    unusual_multiple REAL NOT NULL         -- amounts above this x usual need a 2nd yes
);
CREATE TABLE IF NOT EXISTS members (
    id INTEGER PRIMARY KEY,
    group_id INTEGER NOT NULL REFERENCES groups(id),
    number INTEGER NOT NULL,
    name_hi TEXT NOT NULL, name_en TEXT NOT NULL,
    husband_hi TEXT, husband_en TEXT,
    role TEXT NOT NULL DEFAULT 'member',   -- leader | treasurer | member
    phone TEXT,
    consent_ts TEXT                        -- voice consent recorded at enrolment
);
CREATE TABLE IF NOT EXISTS meetings (
    id INTEGER PRIMARY KEY,
    group_id INTEGER NOT NULL REFERENCES groups(id),
    date TEXT NOT NULL,
    status TEXT NOT NULL,                  -- open | sealed
    seal TEXT
);
CREATE TABLE IF NOT EXISTS entries (
    seq INTEGER PRIMARY KEY,
    group_id INTEGER NOT NULL,
    meeting_id INTEGER,
    ts TEXT NOT NULL,
    type TEXT NOT NULL,
    member_id INTEGER,
    amount INTEGER NOT NULL DEFAULT 0,
    meta TEXT NOT NULL DEFAULT '{}',
    transcript TEXT,
    confidence REAL,
    audio_sha TEXT,
    prev_hash TEXT NOT NULL,
    hash TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS entries_group ON entries(group_id, seq);
CREATE TABLE IF NOT EXISTS audio (
    sha TEXT PRIMARY KEY,
    mime TEXT NOT NULL,
    bytes INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
-- The ledger is append-only. Corrections are new reversal entries.
CREATE TRIGGER IF NOT EXISTS entries_no_update BEFORE UPDATE ON entries
BEGIN SELECT RAISE(ABORT, 'ledger is append-only: add a reversal instead'); END;
CREATE TRIGGER IF NOT EXISTS entries_no_delete BEFORE DELETE ON entries
BEGIN SELECT RAISE(ABORT, 'ledger is append-only: add a reversal instead'); END;
"""

DEMO_GROUP = {
    "id": 1, "name_hi": "दुर्गा महिला समूह", "name_en": "Durga Mahila Samooh",
    "village_hi": "सीतापुर, उत्तर प्रदेश", "village_en": "Sitapur, Uttar Pradesh",
    "savings_default": 100, "rate_monthly": 0.02, "meeting_day": 5,
    "max_loan_multiple": 3, "unusual_multiple": 5,
}

# number, name_hi, name_en, husband_hi, husband_en, role, phone, savings, loan
DEMO_MEMBERS = [
    (1, "कमला", "Kamla", "रामदीन", "Ramdeen", "leader", "9839011201", 3000, 0),
    (2, "रेखा", "Rekha", "सुरेश", "Suresh", "member", "9839011202", 2200, 2000),
    (3, "सुनीता", "Sunita", "रमेश", "Ramesh", "member", "9839011203", 2400, 1500),
    (4, "गीता", "Geeta", "राजू", "Raju", "member", "9839011204", 1800, 0),
    (5, "मीना", "Meena", "अशोक", "Ashok", "member", "9839011205", 1200, 0),
    (6, "पुष्पा", "Pushpa", "दिनेश", "Dinesh", "treasurer", "9839011206", 2600, 0),
    (7, "राधा", "Radha", "श्याम", "Shyam", "member", "9839011207", 1500, 3000),
    (8, "सुनीता", "Sunita", "मोहन", "Mohan", "member", "9839011208", 2000, 0),
    (9, "सावित्री", "Savitri", "हरि", "Hari", "member", "9839011209", 1100, 0),
    (10, "लक्ष्मी", "Lakshmi", "गोपाल", "Gopal", "member", "9839011210", 1700, 0),
    (11, "अनीता", "Anita", "विनोद", "Vinod", "member", "9839011211", 1300, 0),
    (12, "शांति", "Shanti", "बलराम", "Balram", "member", "9839011212", 900, 1000),
]
DEMO_OPENING_CASH = 1200


def data_dir() -> Path:
    d = Path(os.environ.get("BOLBAHI_DATA", Path(__file__).resolve().parent.parent / "data"))
    (d / "audio").mkdir(parents=True, exist_ok=True)
    return d


def connect(path: str | Path | None = None) -> sqlite3.Connection:
    path = str(path or (data_dir() / "bolbahi.sqlite3"))
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL" if path != ":memory:" else "PRAGMA journal_mode=MEMORY")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.executescript(SCHEMA)
    if conn.execute("SELECT COUNT(*) FROM groups").fetchone()[0] == 0:
        seed(conn)
    return conn


def seed(conn: sqlite3.Connection) -> None:
    """Demo group with opening balances migrated from its paper register."""
    g = DEMO_GROUP
    conn.execute(
        "INSERT INTO groups VALUES (:id,:name_hi,:name_en,:village_hi,:village_en,"
        ":savings_default,:rate_monthly,:meeting_day,:max_loan_multiple,:unusual_multiple)", g)
    led = L.Ledger(conn)
    ts = "2026-11-05T05:30:00+00:00"
    led.append(g["id"], None, L.OPENING_CASH, amount=DEMO_OPENING_CASH, ts=ts,
               meta={"source": "paper register, 5 Nov 2026"})
    for (num, nhi, nen, hhi, hen, role, phone, savings, loan) in DEMO_MEMBERS:
        cur = conn.execute(
            "INSERT INTO members (group_id, number, name_hi, name_en, husband_hi, husband_en,"
            " role, phone, consent_ts) VALUES (?,?,?,?,?,?,?,?,?)",
            (g["id"], num, nhi, nen, hhi, hen, role, phone, ts))
        mid = cur.lastrowid
        led.append(g["id"], None, L.OPENING_SAVINGS, member_id=mid, amount=savings, ts=ts,
                   meta={"source": "paper register"})
        if loan:
            led.append(g["id"], None, L.OPENING_LOAN, member_id=mid, amount=loan, ts=ts,
                       meta={"source": "paper register", "rate": g["rate_monthly"], "months": 10})
    conn.commit()


def reset(conn: sqlite3.Connection) -> sqlite3.Connection:
    """Demo reset: drop everything (triggers included) and re-seed."""
    conn.executescript("""
        DROP TRIGGER IF EXISTS entries_no_update; DROP TRIGGER IF EXISTS entries_no_delete;
        DROP TABLE IF EXISTS entries; DROP TABLE IF EXISTS meetings;
        DROP TABLE IF EXISTS members; DROP TABLE IF EXISTS groups; DROP TABLE IF EXISTS audio;
    """)
    conn.executescript(SCHEMA)
    seed(conn)
    return conn


def tamper(conn: sqlite3.Connection, group_id: int = 1) -> tuple[int, int, int]:
    """Demo of an attack: change one past amount directly in the database.

    Someone with raw file access can drop the append-only trigger, edit a row and
    put the trigger back. The hash chain still catches it. Returns (seq, old, new).
    """
    row = conn.execute(
        "SELECT seq, amount FROM entries WHERE group_id=? AND type='savings' "
        "ORDER BY seq DESC LIMIT 1", (group_id,)).fetchone()
    if not row:
        row = conn.execute(
            "SELECT seq, amount FROM entries WHERE group_id=? AND type='opening_savings' "
            "ORDER BY seq LIMIT 1", (group_id,)).fetchone()
    new = row["amount"] + 1000
    conn.executescript("DROP TRIGGER IF EXISTS entries_no_update;")
    conn.execute("UPDATE entries SET amount=? WHERE seq=?", (new, row["seq"]))
    conn.commit()
    conn.executescript(SCHEMA)
    return row["seq"], row["amount"], new


def group(conn: sqlite3.Connection, group_id: int = 1) -> dict:
    return dict(conn.execute("SELECT * FROM groups WHERE id=?", (group_id,)).fetchone())


def members(conn: sqlite3.Connection, group_id: int = 1) -> list[dict]:
    rows = conn.execute("SELECT * FROM members WHERE group_id=? ORDER BY number", (group_id,))
    return [dict(r) for r in rows]
