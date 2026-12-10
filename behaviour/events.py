"""Append-only local observation journal; written inside existing SQLite transactions.

Only trusted in-process services call ``append``. There is no transaction API for
arbitrary event insertion. Records are operational observations, not immutable
cryptographic evidence or verified external-provider facts.
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable


EVENT_TYPES = frozenset({
    'contract_registered', 'contract_lifecycle', 'operation_proposed',
    'operation_retry', 'approval_requested', 'approval_decided', 'approval_revoked',
    'policy_denied', 'reservation_created', 'reservation_transition',
    'simulated_reconciliation', 'operation_recovered',
})
MAX_PAYLOAD_BYTES = 8192


def _utc(value: datetime) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError('aware event timestamp required')
    return value.astimezone(timezone.utc)


class EventJournal:
    def __init__(self, path: str | Path, *, clock: Callable[[], datetime] | None = None):
        self.path = Path(path)
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        with sqlite3.connect(self.path, timeout=20) as db:
            db.execute('BEGIN IMMEDIATE')
            present = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='behaviour_meta'").fetchone()
            if not present:
                preexisting = False
                for name in ('contracts', 'local_operations', 'local_approvals',
                             'financial_reservations', 'financial_events',
                             'local_operation_attempts', 'mcp_observations'):
                    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone():
                        if db.execute(f'SELECT 1 FROM {name} LIMIT 1').fetchone():
                            preexisting = True
                db.execute('''CREATE TABLE behaviour_meta (
                    singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                    coverage_start_at TEXT NOT NULL,
                    prior_history_unavailable INTEGER NOT NULL CHECK(prior_history_unavailable IN (0,1)))''')
                db.execute('INSERT INTO behaviour_meta VALUES (1,?,?)',
                           (_utc(self.clock()).isoformat(), int(preexisting)))
            db.execute('''CREATE TABLE IF NOT EXISTS behaviour_events (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id TEXT NOT NULL UNIQUE,
                schema_version TEXT NOT NULL CHECK(schema_version='razor-behaviour-event-v1'),
                tenant TEXT NOT NULL, principal TEXT NOT NULL, agent TEXT NOT NULL,
                contract_id TEXT NOT NULL, revision INTEGER NOT NULL,
                operation_id TEXT, event_type TEXT NOT NULL,
                occurred_at TEXT NOT NULL, recorded_at TEXT NOT NULL,
                source_class TEXT NOT NULL, payload_json TEXT NOT NULL)''')
            db.execute('''CREATE INDEX IF NOT EXISTS behaviour_scope_time
                ON behaviour_events(tenant,principal,agent,recorded_at,sequence)''')
            db.execute('''CREATE INDEX IF NOT EXISTS behaviour_operation
                ON behaviour_events(tenant,operation_id,sequence)''')

    def append(self, db: sqlite3.Connection, *, event_type: str, tenant: str,
               principal: str, agent: str, contract_id: str, revision: int,
               operation_id: str | None = None, payload: dict | None = None,
               source_class: str = 'server_observed_local',
               occurred_at: datetime | None = None) -> int:
        if event_type not in EVENT_TYPES or source_class not in {
            'server_observed_local', 'authenticated_agent_attempt', 'authoritative_local_ledger',
            'authenticated_principal_local', 'trusted_local_simulator'}:
            raise ValueError('unsupported behavioural event')
        if not all(isinstance(x, str) and 1 <= len(x) <= 128
                   for x in (tenant, principal, agent, contract_id)):
            raise ValueError('invalid behavioural event scope')
        if type(revision) is not int or revision < 1:
            raise ValueError('invalid behavioural event revision')
        if operation_id is not None and (not isinstance(operation_id, str) or not 1 <= len(operation_id) <= 128):
            raise ValueError('invalid behavioural operation reference')
        raw = json.dumps(payload or {}, sort_keys=True, separators=(',', ':'), ensure_ascii=False,
                         allow_nan=False)
        if len(raw.encode()) > MAX_PAYLOAD_BYTES:
            raise ValueError('behavioural event payload too large')
        now = _utc(self.clock())
        last = db.execute('SELECT recorded_at FROM behaviour_events ORDER BY sequence DESC LIMIT 1').fetchone()
        if last:
            prior = datetime.fromisoformat(last[0])
            if now < prior:
                now = prior  # server clock regression cannot move availability backwards
        occurred = _utc(occurred_at) if occurred_at is not None else now
        if occurred > now:
            raise ValueError('event occurrence after availability')
        cursor = db.execute('''INSERT INTO behaviour_events
            (event_id,schema_version,tenant,principal,agent,contract_id,revision,operation_id,
             event_type,occurred_at,recorded_at,source_class,payload_json)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)''',
            (uuid.uuid4().hex, 'razor-behaviour-event-v1', tenant, principal, agent,
             contract_id, revision, operation_id, event_type, occurred.isoformat(),
             now.isoformat(), source_class, raw))
        return int(cursor.lastrowid)
