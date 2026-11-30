import sqlite3

import pytest

from bolbahi import db
from bolbahi.ledger import Ledger, compute_books


def test_seed_balances(conn):
    books = compute_books(Ledger(conn).entries(1))
    assert books.cash == db.DEMO_OPENING_CASH
    assert books.m(2).savings == 2200 and books.m(2).loan == 2000      # Rekha
    assert books.m(3).loan == 1500                                     # Sunita #3


def test_chain_verifies(conn):
    v = Ledger(conn).verify(1)
    assert v.ok and v.checked > 12


def test_append_only(conn):
    with pytest.raises(sqlite3.DatabaseError):
        conn.execute("UPDATE entries SET amount = 1 WHERE seq = 1")
    with pytest.raises(sqlite3.DatabaseError):
        conn.execute("DELETE FROM entries WHERE seq = 1")


def test_tampering_is_detected(conn):
    led = Ledger(conn)
    conn.executescript("DROP TRIGGER entries_no_update;")
    conn.execute("UPDATE entries SET amount = amount + 1000 WHERE seq = 5")
    v = led.verify(1)
    assert not v.ok and v.broken_seq == 5


def test_reversal_undoes_effect(conn):
    led = Ledger(conn)
    e = led.append(1, None, "savings", member_id=2, amount=100)
    before = compute_books(led.entries(1)).m(2).savings
    led.append(1, None, "reversal", member_id=2, amount=100, meta={"reverses": e.seq})
    assert compute_books(led.entries(1)).m(2).savings == before - 100


def test_money_must_be_positive(conn):
    with pytest.raises(ValueError):
        Ledger(conn).append(1, None, "savings", member_id=2, amount=0)
