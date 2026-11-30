"""Command-line tools for the ledger.

    python -m bolbahi verify    check the hash chain
    python -m bolbahi tamper    simulate someone editing the database file directly
                                (then run verify, or press "Verify" in the app)
"""

from __future__ import annotations

import sys

from . import db
from .ledger import Ledger


def verify() -> int:
    conn = db.connect()
    v = Ledger(conn).verify(1)
    if v.ok:
        print(f"OK: {v.checked} entries, chain head {v.head[:16]}...")
        return 0
    print(f"TAMPERED: entry #{v.broken_seq} does not match its hash "
          f"({v.checked} entries before it are intact)")
    return 1


def tamper() -> int:
    seq, old, new = db.tamper(db.connect(), 1)
    print(f"Changed entry #{seq}: amount {old} -> {new}")
    print("Now run: python -m bolbahi verify   (or press Verify in the app)")
    return 0


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "verify"
    sys.exit({"verify": verify, "tamper": tamper}.get(cmd, verify)())
