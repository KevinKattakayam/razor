"""SQLite financial exposure ledger. No method grants payment execution permission."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from authorization import AuthorizationRegistry, IntentContractV2, ProposedAction, ProposedActionV2
from authorization.contracts import MAX_MINOR_UNITS, utc


class LedgerError(ValueError):
    """Restrictive financial operation failure with a stable reason code."""


def _digest(value: dict) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                                     ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def transaction_digest(action: ProposedAction) -> str:
    return _digest(action.model_dump(mode='json'))


class FinancialLedger:
    """Single-host SQLite simulation ledger sharing the authorization registry DB.

    Only an internal caller may invoke mutators; there are no public HTTP routes.
    ProposedAction facts remain caller supplied. The ledger never grants execution.
    """

    OBLIGATION = {'RESERVED': 'reserved', 'DISPATCH_PENDING': 'uncertain',
                  'DISPATCHED': 'uncertain', 'OUTCOME_UNKNOWN': 'uncertain',
                  'COMMITTED': 'committed'}
    TERMINAL = {'COMMITTED', 'RELEASED', 'FAILED', 'EXPIRED', 'CANCELLED'}

    def __init__(self, registry: AuthorizationRegistry, *, clock: Callable[[], datetime] | None = None):
        self.registry = registry
        self.path = Path(registry.path)
        self.clock = clock or registry.clock
        self.events = registry.events
        with self._db() as db:
            db.executescript('''
            CREATE TABLE IF NOT EXISTS budget_accounts (
              account_id TEXT PRIMARY KEY, tenant TEXT NOT NULL, principal TEXT NOT NULL,
              contract_id TEXT NOT NULL, currency TEXT NOT NULL CHECK(currency='INR'),
              revision INTEGER NOT NULL, ceiling INTEGER NOT NULL CHECK(ceiling BETWEEN 1 AND 1000000000000),
              committed INTEGER NOT NULL DEFAULT 0 CHECK(committed>=0),
              reserved INTEGER NOT NULL DEFAULT 0 CHECK(reserved>=0),
              uncertain INTEGER NOT NULL DEFAULT 0 CHECK(uncertain>=0),
              version INTEGER NOT NULL DEFAULT 1, UNIQUE(tenant,contract_id));
            CREATE TABLE IF NOT EXISTS financial_reservations (
              reservation_id TEXT PRIMARY KEY, operation_id TEXT NOT NULL,
              operation_digest TEXT NOT NULL, tenant TEXT NOT NULL, principal TEXT NOT NULL,
              agent TEXT NOT NULL, contract_id TEXT NOT NULL, revision INTEGER NOT NULL,
              account_id TEXT NOT NULL REFERENCES budget_accounts(account_id),
              transaction_digest TEXT NOT NULL, amount INTEGER NOT NULL CHECK(amount BETWEEN 1 AND 1000000000000),
              currency TEXT NOT NULL CHECK(currency='INR'), state TEXT NOT NULL,
              provider_ref TEXT, created_at TEXT NOT NULL, expires_at TEXT NOT NULL,
              authorization_digest TEXT NOT NULL, UNIQUE(tenant,operation_id));
            CREATE TABLE IF NOT EXISTS financial_events (
              tenant TEXT NOT NULL, event_id TEXT NOT NULL, event_digest TEXT NOT NULL,
              reservation_id TEXT NOT NULL, outcome TEXT NOT NULL, recorded_at TEXT NOT NULL,
              PRIMARY KEY(tenant,event_id));
            CREATE UNIQUE INDEX IF NOT EXISTS unique_simulated_provider_ref
              ON financial_reservations(tenant,provider_ref) WHERE provider_ref IS NOT NULL;
            CREATE TABLE IF NOT EXISTS financial_history (
              sequence INTEGER PRIMARY KEY AUTOINCREMENT, account_id TEXT NOT NULL,
              reservation_id TEXT, event_type TEXT NOT NULL, before_state TEXT,
              after_state TEXT, recorded_at TEXT NOT NULL, detail_digest TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS reservation_quantities (
              reservation_id TEXT NOT NULL REFERENCES financial_reservations(reservation_id),
              merchant TEXT NOT NULL, sku TEXT NOT NULL, unit TEXT NOT NULL CHECK(unit='each'),
              quantity INTEGER NOT NULL CHECK(quantity BETWEEN 1 AND 1000000),
              PRIMARY KEY(reservation_id,merchant,sku));
            ''')

    def _db(self):
        db = sqlite3.connect(self.path, timeout=20)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('PRAGMA busy_timeout=20000')
        return db

    def _now(self) -> datetime:
        return utc(self.clock())

    @staticmethod
    def _view(row: sqlite3.Row) -> dict:
        result = dict(row)
        result['execution_authorized'] = False
        result['classification'] = 'local_simulation'
        return result

    @staticmethod
    def _account_view(row: sqlite3.Row) -> dict:
        value = dict(row)
        value['outstanding_exposure'] = value['reserved'] + value['uncertain']
        value['available'] = max(0, value['ceiling'] - value['committed'] - value['outstanding_exposure'])
        value['over_ceiling'] = max(0, value['committed'] + value['outstanding_exposure'] - value['ceiling'])
        value['execution_authorized'] = False
        value['classification'] = 'local_simulation'
        return value

    def account(self, *, tenant: str, contract_id: str) -> dict | None:
        with self._db() as db:
            row = db.execute('''SELECT b.*, c.state AS authorization_state
                                FROM budget_accounts b LEFT JOIN contracts c
                                ON c.tenant=b.tenant AND c.contract_id=b.contract_id AND c.revision=b.revision
                                WHERE b.tenant=? AND b.contract_id=?''',
                             (tenant, contract_id)).fetchone()
        return self._account_view(row) if row else None

    def reservation(self, *, tenant: str, reservation_id: str) -> dict | None:
        with self._db() as db:
            row = db.execute('SELECT * FROM financial_reservations WHERE tenant=? AND reservation_id=?',
                             (tenant, reservation_id)).fetchone()
        return self._view(row) if row else None

    def quantity_account(self, *, tenant: str, contract_id: str) -> list[dict]:
        """Derived from reservation rows; no independently mutable quantity cache."""
        with self._db() as db:
            db.execute('BEGIN')
            head = db.execute('SELECT revision FROM contract_heads WHERE tenant=? AND contract_id=?',
                              (tenant, contract_id)).fetchone()
            found = self.registry.lookup(tenant=tenant, contract_id=contract_id,
                                         revision=head['revision']) if head else None
            if found is None or not isinstance(found[0].contract, IntentContractV2):
                return []
            contract = found[0].contract
            result = []
            for limit in contract.product_limits:
                key = (limit.product.merchant_id, limit.product.sku)
                rows = db.execute('''SELECT q.quantity,r.state FROM reservation_quantities q
                    JOIN financial_reservations r ON r.reservation_id=q.reservation_id
                    WHERE r.tenant=? AND r.contract_id=? AND q.merchant=? AND q.sku=?''',
                    (tenant, contract_id, *key)).fetchall()
                counts = {bucket: sum(r['quantity'] for r in rows if self.OBLIGATION.get(r['state']) == bucket)
                          for bucket in ('committed', 'reserved', 'uncertain')}
                result.append({'merchant_id': key[0], 'sku': key[1], 'unit': limit.unit,
                               'ceiling': limit.max_cumulative, **counts,
                               'available': max(0, limit.max_cumulative-sum(counts.values())),
                               'classification': 'local_simulation'})
            return result

    def _history(self, db, account_id: str, reservation_id: str | None, event: str,
                 before: str | None, after: str | None, detail: dict) -> None:
        db.execute('INSERT INTO financial_history(account_id,reservation_id,event_type,before_state,after_state,recorded_at,detail_digest) VALUES (?,?,?,?,?,?,?)',
                   (account_id, reservation_id, event, before, after, self._now().isoformat(), _digest(detail)))

    def reserve(self, action: ProposedAction, *, operation_id: str,
                ttl: timedelta = timedelta(minutes=15), canonical_operation_digest: str | None = None) -> dict:
        with self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            return self.reserve_in_transaction(db, action, operation_id=operation_id,
                ttl=ttl, canonical_operation_digest=canonical_operation_digest)

    def reserve_in_transaction(self, db, action: ProposedAction, *, operation_id: str,
                ttl: timedelta = timedelta(minutes=15), canonical_operation_digest: str | None = None) -> dict:
        if not db.in_transaction:
            raise LedgerError('writer_transaction_required')
        if not isinstance(operation_id, str) or not (1 <= len(operation_id) <= 128):
            raise LedgerError('invalid_operation_id')
        if not isinstance(ttl, timedelta) or not timedelta(0) < ttl <= timedelta(hours=24):
            raise LedgerError('invalid_reservation_ttl')
        if type(action.amount_minor) is not int or not 1 <= action.amount_minor <= MAX_MINOR_UNITS:
            raise LedgerError('invalid_amount')
        now = self._now()
        if canonical_operation_digest is not None and (not isinstance(canonical_operation_digest, str)
                or len(canonical_operation_digest) != 64
                or any(ch not in '0123456789abcdef' for ch in canonical_operation_digest)):
            raise LedgerError('invalid_canonical_operation_digest')
        txn_digest = canonical_operation_digest or transaction_digest(action)
        op_digest = _digest({'tenant': action.tenant_id, 'principal': action.principal_id,
                             'agent': action.agent_id, 'contract_id': action.contract_id,
                             'revision': action.revision, 'action': action.action,
                             'transaction_digest': txn_digest, 'amount': action.amount_minor,
                             'currency': action.currency})
        existing = db.execute('SELECT * FROM financial_reservations WHERE tenant=? AND operation_id=?',
                              (action.tenant_id, operation_id)).fetchone()
        if existing:
            if existing['operation_digest'] != op_digest:
                raise LedgerError('operation_id_content_conflict')
            result = self._view(existing)
            result['idempotent_retry'] = True
            result['current_authorization_verified'] = False
            return result
        # All registry writers contend on this same SQLite file. No lifecycle writer can
        # commit between the verification and the reservation commit.
        auth = self.registry.verify_action(action, at=now)
        if not auth['authorization_verified']:
            raise LedgerError('authorization_restrictive:' + ','.join(auth['failed_constraints']))
        found = self.registry.lookup(tenant=action.tenant_id, contract_id=action.contract_id,
                                     revision=action.revision)
        if found is None:
            raise LedgerError('contract_not_found')
        contract = found[0].contract
        quantities = {}
        if isinstance(contract, IntentContractV2):
            if not isinstance(action, ProposedActionV2):
                raise LedgerError('item_facts_required')
            missing = db.execute('''SELECT 1 FROM financial_reservations r
                JOIN contracts c ON c.tenant=r.tenant AND c.contract_id=r.contract_id
                  AND c.revision=r.revision
                WHERE r.tenant=? AND r.contract_id=?
                  AND json_extract(c.envelope_json,'$.contract.schema_version')='razor-intent-v2'
                  AND NOT EXISTS (SELECT 1 FROM reservation_quantities q
                                  WHERE q.reservation_id=r.reservation_id) LIMIT 1''',
                (action.tenant_id, action.contract_id)).fetchone()
            if missing:
                raise LedgerError('quantity_history_incomplete')
            for item in action.items:
                key = (item.product.merchant_id, item.product.sku)
                quantities[key] = quantities.get(key, 0) + item.quantity
            limits = {(x.product.merchant_id, x.product.sku): x.max_cumulative
                      for x in contract.product_limits}
            for key, count in quantities.items():
                if key not in limits:
                    raise LedgerError('quantity_limit_missing')
                used = db.execute('''SELECT COALESCE(SUM(q.quantity),0) FROM reservation_quantities q
                    JOIN financial_reservations r ON r.reservation_id=q.reservation_id
                    WHERE r.tenant=? AND r.contract_id=? AND q.merchant=? AND q.sku=?
                    AND r.state IN ('RESERVED','DISPATCH_PENDING','DISPATCHED','OUTCOME_UNKNOWN','COMMITTED')''',
                    (action.tenant_id, action.contract_id, *key)).fetchone()[0]
                if used + count > limits[key]:
                    raise LedgerError('insufficient_quantity_authority')
        head = db.execute('SELECT revision FROM contract_heads WHERE tenant=? AND contract_id=?',
                          (action.tenant_id, action.contract_id)).fetchone()
        if not head or head['revision'] != action.revision:
            raise LedgerError('stale_contract_revision')
        account = db.execute('SELECT * FROM budget_accounts WHERE tenant=? AND contract_id=?',
                             (action.tenant_id, action.contract_id)).fetchone()
        if account is None:
            account_id = uuid.uuid4().hex
            db.execute('INSERT INTO budget_accounts(account_id,tenant,principal,contract_id,currency,revision,ceiling) VALUES (?,?,?,?,?,?,?)',
                       (account_id, action.tenant_id, contract.principal_id, contract.contract_id,
                        contract.currency, contract.revision, contract.max_cumulative_minor))
            account = db.execute('SELECT * FROM budget_accounts WHERE account_id=?', (account_id,)).fetchone()
            self._history(db, account_id, None, 'account_created', None, None,
                          {'ceiling': contract.max_cumulative_minor, 'revision': contract.revision})
        if account['principal'] != contract.principal_id or account['currency'] != contract.currency:
            raise LedgerError('contract_family_identity_changed')
        if account['revision'] > contract.revision:
            raise LedgerError('stale_contract_revision')
        if account['revision'] < contract.revision:
            db.execute('UPDATE budget_accounts SET revision=?, ceiling=?, version=version+1 WHERE account_id=?',
                       (contract.revision, contract.max_cumulative_minor, account['account_id']))
            self._history(db, account['account_id'], None, 'revision', None, None,
                          {'revision': contract.revision, 'ceiling': contract.max_cumulative_minor})
            account = db.execute('SELECT * FROM budget_accounts WHERE account_id=?',
                                 (account['account_id'],)).fetchone()
        obligations = db.execute('SELECT state,amount FROM financial_reservations WHERE account_id=?',
                                 (account['account_id'],)).fetchall()
        if any(sum(r['amount'] for r in obligations if self.OBLIGATION.get(r['state']) == bucket)
               != account[bucket] for bucket in ('committed', 'reserved', 'uncertain')):
            raise LedgerError('accounting_inconsistent')
        available = account['ceiling'] - account['committed'] - account['reserved'] - account['uncertain']
        if action.amount_minor > available:
            raise LedgerError('insufficient_authority')
        reservation_id = uuid.uuid4().hex
        db.execute('UPDATE budget_accounts SET reserved=reserved+?, version=version+1 WHERE account_id=?',
                   (action.amount_minor, account['account_id']))
        db.execute('''INSERT INTO financial_reservations VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                   (reservation_id, operation_id, op_digest, action.tenant_id, action.principal_id,
                    action.agent_id, action.contract_id, action.revision, account['account_id'],
                    txn_digest, action.amount_minor, action.currency, 'RESERVED', None,
                    now.isoformat(), (now+ttl).isoformat(), auth['contract_digest']))
        for (merchant, sku), count in quantities.items():
            db.execute('INSERT INTO reservation_quantities VALUES (?,?,?,?,?)',
                       (reservation_id, merchant, sku, 'each', count))
        self._history(db, account['account_id'], reservation_id, 'reserved', None, 'RESERVED',
                      {'operation_digest': op_digest, 'amount': action.amount_minor})
        self.events.append(db, event_type='reservation_created', tenant=action.tenant_id,
            principal=action.principal_id, agent=action.agent_id,
            contract_id=action.contract_id, revision=action.revision,
            operation_id=operation_id, source_class='authoritative_local_ledger',
            payload={'amount_minor': action.amount_minor, 'currency': action.currency,
                     'products': [{'merchant': m, 'sku': s, 'unit': 'each', 'quantity': q}
                                  for (m, s), q in sorted(quantities.items())],
                     'transaction_fact_source': 'local_gateway_or_internal_assertion'})
        return self._view(db.execute('SELECT * FROM financial_reservations WHERE reservation_id=?',
                                     (reservation_id,)).fetchone())

    def transition(self, *, tenant: str, reservation_id: str, target: str,
                   provider_ref: str | None = None) -> dict:
        """Internal local simulation transition; never dispatches to a provider."""
        with self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            return self.transition_in_transaction(db, tenant=tenant, reservation_id=reservation_id,
                                                  target=target, provider_ref=provider_ref)

    def transition_in_transaction(self, db: sqlite3.Connection, *, tenant: str, reservation_id: str,
                                  target: str, provider_ref: str | None = None) -> dict:
        """Use only from a trusted service holding BEGIN IMMEDIATE on this registry DB."""
        allowed = {'RESERVED': {'RELEASED', 'CANCELLED', 'EXPIRED', 'DISPATCH_PENDING'},
                   'DISPATCH_PENDING': {'DISPATCHED', 'OUTCOME_UNKNOWN'},
                   'DISPATCHED': {'OUTCOME_UNKNOWN'}, 'OUTCOME_UNKNOWN': set()}
        row = db.execute('SELECT * FROM financial_reservations WHERE tenant=? AND reservation_id=?',
                             (tenant, reservation_id)).fetchone()
        if not row:
            raise LedgerError('reservation_not_found')
        if row['state'] == target:
            if provider_ref is not None and provider_ref != row['provider_ref']:
                raise LedgerError('provider_ref_conflict')
            return self._view(row)
        if target not in allowed.get(row['state'], set()):
            raise LedgerError('invalid_transition')
        if target == 'EXPIRED' and self._now() < datetime.fromisoformat(row['expires_at']):
            raise LedgerError('reservation_not_expired')
        if target == 'DISPATCH_PENDING' and self._now() >= datetime.fromisoformat(row['expires_at']):
            raise LedgerError('reservation_expired')
        if target == 'DISPATCHED' and (not isinstance(provider_ref, str) or not provider_ref or len(provider_ref) > 128):
            raise LedgerError('provider_ref_required')
        if target == 'DISPATCHED' and db.execute(
                'SELECT 1 FROM financial_reservations WHERE tenant=? AND provider_ref=? AND reservation_id!=?',
                (tenant, provider_ref, reservation_id)).fetchone():
            raise LedgerError('provider_ref_conflict')
        before_bucket = self.OBLIGATION.get(row['state'])
        after_bucket = self.OBLIGATION.get(target)
        if before_bucket != after_bucket:
            if before_bucket:
                db.execute(f'UPDATE budget_accounts SET {before_bucket}={before_bucket}-?, version=version+1 WHERE account_id=?',
                               (row['amount'], row['account_id']))
            if after_bucket:
                db.execute(f'UPDATE budget_accounts SET {after_bucket}={after_bucket}+?, version=version+1 WHERE account_id=?',
                               (row['amount'], row['account_id']))
        db.execute('UPDATE financial_reservations SET state=?, provider_ref=COALESCE(?,provider_ref) WHERE reservation_id=?',
                       (target, provider_ref, reservation_id))
        self._history(db, row['account_id'], reservation_id, 'transition', row['state'], target,
                          {'provider_ref': provider_ref or ''})
        self.events.append(db, event_type='reservation_transition', tenant=row['tenant'],
            principal=row['principal'], agent=row['agent'], contract_id=row['contract_id'],
            revision=row['revision'], operation_id=row['operation_id'],
            source_class='authoritative_local_ledger', payload={'state': target})
        return self._view(db.execute('SELECT * FROM financial_reservations WHERE reservation_id=?',
                                         (reservation_id,)).fetchone())

    def reconcile_simulated(self, *, tenant: str, reservation_id: str, event_id: str,
                            provider_ref: str, transaction_digest: str, amount_minor: int,
                            currency: str, outcome: str) -> dict:
        with self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            return self.reconcile_simulated_in_transaction(db,tenant=tenant,reservation_id=reservation_id,
                event_id=event_id,provider_ref=provider_ref,transaction_digest=transaction_digest,
                amount_minor=amount_minor,currency=currency,outcome=outcome)

    def reconcile_simulated_in_transaction(self, db, *, tenant: str, reservation_id: str, event_id: str,
                            provider_ref: str, transaction_digest: str, amount_minor: int,
                            currency: str, outcome: str) -> dict:
        """Trusted local fixture only. No network event is accepted as verified provider evidence."""
        if not db.in_transaction: raise LedgerError('writer_transaction_required')
        if outcome not in {'success', 'failure', 'unknown'}:
            raise LedgerError('unsupported_outcome')
        if not isinstance(event_id, str) or not 1 <= len(event_id) <= 128:
            raise LedgerError('invalid_event_id')
        content = {'reservation_id': reservation_id, 'provider_ref': provider_ref,
                   'transaction_digest': transaction_digest, 'amount_minor': amount_minor,
                   'currency': currency, 'outcome': outcome}
        event_digest = _digest(content)
        prior = db.execute('SELECT event_digest,reservation_id FROM financial_events WHERE tenant=? AND event_id=?',
                           (tenant, event_id)).fetchone()
        if prior:
            if prior['event_digest'] != event_digest or prior['reservation_id'] != reservation_id:
                raise LedgerError('event_id_content_conflict')
            row = db.execute('SELECT * FROM financial_reservations WHERE tenant=? AND reservation_id=?',
                             (tenant, reservation_id)).fetchone()
            return self._view(row)
        row = db.execute('SELECT * FROM financial_reservations WHERE tenant=? AND reservation_id=?',
                         (tenant, reservation_id)).fetchone()
        if not row:
            raise LedgerError('reservation_not_found')
        if (row['provider_ref'] != provider_ref or row['transaction_digest'] != transaction_digest
                or type(amount_minor) is not int or row['amount'] != amount_minor or row['currency'] != currency):
            raise LedgerError('reconciliation_mismatch')
        if row['state'] not in {'DISPATCHED', 'OUTCOME_UNKNOWN'}:
            raise LedgerError('reconciliation_state_invalid')
        target = {'success': 'COMMITTED', 'failure': 'FAILED', 'unknown': 'OUTCOME_UNKNOWN'}[outcome]
        db.execute('INSERT INTO financial_events VALUES (?,?,?,?,?,?)',
                   (tenant, event_id, event_digest, reservation_id, outcome, self._now().isoformat()))
        if target != row['state']:
            if target != 'OUTCOME_UNKNOWN':
                db.execute('UPDATE budget_accounts SET uncertain=uncertain-?, '
                           + ('committed=committed+?, ' if target == 'COMMITTED' else '')
                           + 'version=version+1 WHERE account_id=?',
                           ((row['amount'], row['amount'], row['account_id']) if target == 'COMMITTED'
                            else (row['amount'], row['account_id'])))
            db.execute('UPDATE financial_reservations SET state=? WHERE reservation_id=?',
                       (target, reservation_id))
        self._history(db, row['account_id'], reservation_id, 'simulated_reconciliation',
                      row['state'], target, {'event_digest': event_digest})
        self.events.append(db, event_type='simulated_reconciliation', tenant=row['tenant'],
            principal=row['principal'], agent=row['agent'], contract_id=row['contract_id'],
            revision=row['revision'], operation_id=row['operation_id'],
            source_class='trusted_local_simulator',
            payload={'state': target, 'amount_minor': row['amount'],
                     'currency': row['currency'], 'outcome': outcome})
        return self._view(db.execute('SELECT * FROM financial_reservations WHERE reservation_id=?',
                                     (reservation_id,)).fetchone())

    def check_consistency(self) -> list[str]:
        problems = []
        with self._db() as db:
            db.execute('BEGIN')
            accounts = db.execute('SELECT * FROM budget_accounts').fetchall()
            for account in accounts:
                rows = db.execute('SELECT state,amount,tenant,principal,currency FROM financial_reservations WHERE account_id=?',
                                  (account['account_id'],)).fetchall()
                for bucket in ('committed', 'reserved', 'uncertain'):
                    computed = sum(r['amount'] for r in rows if self.OBLIGATION.get(r['state']) == bucket)
                    if computed != account[bucket]:
                        problems.append(f"{account['account_id']}:{bucket}_mismatch")
                if any(r['tenant'] != account['tenant'] or r['principal'] != account['principal']
                       or r['currency'] != account['currency'] for r in rows):
                    problems.append(f"{account['account_id']}:identity_mismatch")
                incomplete = db.execute('''SELECT COUNT(*) FROM financial_reservations r
                    JOIN contracts c ON c.tenant=r.tenant AND c.contract_id=r.contract_id
                      AND c.revision=r.revision
                    WHERE r.account_id=?
                      AND json_extract(c.envelope_json,'$.contract.schema_version')='razor-intent-v2'
                      AND NOT EXISTS (SELECT 1 FROM reservation_quantities q
                                      WHERE q.reservation_id=r.reservation_id)''',
                    (account['account_id'],)).fetchone()[0]
                if incomplete:
                    problems.append(f"{account['account_id']}:quantity_history_incomplete")
                head = db.execute('SELECT revision FROM contract_heads WHERE tenant=? AND contract_id=?',
                                  (account['tenant'], account['contract_id'])).fetchone()
                found = self.registry.lookup(tenant=account['tenant'], contract_id=account['contract_id'],
                                             revision=head['revision']) if head else None
                if found and isinstance(found[0].contract, IntentContractV2):
                    for limit in found[0].contract.product_limits:
                        used = db.execute('''SELECT COALESCE(SUM(q.quantity),0) FROM reservation_quantities q
                            JOIN financial_reservations r ON r.reservation_id=q.reservation_id
                            WHERE r.account_id=? AND q.merchant=? AND q.sku=?
                              AND r.state IN ('RESERVED','DISPATCH_PENDING','DISPATCHED','OUTCOME_UNKNOWN','COMMITTED')''',
                            (account['account_id'], limit.product.merchant_id,
                             limit.product.sku)).fetchone()[0]
                        if used > limit.max_cumulative:
                            problems.append(f"{account['account_id']}:quantity_over_ceiling:{limit.product.merchant_id}:{limit.product.sku}")
        return problems
