"""Approved G1-01 caps. Amounts are integer millionths in the named currency."""

import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APPROVAL = "G1-01"
FIRST_RETRY = "G1-01-R1"
ASR_CHECK = "G1-01-ASR"
APPROVALS = (APPROVAL, FIRST_RETRY, ASR_CHECK)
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
                "SELECT CASE WHEN MIN(sample)=MAX(sample) THEN MIN(sample) END,currency,SUM(held) "
                "FROM attempts WHERE route=? AND settled IS NULL GROUP BY currency", (route,),
            ).fetchone()

    @staticmethod
    def _first_retry_allowed(db):
        # Only the original unsettled A/1 may precede the one-off approval.
        rows = db.execute("SELECT approval,sample,currency,held,settled FROM attempts WHERE route='A'")
        return rows.fetchall() == [(APPROVAL, 1, "CNY", LIMITS["A"][2], None)]

    def first_retry_allowed(self):
        if not self.path.is_file():
            return False
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            return self._first_retry_allowed(db)

    def reserve(self, route: str, number: int, now=None, *, approval=APPROVAL):
        if not active(now) or type(number) is not int or not 1 <= number <= 10:
            raise ValueError("outside pilot window or count")
        if approval not in APPROVALS or (approval == FIRST_RETRY and (route, number) != ("A", 1)):
            raise ValueError("outside approval scope")
        if approval == ASR_CHECK and (route, number) != ("A", 2):
            raise ValueError("outside approval scope")
        currency, cap, hold = LIMITS[route]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=0)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS attempts (
                approval TEXT, route TEXT, sample INTEGER, currency TEXT, held INTEGER,
                settled INTEGER, PRIMARY KEY (approval, route, sample))""")
            if approval == FIRST_RETRY:
                if not self._first_retry_allowed(db):
                    raise ValueError("first retry unavailable")
            elif approval == ASR_CHECK:
                prior = db.execute(
                    "SELECT approval,sample,currency,held FROM attempts WHERE route='A' ORDER BY approval"
                ).fetchall()
                if prior != [(a, 1, currency, hold) for a in (APPROVAL, FIRST_RETRY)]:
                    raise ValueError("ASR verification unavailable")
            elif db.execute("SELECT 1 FROM attempts WHERE route=? AND settled IS NULL", (route,)).fetchone():
                raise ValueError("unresolved reservation")
            total, count, regular = db.execute(
                "SELECT COALESCE(SUM(COALESCE(settled,held)),0), COUNT(*), "
                "COUNT(CASE WHEN approval!=? THEN 1 END) FROM attempts "
                "WHERE approval IN (?,?,?) AND route=? AND currency=?",
                (FIRST_RETRY, *APPROVALS, route, currency),
            ).fetchone()
            if count >= 10 or (approval == APPROVAL and regular + 1 != number) or total + hold > cap:
                raise ValueError("out of sequence or over budget")
            db.execute("INSERT INTO attempts VALUES (?,?,?,?,?,NULL)",
                       (approval, route, number, currency, hold))

    def settle(self, route: str, number: int, currency: str, confirmed_micros: int, *, approval=APPROVAL):
        """Use only after matching final tax-inclusive billing to this attempt."""
        if approval not in APPROVALS or type(confirmed_micros) is not int or confirmed_micros < 0:
            raise ValueError("invalid settlement")
        with closing(sqlite3.connect(self.path, timeout=0)) as db, db:
            result = db.execute(
                "UPDATE attempts SET settled=? WHERE approval=? AND route=? AND sample=? "
                "AND currency=? AND settled IS NULL AND held>=?",
                (confirmed_micros, approval, route, number, currency, confirmed_micros),
            )
            if result.rowcount != 1:
                raise ValueError("unmatched or excessive settlement")
