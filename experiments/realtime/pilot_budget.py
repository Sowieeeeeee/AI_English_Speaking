"""Approved G1-01 caps. Amounts are integer millionths in the named currency."""

import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APPROVAL = "G1-01"
START = datetime.fromisoformat("2026-12-14T15:25:00+08:00")
END = START + timedelta(hours=24)
# Currency, route limit, amount held before the next attempt.
LIMITS = {
    "A": ("CNY", 1_000_000, 100_000),
    "B": ("USD", 250_000, 25_000),
    "C": ("CNY", 3_000_000, 2_270_000),
}


def active(now=None):
    now = now or datetime.now(timezone.utc)
    return START <= now and now + timedelta(seconds=30) <= END


class Ledger:
    """Serialize reservations. A crash leaves the reservation intact for reconciliation."""

    def __init__(self, path: Path):
        self.path = path

    def pending(self, route: str):
        if not self.path.is_file():
            return None
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            return db.execute(
                "SELECT sample,currency,held FROM attempts "
                "WHERE route=? AND settled IS NULL ORDER BY sample LIMIT 1", (route,),
            ).fetchone()

    def reserve(self, route: str, number: int, now=None):
        if not active(now) or type(number) is not int or not 1 <= number <= 10:
            raise ValueError("outside pilot window or count")
        currency, cap, hold = LIMITS[route]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=0)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS attempts (
                approval TEXT, route TEXT, sample INTEGER, currency TEXT, held INTEGER,
                settled INTEGER, PRIMARY KEY (approval, route, sample))""")
            if db.execute("SELECT 1 FROM attempts WHERE route=? AND settled IS NULL", (route,)).fetchone():
                raise ValueError("unresolved reservation")
            total, count = db.execute(
                "SELECT COALESCE(SUM(settled),0), COUNT(*) FROM attempts "
                "WHERE approval=? AND route=? AND currency=?", (APPROVAL, route, currency),
            ).fetchone()
            if count + 1 != number or total + hold > cap:
                raise ValueError("out of sequence or over budget")
            db.execute("INSERT INTO attempts VALUES (?,?,?,?,?,NULL)",
                       (APPROVAL, route, number, currency, hold))

    def settle(self, route: str, number: int, currency: str, confirmed_micros: int):
        """Use only after matching final tax-inclusive billing to this attempt."""
        if type(confirmed_micros) is not int or confirmed_micros < 0:
            raise ValueError("invalid settlement")
        with closing(sqlite3.connect(self.path, timeout=0)) as db, db:
            result = db.execute(
                "UPDATE attempts SET settled=? WHERE approval=? AND route=? AND sample=? "
                "AND currency=? AND settled IS NULL AND held>=?",
                (confirmed_micros, APPROVAL, route, number, currency, confirmed_micros),
            )
            if result.rowcount != 1:
                raise ValueError("unmatched or excessive settlement")
