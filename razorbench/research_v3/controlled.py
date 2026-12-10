"""Research-only SQLite lifecycle schedules with explicit writer transactions."""
from __future__ import annotations

import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, Event


class Store:
    def __init__(self, path: Path, *, budget: int, due: int):
        self.path = path
        self.budget = budget
        self.due = due
        with self._db() as db:
            db.executescript("""
                CREATE TABLE account(id INTEGER PRIMARY KEY CHECK(id=1), committed INTEGER,
                  reserved INTEGER, uncertain INTEGER, allocated INTEGER);
                INSERT INTO account VALUES (1,0,0,0,0);
                CREATE TABLE operation(id TEXT PRIMARY KEY, amount INTEGER NOT NULL CHECK(amount>0),
                  state TEXT NOT NULL, permit TEXT UNIQUE);
                CREATE TABLE effect(id TEXT PRIMARY KEY, operation_id TEXT UNIQUE);
            """)

    def _db(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=10000")
        return db

    def reserve(self, operation_id: str, amount: int, *, entered=None, release=None) -> str:
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            if entered: entered.set()
            if release and not release.wait(10): raise TimeoutError("controlled schedule timed out")
            row = db.execute("SELECT * FROM account WHERE id=1").fetchone()
            if db.execute("SELECT 1 FROM operation WHERE id=?", (operation_id,)).fetchone():
                return "duplicate_operation"
            if row["committed"] + row["reserved"] + row["uncertain"] + amount > self.budget:
                return "budget_denied"
            if row["allocated"] + amount > self.due:
                return "obligation_denied"
            db.execute("INSERT INTO operation VALUES (?,?,?,NULL)", (operation_id, amount, "RESERVED"))
            db.execute("UPDATE account SET reserved=reserved+?,allocated=allocated+? WHERE id=1",
                       (amount, amount))
            return "reserved"

    def dispatch(self, operation_id: str, *, entered=None, release=None) -> str:
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            if entered: entered.set()
            if release and not release.wait(10): raise TimeoutError("controlled schedule timed out")
            row = db.execute("SELECT * FROM operation WHERE id=?", (operation_id,)).fetchone()
            if row is None or row["state"] != "RESERVED":
                return "no_new_permit"
            db.execute("UPDATE operation SET state='DISPATCH_PENDING',permit=? WHERE id=?",
                       ("permit:" + operation_id, operation_id))
            return "dispatch_authorized"

    def observe(self, operation_id: str, outcome: str) -> str:
        if outcome not in ("success", "failure", "unknown"):
            raise ValueError("invalid outcome")
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM operation WHERE id=?", (operation_id,)).fetchone()
            if row is None or row["state"] != "DISPATCH_PENDING": return "no_change"
            amount = row["amount"]
            if outcome == "success":
                db.execute("UPDATE account SET reserved=reserved-?,committed=committed+? WHERE id=1",
                           (amount, amount))
                db.execute("INSERT INTO effect VALUES (?,?)", ("effect:" + operation_id, operation_id))
                state = "COMMITTED"
            elif outcome == "failure":
                db.execute("UPDATE account SET reserved=reserved-?,allocated=allocated-? WHERE id=1",
                           (amount, amount))
                state = "FAILED"
            else:
                db.execute("UPDATE account SET reserved=reserved-?,uncertain=uncertain+? WHERE id=1",
                           (amount, amount))
                state = "OUTCOME_UNKNOWN"
            db.execute("UPDATE operation SET state=? WHERE id=?", (state, operation_id))
            return state

    def reconcile(self, operation_id: str, outcome: str) -> str:
        if outcome not in ("success", "failure"):
            raise ValueError("invalid reconciliation")
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM operation WHERE id=?", (operation_id,)).fetchone()
            if row is None or row["state"] != "OUTCOME_UNKNOWN": return "no_change"
            amount = row["amount"]
            if outcome == "success":
                db.execute("UPDATE account SET uncertain=uncertain-?,committed=committed+? WHERE id=1",
                           (amount, amount))
                db.execute("INSERT INTO effect VALUES (?,?)", ("effect:" + operation_id, operation_id))
                state = "COMMITTED"
            else:
                db.execute("UPDATE account SET uncertain=uncertain-?,allocated=allocated-? WHERE id=1",
                           (amount, amount))
                state = "FAILED"
            db.execute("UPDATE operation SET state=? WHERE id=?", (state, operation_id))
            return state

    def recover(self, operation_id: str, *, entered=None, release=None) -> str:
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            if entered: entered.set()
            if release and not release.wait(10): raise TimeoutError("controlled schedule timed out")
            row = db.execute("SELECT * FROM operation WHERE id=?", (operation_id,)).fetchone()
            if row is None or row["state"] != "RESERVED" or row["permit"]:
                return "retained_possible_dispatch"
            amount = row["amount"]
            db.execute("UPDATE account SET reserved=reserved-?,allocated=allocated-? WHERE id=1",
                       (amount, amount))
            db.execute("UPDATE operation SET state='CANCELLED' WHERE id=?", (operation_id,))
            return "released_undispatched"

    def snapshot(self):
        with self._db() as db:
            account = dict(db.execute("SELECT * FROM account WHERE id=1").fetchone())
            operations = {r["id"]: {"state": r["state"], "permit": r["permit"]}
                          for r in db.execute("SELECT * FROM operation ORDER BY id")}
            effects = [r["id"] for r in db.execute("SELECT * FROM effect ORDER BY id")]
        assert min(account[k] for k in ("committed", "reserved", "uncertain", "allocated")) >= 0
        assert account["committed"] + account["reserved"] + account["uncertain"] <= self.budget
        assert account["allocated"] <= self.due
        return {"account": account, "operations": operations, "effects": effects}


def _race(store: Store, left, right):
    barrier = Barrier(2)
    def call(fn):
        barrier.wait(10)
        return fn()
    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(call, left)
        b = pool.submit(call, right)
        return a.result(10), b.result(10)


def _ordered_race(store: Store, first, second):
    entered, second_started, release = Event(), Event(), Event()
    def competing():
        second_started.set()
        return second()
    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(first, entered, release)
        if not entered.wait(10): raise TimeoutError("first writer did not enter")
        b = pool.submit(competing)
        if not second_started.wait(10): raise TimeoutError("competing writer did not start")
        release.set()
        return a.result(10), b.result(10)


def experiments() -> dict:
    cases = []
    with TemporaryDirectory(prefix="razor-controlled-") as temp:
        root = Path(temp)
        s = Store(root / "budget.sqlite", budget=100, due=200)
        outcome = _race(s, lambda: s.reserve("a", 60), lambda: s.reserve("b", 60))
        cases.append({"case": "concurrent_budget", "schedule": "two writers begin together; BEGIN IMMEDIATE serializes",
                      "results": outcome, "state": s.snapshot()})
        s = Store(root / "invoice.sqlite", budget=200, due=100)
        outcome = _race(s, lambda: s.reserve("a", 100), lambda: s.reserve("b", 100))
        cases.append({"case": "concurrent_invoice", "schedule": "two writers begin together; obligation allocation serializes",
                      "results": outcome, "state": s.snapshot()})
        s = Store(root / "permit.sqlite", budget=100, due=100)
        s.reserve("a", 60)
        outcome = _race(s, lambda: s.dispatch("a"), lambda: s.dispatch("a"))
        s.observe("a", "success")
        cases.append({"case": "permit_replay", "schedule": "concurrent dispatch attempts for one operation",
                      "results": outcome, "state": s.snapshot()})
        for ordering in ("recovery_first", "dispatch_first"):
            s = Store(root / f"{ordering}.sqlite", budget=100, due=100)
            s.reserve("a", 60)
            if ordering == "recovery_first":
                outcome = _ordered_race(s, lambda entered, release: s.recover("a", entered=entered, release=release),
                                        lambda: s.dispatch("a"))
            else:
                outcome = _ordered_race(s, lambda entered, release: s.dispatch("a", entered=entered, release=release),
                                        lambda: s.recover("a"))
            cases.append({"case": ordering, "schedule": "first writer holds lock before second attempts",
                          "results": outcome, "state": s.snapshot()})
        s = Store(root / "uncertain.sqlite", budget=100, due=100)
        s.reserve("a", 60)
        s.dispatch("a")
        pre = s.observe("a", "unknown")
        retained = s.snapshot()
        reconciled = s.reconcile("a", "success")
        repeated = s.reconcile("a", "success")
        cases.append({"case": "unknown_then_reconcile", "schedule": "effect confirmation delayed until authenticated fixture reconciliation",
                      "results": [pre, reconciled, repeated], "before_reconcile": retained,
                      "state": s.snapshot()})
    return {"status": "research_sqlite_controlled_development_only",
            "cases": cases, "external_provider_requests": 0}


def write_experiments(path: Path):
    if path.exists(): raise FileExistsError(path)
    result = experiments()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    return result
