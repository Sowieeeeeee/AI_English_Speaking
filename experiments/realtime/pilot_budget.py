"""Approved G1-01 caps. Amounts are integer millionths in the named currency."""

import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APPROVAL = "G1-01"
FIRST_RETRY = "G1-01-R1"
ASR_CHECK = "G1-01-ASR"
FULL_HOLD = "G1-01-A"
APPROVALS = (APPROVAL, FIRST_RETRY, ASR_CHECK, FULL_HOLD)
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

    @contextmanager
    def dispatch_lock(self):
        """Keep the single live slot until the player has finished or stopped."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        lock = self.path.with_suffix(".lock")
        lock.touch(exist_ok=False)
        try:
            yield
        finally:
            lock.unlink()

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

    @staticmethod
    def _next_full_hold(db):
        currency, cap, hold = LIMITS["A"]
        rows = db.execute(
            "SELECT approval,sample,currency,held FROM attempts WHERE route='A' ORDER BY rowid"
        ).fetchall()
        expected = [(APPROVAL, 1, currency, hold), (FIRST_RETRY, 1, currency, hold),
                    (ASR_CHECK, 2, currency, hold)]
        expected.extend((FULL_HOLD, n, currency, hold) for n in range(3, len(rows)))
        if rows == expected and len(rows) < 10 and (len(rows) + 1) * hold <= cap:
            return len(rows)
        return None

    def next_full_hold(self):
        if not self.path.is_file():
            return None
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            return self._next_full_hold(db)

    def attempts_used(self, route):
        if not self.path.is_file():
            return 0
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            return db.execute("SELECT COUNT(*) FROM attempts WHERE route=?", (route,)).fetchone()[0]

    def reserve(self, route: str, number: int, now=None, *, approval=APPROVAL):
        if not active(now) or type(number) is not int or not 1 <= number <= 10:
            raise ValueError("outside pilot window or count")
        if approval not in APPROVALS or (approval == FIRST_RETRY and (route, number) != ("A", 1)):
            raise ValueError("outside approval scope")
        if approval == ASR_CHECK and (route, number) != ("A", 2):
            raise ValueError("outside approval scope")
        if approval == FULL_HOLD and (route != "A" or not 3 <= number <= 9):
            raise ValueError("outside full-hold scope")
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
            elif approval != FULL_HOLD and db.execute(
                "SELECT 1 FROM attempts WHERE route=? AND settled IS NULL", (route,)
            ).fetchone():
                raise ValueError("unresolved reservation")
            reserved, charged, count, last = db.execute(
                "SELECT COALESCE(SUM(held),0), COALESCE(SUM(COALESCE(settled,held)),0), "
                "COUNT(*), COALESCE(MAX(sample),0) FROM attempts WHERE route=? AND currency=?",
                (route, currency),
            ).fetchone()
            total = reserved if approval == FULL_HOLD else charged
            if approval == FULL_HOLD and self._next_full_hold(db) != number:
                raise ValueError("unexpected pilot history")
            if count >= 10 or (approval != FIRST_RETRY and last + 1 != number) or total + hold > cap:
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
