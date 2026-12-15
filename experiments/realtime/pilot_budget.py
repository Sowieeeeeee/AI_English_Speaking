"""Approved G1 caps. Amounts are integer millionths in the named currency."""

import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APPROVAL = "G1-01"
FIRST_RETRY = "G1-01-R1"
ASR_CHECK = "G1-01-ASR"
FULL_HOLD = "G1-01-A"
MANUAL = "G1-01-BC"
APPROVALS = (APPROVAL, FIRST_RETRY, ASR_CHECK, FULL_HOLD, MANUAL)
START = datetime.fromisoformat("2026-12-14T15:25:00+08:00")
END = START + timedelta(hours=24)
NATURAL = "G1-02"
NATURAL_START = datetime.fromisoformat("2026-12-14T20:51:00+08:00")
NATURAL_CASES = (2, 6, 7, 8, 9, 10)
NATURAL_HOLD = 50_000
NATURAL_CAP = 300_000
REPEAT = "G1-03"
REPEAT_START = datetime.fromisoformat("2026-12-14T21:28:00+08:00")
COMPARE = "G1-04"
COMPARE_START = datetime.fromisoformat("2026-12-15T17:13:00+08:00")
COMPARE_END = COMPARE_START + timedelta(hours=2)
COMPARE_MODES = {
    ("B", "bounded"): (2, 6, 7, 8, 9, 10),
    ("C", "bounded"): (2, 6, 7),
    ("D", "transcript"): (2, 6, 7),
    ("D", "coach"): (2, 6, 7),
}
OMNI_MAX_OUTPUT = 96
# Currency, route limit, amount held before the next attempt.
LIMITS = {
    "A": ("CNY", 1_000_000, 100_000),
    "B": ("USD", 250_000, 25_000),
    "C": ("CNY", 3_000_000, 2_270_000),
}


def active(now=None):
    now = now or datetime.now(timezone.utc)
    return START <= now and now + timedelta(seconds=30) <= END


def natural_active(now=None):
    now = now or datetime.now(timezone.utc)
    return NATURAL_START <= now and active(now)


def repeat_active(now=None):
    now = now or datetime.now(timezone.utc)
    return REPEAT_START <= now and active(now)


def compare_active(now=None):
    now = now or datetime.now(timezone.utc)
    return COMPARE_START <= now and now + timedelta(seconds=30) <= COMPARE_END


def repeat_hold(route, mode, number, *, approval=REPEAT):
    allowed = {
        ("A", "web"): range(1, 10),
        ("B", "semantic"): NATURAL_CASES,
        ("B", "manual"): range(1, 11), ("C", "manual"): range(1, 11),
        ("B", "local"): range(1, 11), ("C", "local"): range(1, 11),
        ("B", "buffered"): range(8, 11), ("B", "pause"): range(8, 11),
    }
    if approval == COMPARE:
        allowed = COMPARE_MODES
    if approval not in (REPEAT, COMPARE) or type(number) is not int or number not in allowed.get((route, mode), ()):
        raise ValueError("unsupported repeatable experiment")
    if route == "D":
        return "CNY", 1_000_000
    currency, _, hold = LIMITS[route]
    return currency, NATURAL_HOLD if mode == "semantic" else hold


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

    @classmethod
    def _check_comparison(cls, db, route):
        prior = db.execute(
            "SELECT inputs,outputs FROM repeat_attempts WHERE approval=? AND route=?",
            (COMPARE, route),
        )
        for inputs, outputs in prior:
            cls.validate_usage(route, inputs, outputs)

    def comparison_pending(self, route):
        if not self.path.is_file():
            return False
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='repeat_attempts'").fetchone():
                return False
            try:
                self._check_comparison(db, route)
            except ValueError:
                return True
        return False

    def reserve_repeat(self, route, mode, number, now=None, *, approval=REPEAT):
        window = compare_active if approval == COMPARE else repeat_active
        if not window(now):
            raise ValueError("outside repeat approval window")
        currency, held = repeat_hold(route, mode, number, approval=approval)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=0)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS repeat_attempts (
                attempt INTEGER PRIMARY KEY, approval TEXT, route TEXT, mode TEXT, sample INTEGER,
                currency TEXT, held INTEGER, status TEXT, inputs INTEGER, outputs INTEGER)""")
            if approval == COMPARE:
                self._check_comparison(db, route)
            return db.execute(
                "INSERT INTO repeat_attempts (approval,route,mode,sample,currency,held) VALUES (?,?,?,?,?,?)",
                (approval, route, mode, number, currency, held),
            ).lastrowid

    def finish_repeat(self, attempt, status, usage, *, approval=REPEAT):
        with closing(sqlite3.connect(self.path, timeout=0)) as db, db:
            result = db.execute(
                "UPDATE repeat_attempts SET status=?, inputs=?, outputs=? "
                "WHERE attempt=? AND approval=? AND status IS NULL",
                (status, usage.get("input_tokens"), usage.get("output_tokens"), attempt, approval),
            )
            if result.rowcount != 1:
                raise ValueError("unmatched repeat reservation")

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

    @staticmethod
    def _natural_state(db):
        rows = db.execute(
            "SELECT sample, held FROM natural_attempts WHERE approval=? ORDER BY rowid", (NATURAL,)
        ).fetchall()
        held = sum(amount for _, amount in rows)
        if rows != [(n, NATURAL_HOLD) for n in NATURAL_CASES[:len(rows)]]:
            raise ValueError("invalid natural pilot ledger")
        remaining = NATURAL_CASES[len(rows):]
        return (remaining[0] if remaining and held + NATURAL_HOLD <= NATURAL_CAP else None, held)

    def natural_state(self):
        if self.path.is_file():
            with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                if db.execute("SELECT 1 FROM sqlite_master WHERE name='natural_attempts'").fetchone():
                    return self._natural_state(db)
        return NATURAL_CASES[0], 0

    def reserve_natural(self, number, now=None):
        if type(number) is not int or number not in NATURAL_CASES or not natural_active(now):
            raise ValueError("outside natural pilot approval")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=0)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS natural_attempts (
                approval TEXT, sample INTEGER, held INTEGER, settled INTEGER,
                PRIMARY KEY (approval, sample))""")
            if number != self._natural_state(db)[0]:
                raise ValueError("natural pilot out of order or exhausted")
            db.execute("INSERT INTO natural_attempts VALUES (?,?,?,NULL)", (NATURAL, number, NATURAL_HOLD))

    @staticmethod
    def _next_manual(db, route):
        currency, cap, hold = LIMITS[route]
        rows = db.execute(
            "SELECT approval, sample, currency, held FROM attempts WHERE route=? ORDER BY sample", (route,)
        ).fetchall()
        if len(rows) >= 10 or (len(rows) + 1) * hold > cap or (route == "C" and rows):
            return None
        if route == "C":
            # Match the first actual B response even if an earlier session ended before audio.
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='checked_usage'").fetchone():
                matched = db.execute(
                    "SELECT MIN(sample) FROM checked_usage WHERE route='B' AND inputs IS NOT NULL"
                ).fetchone()[0]
                if matched is not None:
                    return matched
        for n, row in enumerate(rows, 1):
            if row != (MANUAL, n, currency, hold):
                return None
            if not db.execute("SELECT 1 FROM checked_usage WHERE route=? AND sample=?", (route, n)).fetchone():
                return None
        return len(rows) + 1

    def next_manual(self, route):
        if route not in ("B", "C"):
            raise ValueError("unexpected manual route")
        if not self.path.is_file():
            return 1
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            return self._next_manual(db, route)

    @staticmethod
    def validate_usage(route, inputs, outputs):
        if route not in ("B", "C", "D") or any(type(v) is not int or v <= 0 for v in (inputs, outputs)):
            raise ValueError("no reliable usage")
        if route == "D" and (inputs > 991808 or outputs > OMNI_MAX_OUTPUT):
            raise ValueError("unexpected Omni usage")
        if route == "B" and (inputs > 16384 or outputs > 512 or 3 * inputs + 18 * outputs > 4 * LIMITS["B"][2]):
            raise ValueError("usage exceeds pilot plan")
        if route == "C" and (inputs > 196608 or outputs > 65536):
            raise ValueError("unexpected usage")

    def check_usage(self, route, number, inputs, outputs):
        self.validate_usage(route, inputs, outputs)
        with closing(sqlite3.connect(self.path, timeout=0)) as db, db:
            row = db.execute(
                "INSERT INTO checked_usage SELECT route,sample,?,? FROM attempts "
                "WHERE approval=? AND route=? AND sample=?", (inputs, outputs, MANUAL, route, number)
            )
            if row.rowcount != 1:
                raise ValueError("no matching reservation")

    def acknowledge_unsent(self, report):
        """Audit a configuration-only B session. No token or settlement amounts are inferred."""
        if (report.get("route") != "B" or report.get("approval") != MANUAL
                or report.get("last_event") != "session.created" or report.get("status") != "protocol"
                or report.get("phase") not in {"verify_manual_mode", "verify_format", "verify_output_limit",
                                               "verify_model", "verify_session"}
                or any(k in report for k in ("input_ms", "requested", "usage", "manual_ack"))):
            raise ValueError("not a configuration-only session")
        with closing(sqlite3.connect(self.path, timeout=0)) as db, db:
            row = db.execute(
                "INSERT INTO checked_usage SELECT route,sample,NULL,NULL FROM attempts "
                "WHERE approval=? AND route='B' AND sample=?", (MANUAL, report["sample"])
            )
            if row.rowcount != 1:
                raise ValueError("no matching reservation")

    def reserve(self, route: str, number: int, now=None, *, approval=APPROVAL):
        if not active(now) or type(number) is not int or not 1 <= number <= 10:
            raise ValueError("outside pilot window or count")
        if approval not in APPROVALS or (approval == FIRST_RETRY and (route, number) != ("A", 1)):
            raise ValueError("outside approval scope")
        if approval == ASR_CHECK and (route, number) != ("A", 2):
            raise ValueError("outside approval scope")
        if approval == FULL_HOLD and (route != "A" or not 3 <= number <= 9):
            raise ValueError("outside full-hold scope")
        if approval == MANUAL and route not in ("B", "C"):
            raise ValueError("outside manual scope")
        currency, cap, hold = LIMITS[route]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=0)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS attempts (
                approval TEXT, route TEXT, sample INTEGER, currency TEXT, held INTEGER,
                settled INTEGER, PRIMARY KEY (approval, route, sample))""")
            if approval == MANUAL:
                db.execute("""CREATE TABLE IF NOT EXISTS checked_usage (
                    route TEXT, sample INTEGER, inputs INTEGER, outputs INTEGER, PRIMARY KEY (route, sample))""")
                if number != self._next_manual(db, route):
                    raise ValueError("manual attempt unavailable")
            elif approval == FIRST_RETRY:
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
            total = reserved if approval in (FULL_HOLD, MANUAL) else charged
            if approval == FULL_HOLD and self._next_full_hold(db) != number:
                raise ValueError("unexpected pilot history")
            if count >= 10 or (approval not in (FIRST_RETRY, MANUAL) and last + 1 != number) or total + hold > cap:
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
