"""Single-host, offline execution kernel with locally provisioned identities and provider."""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from authorization import (AuthorizationRegistry, IntentContractV2, ProductIdentity,
                           ProposedAction, ProposedActionV2, ProposedItem)
from authorization.contracts import MAX_MINOR_UNITS, canonical, utc
from financial_ledger import FinancialLedger, LedgerError
from layer4_evidence.assembler import decide

from .models import CanonicalOperation, OperationLine, PurchaseRequest, parse_operation
from .banking_models import NativeOperation


class FirewallError(ValueError):
    """Restrictive local execution failure; messages are stable reason codes."""


def _hash(value: dict) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def _now(clock: Callable[[], datetime]) -> datetime:
    return utc(clock())


@dataclass(frozen=True)
class _Identity:
    tenant: str
    subject: str
    role: str
    principal: str


class LocalIdentityStore:
    """Local development credentials. Provisioning is Python-only, never an HTTP route."""

    ROLES = {'principal', 'agent', 'issuer', 'catalog', 'gateway', 'reconciler', 'admin', 'financial_source', 'investigator'}

    def __init__(self, path: str | Path):
        self.path = Path(path)
        with self._db() as db:
            db.execute('''CREATE TABLE IF NOT EXISTS local_identities (
                tenant TEXT NOT NULL, subject TEXT NOT NULL, role TEXT NOT NULL,
                principal TEXT NOT NULL, salt BLOB NOT NULL, secret_hash BLOB NOT NULL,
                active INTEGER NOT NULL DEFAULT 1, PRIMARY KEY(tenant,subject))''')

    def _db(self):
        db = sqlite3.connect(self.path, timeout=20)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA busy_timeout=20000')
        return db

    def provision(self, *, tenant: str, subject: str, role: str, principal: str, secret: str) -> None:
        if role not in self.ROLES or not all(isinstance(x, str) and 1 <= len(x) <= 128
                                             for x in (tenant, subject, principal)):
            raise FirewallError('invalid_identity')
        if not isinstance(secret, str) or len(secret) < 20:
            raise FirewallError('weak_local_credential')
        if role == 'principal' and subject != principal:
            raise FirewallError('principal_identity_mismatch')
        salt = secrets.token_bytes(16)
        digest = hashlib.scrypt(secret.encode(), salt=salt, n=2**14, r=8, p=1)
        with self._db() as db:
            db.execute('INSERT INTO local_identities VALUES (?,?,?,?,?,?,1)',
                       (tenant, subject, role, principal, salt, digest))

    def authenticate(self, *, tenant: str, subject: str, secret: str) -> _Identity:
        if not all(isinstance(x, str) for x in (tenant, subject, secret)):
            raise FirewallError('authentication_failed')
        with self._db() as db:
            row = db.execute('SELECT * FROM local_identities WHERE tenant=? AND subject=? AND active=1',
                             (tenant, subject)).fetchone()
        if row is None:
            raise FirewallError('authentication_failed')
        candidate = hashlib.scrypt(secret.encode(), salt=row['salt'], n=2**14, r=8, p=1)
        if not hmac.compare_digest(candidate, row['secret_hash']):
            raise FirewallError('authentication_failed')
        return _Identity(row['tenant'], row['subject'], row['role'], row['principal'])


class LocalCatalog:
    """Server-controlled local fixture, not verified external merchant data."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        with self._db() as db:
            db.executescript('''
            CREATE TABLE IF NOT EXISTS local_merchants (
              tenant TEXT NOT NULL, merchant TEXT NOT NULL, beneficiary TEXT NOT NULL,
              currency TEXT NOT NULL CHECK(currency='INR'), revision INTEGER NOT NULL,
              active INTEGER NOT NULL, PRIMARY KEY(tenant,merchant));
            CREATE TABLE IF NOT EXISTS local_products (
              tenant TEXT NOT NULL, merchant TEXT NOT NULL, sku TEXT NOT NULL,
              category TEXT NOT NULL, price_minor INTEGER NOT NULL CHECK(price_minor BETWEEN 1 AND 1000000000000),
              revision INTEGER NOT NULL, active INTEGER NOT NULL,
              PRIMARY KEY(tenant,merchant,sku));
            ''')

    def _db(self):
        db = sqlite3.connect(self.path, timeout=20)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA busy_timeout=20000')
        return db

    def provision_merchant(self, *, tenant: str, merchant: str, beneficiary: str,
                           currency: str = 'INR') -> None:
        if currency != 'INR' or not all(isinstance(x, str) and 1 <= len(x) <= 128
                                        for x in (tenant, merchant, beneficiary)):
            raise FirewallError('invalid_merchant')
        with self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            old = db.execute('SELECT revision FROM local_merchants WHERE tenant=? AND merchant=?',
                             (tenant, merchant)).fetchone()
            db.execute('''INSERT INTO local_merchants VALUES (?,?,?,?,?,1)
                          ON CONFLICT(tenant,merchant) DO UPDATE SET beneficiary=excluded.beneficiary,
                          currency=excluded.currency, revision=excluded.revision, active=1''',
                       (tenant, merchant, beneficiary, currency, old['revision']+1 if old else 1))

    def provision_product(self, *, tenant: str, merchant: str, sku: str,
                          category: str, price_minor: int) -> None:
        if type(price_minor) is not int or not 1 <= price_minor <= MAX_MINOR_UNITS:
            raise FirewallError('invalid_product_price')
        if not all(isinstance(x, str) and 1 <= len(x) <= 128 for x in (tenant, merchant, sku, category)):
            raise FirewallError('invalid_product')
        with self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            old = db.execute('SELECT revision,category FROM local_products WHERE tenant=? AND merchant=? AND sku=?',
                             (tenant, merchant, sku)).fetchone()
            if old and old['category'] != category:
                raise FirewallError('product_identity_conflict')
            db.execute('''INSERT INTO local_products VALUES (?,?,?,?,?,?,1)
                          ON CONFLICT(tenant,merchant,sku) DO UPDATE SET category=excluded.category,
                          price_minor=excluded.price_minor, revision=excluded.revision, active=1''',
                       (tenant, merchant, sku, category, price_minor, old['revision']+1 if old else 1))

    def resolve(self, db: sqlite3.Connection, *, tenant: str, request: PurchaseRequest) -> tuple[str, str, tuple[OperationLine, ...], str, int]:
        merchant = db.execute('SELECT * FROM local_merchants WHERE tenant=? AND merchant=? AND active=1',
                              (tenant, request.merchant_id)).fetchone()
        if merchant is None or merchant['currency'] != 'INR':
            raise FirewallError('merchant_unavailable')
        lines = []
        for item in sorted(request.lines, key=lambda x: x.sku):
            product = db.execute('''SELECT * FROM local_products WHERE tenant=? AND merchant=?
                                    AND sku=? AND active=1''',
                                 (tenant, request.merchant_id, item.sku)).fetchone()
            if product is None:
                raise FirewallError('product_unavailable')
            lines.append(OperationLine(sku=item.sku, category=product['category'],
                                       quantity=item.quantity, unit_price_minor=product['price_minor'],
                                       product_revision=product['revision']))
        total = sum(line.quantity * line.unit_price_minor for line in lines)
        if not 1 <= total <= MAX_MINOR_UNITS:
            raise FirewallError('amount_out_of_bounds')
        quote_revision = _hash({'merchant_revision': merchant['revision'],
                                'beneficiary': merchant['beneficiary'],
                                'lines': [line.model_dump(mode='json') for line in lines]})
        return merchant['beneficiary'], merchant['currency'], tuple(lines), quote_revision, total

    def search(self, *, tenant: str, merchant_id: str) -> list[dict]:
        with self._db() as db:
            merchant = db.execute('SELECT 1 FROM local_merchants WHERE tenant=? AND merchant=? AND active=1',
                                  (tenant, merchant_id)).fetchone()
            if merchant is None:
                raise FirewallError('merchant_unavailable')
            rows = db.execute('''SELECT sku, category, price_minor, revision FROM local_products
                                 WHERE tenant=? AND merchant=? AND active=1 ORDER BY sku LIMIT 100''',
                              (tenant, merchant_id)).fetchall()
        return [dict(row) for row in rows]


class SimulatedProvider:
    """Persistent offline fixture. Only the associated firewall has its invocation capability."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.__capability = object()
        with self._db() as db:
            db.executescript('''
            CREATE TABLE IF NOT EXISTS simulated_provider_ops (
              tenant TEXT NOT NULL, provider_ref TEXT NOT NULL, operation_digest TEXT NOT NULL,
              amount INTEGER NOT NULL, currency TEXT NOT NULL, outcome TEXT NOT NULL,
              invocation_count INTEGER NOT NULL, PRIMARY KEY(tenant,provider_ref));
            CREATE TABLE IF NOT EXISTS simulated_financial_payloads (
              tenant TEXT, provider_ref TEXT, operation_json TEXT, evidence_digest TEXT,
              effect_id TEXT UNIQUE, PRIMARY KEY(tenant,provider_ref));
            CREATE TRIGGER IF NOT EXISTS immutable_simulated_financial_payloads_update BEFORE UPDATE ON simulated_financial_payloads BEGIN SELECT RAISE(ABORT,'immutable_simulator_payload'); END;
            CREATE TRIGGER IF NOT EXISTS immutable_simulated_financial_payloads_delete BEFORE DELETE ON simulated_financial_payloads BEGIN SELECT RAISE(ABORT,'immutable_simulator_payload'); END;
            CREATE TABLE IF NOT EXISTS simulated_provider_plans (
              tenant TEXT NOT NULL, provider_ref TEXT NOT NULL, outcome TEXT NOT NULL,
              PRIMARY KEY(tenant,provider_ref));
            ''')

    def _db(self):
        db = sqlite3.connect(self.path, timeout=20)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA busy_timeout=20000')
        return db

    def _grant_gateway(self):
        return self.__capability

    def plan_local_outcome(self, *, tenant: str, provider_ref: str, outcome: str) -> None:
        if outcome not in ('success', 'failure', 'unknown'):
            raise FirewallError('unsupported_provider_plan')
        with self._db() as db:
            db.execute('INSERT INTO simulated_provider_plans VALUES (?,?,?)',
                       (tenant, provider_ref, outcome))

    def invoke(self, *, capability: object, tenant: str, provider_ref: str,
               operation_digest: str, amount: int, currency: str, financial_operation: dict | None = None,
               evidence_digest: str | None = None) -> dict:
        if capability is not self.__capability:
            raise FirewallError('provider_access_denied')
        with self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM simulated_provider_ops WHERE tenant=? AND provider_ref=?',
                             (tenant, provider_ref)).fetchone()
            if row:
                if (row['operation_digest'], row['amount'], row['currency']) != (operation_digest, amount, currency):
                    raise FirewallError('provider_operation_conflict')
                return dict(row)
            if financial_operation is not None:
                native = NativeOperation.model_validate_json(json.dumps(financial_operation))
                if native.tenant_id!=tenant or (native.digest(),native.total_minor,native.currency)!=(operation_digest,amount,currency):
                    raise FirewallError('simulator_native_payload_mismatch')
                if not evidence_digest or len(evidence_digest)!=64:
                    raise FirewallError('simulator_evidence_digest_missing')
                db.execute('INSERT INTO simulated_financial_payloads VALUES (?,?,?,?,?)',
                    (tenant,provider_ref,native.encoded().decode(),evidence_digest,uuid.uuid4().hex))
            plan = db.execute('SELECT outcome FROM simulated_provider_plans WHERE tenant=? AND provider_ref=?',
                              (tenant, provider_ref)).fetchone()
            outcome = plan['outcome'] if plan else 'success'
            db.execute('INSERT INTO simulated_provider_ops VALUES (?,?,?,?,?,?,1)',
                       (tenant, provider_ref, operation_digest, amount, currency, outcome))
            return dict(db.execute('SELECT * FROM simulated_provider_ops WHERE tenant=? AND provider_ref=?',
                                   (tenant, provider_ref)).fetchone())

    def snapshot(self, *, tenant: str, provider_ref: str) -> dict | None:
        with self._db() as db:
            row = db.execute('SELECT * FROM simulated_provider_ops WHERE tenant=? AND provider_ref=?',
                             (tenant, provider_ref)).fetchone()
        return dict(row) if row else None

    def resolve_local_unknown(self, *, tenant: str, provider_ref: str, outcome: str) -> None:
        if outcome not in ('success', 'failure'):
            raise FirewallError('unsupported_provider_outcome')
        with self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT outcome FROM simulated_provider_ops WHERE tenant=? AND provider_ref=?',
                             (tenant, provider_ref)).fetchone()
            if row is None or row['outcome'] != 'unknown':
                raise FirewallError('provider_outcome_not_unknown')
            db.execute('UPDATE simulated_provider_ops SET outcome=? WHERE tenant=? AND provider_ref=?',
                       (outcome, tenant, provider_ref))

    def invocation_count(self, *, tenant: str) -> int:
        with self._db() as db:
            return db.execute('SELECT COALESCE(SUM(invocation_count),0) FROM simulated_provider_ops WHERE tenant=?',
                              (tenant,)).fetchone()[0]


class LocalFirewall:
    """Local execution kernel. All public service calls authenticate their own actor."""

    def __init__(self, path: str | Path, *, clock: Callable[[], datetime] | None = None,
                 risk_evaluator: Callable[[CanonicalOperation], tuple[dict, dict]] | None = None,
                 provider_config=None, provider_webhook_secrets=None):
        self.path = Path(path)
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.registry = AuthorizationRegistry(self.path, clock=self.clock)
        self.events = self.registry.events
        self.ledger = FinancialLedger(self.registry, clock=self.clock)
        self.identities = LocalIdentityStore(self.path)
        self.catalog = LocalCatalog(self.path)
        self.integration = None
        self.provider = SimulatedProvider(self.path)
        self.__provider_capability = self.provider._grant_gateway()
        self.risk_evaluator = risk_evaluator
        with self._db() as db:
            db.executescript('''
            CREATE TABLE IF NOT EXISTS local_operations (
              tenant TEXT NOT NULL, operation_id TEXT NOT NULL, principal TEXT NOT NULL,
              agent TEXT NOT NULL, digest TEXT NOT NULL, operation_json TEXT NOT NULL,
              request_json TEXT NOT NULL, state TEXT NOT NULL, approval_id TEXT,
              reservation_id TEXT, permit_id TEXT, risk_json TEXT, reason TEXT,
              created_at TEXT NOT NULL, PRIMARY KEY(tenant,operation_id));
            CREATE TABLE IF NOT EXISTS local_approvals (
              approval_id TEXT PRIMARY KEY, challenge_id TEXT NOT NULL UNIQUE,
              kind TEXT NOT NULL, tenant TEXT NOT NULL, principal TEXT NOT NULL,
              agent TEXT NOT NULL, contract_id TEXT NOT NULL, revision INTEGER NOT NULL,
              contract_digest TEXT NOT NULL, operation_digest TEXT, state TEXT NOT NULL,
              created_at TEXT NOT NULL, expires_at TEXT NOT NULL, decided_at TEXT);
            CREATE TABLE IF NOT EXISTS local_permits (
              permit_id TEXT PRIMARY KEY, tenant TEXT NOT NULL, operation_id TEXT NOT NULL,
              operation_digest TEXT NOT NULL, contract_digest TEXT NOT NULL,
              principal TEXT NOT NULL, agent TEXT NOT NULL, reservation_id TEXT NOT NULL,
              approval_id TEXT NOT NULL, purpose TEXT NOT NULL, nonce TEXT NOT NULL UNIQUE,
              created_at TEXT NOT NULL, expires_at TEXT NOT NULL, consumed_at TEXT NOT NULL,
              UNIQUE(tenant,operation_id));
            CREATE TABLE IF NOT EXISTS local_operation_attempts (
              attempt_id INTEGER PRIMARY KEY AUTOINCREMENT, tenant TEXT NOT NULL,
              operation_id TEXT NOT NULL, phase TEXT NOT NULL, reason TEXT NOT NULL,
              recorded_at TEXT NOT NULL);
            ''')

        from .evidence import EvidenceBindings
        self.evidence = EvidenceBindings(self)
        from .banking import BankingWorkflow
        self.banking = BankingWorkflow(self)
        if provider_config is not None:
            from payment_provider.runtime import OfflinePayoutRuntime
            self.integration = OfflinePayoutRuntime(self, provider_config, provider_webhook_secrets)
            self.__integration_capability = self.integration._grant_gateway()
        else:
            with self._db() as db:
                if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='provider_settings'").fetchone():
                    if db.execute('SELECT 1 FROM provider_settings').fetchone():
                        raise FirewallError('persisted_provider_configuration_required_no_fallback')

    def _db(self):
        db = sqlite3.connect(self.path, timeout=20)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('PRAGMA busy_timeout=20000')
        return db

    def _actor(self, auth: tuple[str, str, str], role: str) -> _Identity:
        if not isinstance(auth, tuple) or len(auth) != 3:
            raise FirewallError('authentication_failed')
        actor = self.identities.authenticate(tenant=auth[0], subject=auth[1], secret=auth[2])
        if actor.role != role:
            raise FirewallError('role_denied')
        return actor

    def _contract(self, db, *, tenant: str, contract_id: str, revision: int):
        head = db.execute('SELECT revision FROM contract_heads WHERE tenant=? AND contract_id=?',
                          (tenant, contract_id)).fetchone()
        found = self.registry.lookup(tenant=tenant, contract_id=contract_id, revision=revision)
        if not head or head['revision'] != revision or found is None or found[1] != 'active':
            raise FirewallError('contract_inactive_or_stale')
        signed = found[0]
        contract = signed.contract
        now = _now(self.clock)
        if not contract.not_before <= now < contract.expires_at:
            raise FirewallError('contract_time_invalid')
        try:
            self.registry.verify_signature(signed, at=now)
        except ValueError as exc:
            raise FirewallError('contract_signature_or_key_invalid') from exc
        return contract

    def _approval(self, db, *, kind: str, tenant: str, principal: str, agent: str,
                  contract_id: str, revision: int, contract_digest: str,
                  operation_digest: str | None = None):
        row = db.execute('''SELECT * FROM local_approvals WHERE kind=? AND tenant=? AND principal=?
                            AND agent=? AND contract_id=? AND revision=? AND contract_digest=?
                            AND operation_digest IS ? AND state='approved'
                            ORDER BY created_at DESC LIMIT 1''',
                         (kind, tenant, principal, agent, contract_id, revision,
                          contract_digest, operation_digest)).fetchone()
        if row is None or _now(self.clock) >= datetime.fromisoformat(row['expires_at']):
            raise FirewallError(f'{kind}_approval_missing_or_expired')
        return row

    def request_contract_approval(self, *, auth: tuple[str, str, str],
                                  contract_id: str, revision: int) -> str:
        actor = self._actor(auth, 'agent')
        with self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            contract = self._contract(db, tenant=actor.tenant, contract_id=contract_id, revision=revision)
            if contract.agent_id != actor.subject or contract.principal_id != actor.principal:
                raise FirewallError('contract_identity_mismatch')
            now = _now(self.clock)
            approval_id = uuid.uuid4().hex
            db.execute('''INSERT INTO local_approvals VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                       (approval_id, uuid.uuid4().hex, 'contract', actor.tenant, actor.principal,
                        actor.subject, contract_id, revision, contract.digest(), None, 'pending',
                        now.isoformat(), min(now+timedelta(days=1), contract.expires_at).isoformat(), None))
            self.events.append(db, event_type='approval_requested', tenant=actor.tenant,
                principal=actor.principal, agent=actor.subject, contract_id=contract_id,
                revision=revision, payload={'kind': 'contract'})
            return approval_id

    def decide_approval(self, *, auth: tuple[str, str, str], approval_id: str,
                        approve: bool, expected_digest: str | None = None,
                        expected_evidence_digest: str | None = None) -> dict:
        actor = self._actor(auth, 'principal')
        if type(approve) is not bool:
            raise FirewallError('invalid_approval_decision')
        with self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM local_approvals WHERE approval_id=?', (approval_id,)).fetchone()
            if row is None or row['tenant'] != actor.tenant or row['principal'] != actor.subject:
                raise FirewallError('approval_access_denied')
            if row['state'] != 'pending' or _now(self.clock) >= datetime.fromisoformat(row['expires_at']):
                raise FirewallError('approval_not_pending')
            bound_digest = row['contract_digest'] if row['kind'] == 'contract' else row['operation_digest']
            if expected_digest is not None and expected_digest != bound_digest:
                raise FirewallError('approval_digest_mismatch')
            if row['kind'] == 'transaction' and approve:
                op_row = db.execute('SELECT operation_json FROM local_operations WHERE tenant=? AND digest=?',
                    (actor.tenant, row['operation_digest'])).fetchone()
                if op_row is None: raise FirewallError('approval_operation_missing')
                evidence_digest = self.evidence.verify(db, parse_operation(op_row['operation_json']),
                    'approval', approval_id)
                if evidence_digest is not None and not expected_evidence_digest:
                    raise FirewallError('approval_evidence_digest_required')
                if expected_evidence_digest is not None and evidence_digest != expected_evidence_digest:
                    raise FirewallError('approval_evidence_digest_mismatch')
            # An issuer signature cannot replace this separately authenticated principal action.
            db.execute('UPDATE local_approvals SET state=?, decided_at=? WHERE approval_id=?',
                       ('approved' if approve else 'rejected', _now(self.clock).isoformat(), approval_id))
            op = db.execute('SELECT operation_id FROM local_operations WHERE tenant=? AND digest=?',
                            (actor.tenant, row['operation_digest'])).fetchone() if row['operation_digest'] else None
            self.events.append(db, event_type='approval_decided', tenant=actor.tenant,
                principal=actor.principal, agent=row['agent'], contract_id=row['contract_id'],
                revision=row['revision'], operation_id=op['operation_id'] if op else None,
                source_class='authenticated_principal_local',
                payload={'kind': row['kind'], 'decision': 'approved' if approve else 'rejected'})
            return {'approval_id': approval_id, 'state': 'approved' if approve else 'rejected',
                    'principal_id': actor.subject, 'execution_authorized': False}

    def revoke_approval(self, *, auth: tuple[str, str, str], approval_id: str) -> None:
        actor = self._actor(auth, 'principal')
        with self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM local_approvals WHERE approval_id=?', (approval_id,)).fetchone()
            if row is None or (row['tenant'], row['principal']) != (actor.tenant, actor.subject):
                raise FirewallError('approval_access_denied')
            if row['state'] not in ('pending', 'approved'):
                raise FirewallError('approval_not_revocable')
            db.execute("UPDATE local_approvals SET state='revoked', decided_at=? WHERE approval_id=?",
                       (_now(self.clock).isoformat(), approval_id))
            op = db.execute('SELECT operation_id FROM local_operations WHERE tenant=? AND digest=?',
                            (actor.tenant, row['operation_digest'])).fetchone() if row['operation_digest'] else None
            self.events.append(db, event_type='approval_revoked', tenant=actor.tenant,
                principal=actor.principal, agent=row['agent'], contract_id=row['contract_id'],
                revision=row['revision'], operation_id=op['operation_id'] if op else None,
                source_class='authenticated_principal_local', payload={'kind': row['kind']})

    def propose(self, *, auth: tuple[str, str, str], request: PurchaseRequest) -> dict:
        try:
            return self._propose_impl(auth=auth, request=request)
        except FirewallError as exc:
            # The authenticated request occurred; its asserted product/amount is
            # not promoted to a trusted financial fact when proposal fails.
            try:
                actor = self._actor(auth, 'agent')
                if isinstance(request, PurchaseRequest):
                    with self._db() as db:
                        db.execute('BEGIN IMMEDIATE')
                        self.events.append(db, event_type='policy_denied', tenant=actor.tenant,
                            principal=actor.principal, agent=actor.subject,
                            contract_id=request.contract_id, revision=request.revision,
                            operation_id=request.operation_id,
                            source_class='authenticated_agent_attempt',
                            payload={'phase': 'propose', 'reason': str(exc)[:200]})
            except (FirewallError, ValueError):
                pass
            raise

    def _propose_impl(self, *, auth: tuple[str, str, str], request: PurchaseRequest) -> dict:
        actor = self._actor(auth, 'agent')
        if not isinstance(request, PurchaseRequest):
            raise FirewallError('invalid_purchase_request')
        with self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            existing = db.execute('SELECT * FROM local_operations WHERE tenant=? AND operation_id=?',
                                  (actor.tenant, request.operation_id)).fetchone()
            if existing:
                if existing['request_json'] != canonical(request.model_dump(mode='json')).decode() or existing['agent'] != actor.subject:
                    raise FirewallError('operation_id_content_conflict')
                stored = parse_operation(existing['operation_json'])
                self.events.append(db, event_type='operation_retry', tenant=actor.tenant,
                    principal=actor.principal, agent=actor.subject,
                    contract_id=stored.contract_id, revision=stored.contract_revision,
                    operation_id=request.operation_id, payload={'kind': 'identical_retry'})
                return self._operation_view(existing)
            contract = self._contract(db, tenant=actor.tenant, contract_id=request.contract_id,
                                      revision=request.revision)
            if (contract.principal_id, contract.agent_id) != (actor.principal, actor.subject):
                raise FirewallError('contract_identity_mismatch')
            self._approval(db, kind='contract', tenant=actor.tenant, principal=actor.principal,
                           agent=actor.subject, contract_id=request.contract_id,
                           revision=request.revision, contract_digest=contract.digest())
            beneficiary, currency, lines, quote_revision, total = self.catalog.resolve(
                db, tenant=actor.tenant, request=request)
            is_v2 = isinstance(contract, IntentContractV2)
            if is_v2:
                lines = tuple(line.model_copy(update={'quantity_unit': 'each'}) for line in lines)
            operation = CanonicalOperation(
                schema_version='razor-local-operation-v2' if is_v2 else 'razor-local-operation-v1',
                contract_schema_version='razor-intent-v2' if is_v2 else None,
                operation_id=request.operation_id,
                tenant_id=actor.tenant, principal_id=actor.principal, agent_id=actor.subject,
                audience=contract.audience, contract_id=contract.contract_id,
                contract_revision=contract.revision, contract_digest=contract.digest(),
                action=request.action, merchant_id=request.merchant_id, beneficiary_id=beneficiary,
                currency=currency, lines=lines, fee_minor=0, tax_minor=0, total_minor=total,
                quote_revision=quote_revision, purpose=contract.objective,
                expires_at=min(_now(self.clock)+timedelta(minutes=15), contract.expires_at))
            self._require_scope(operation)
            self.evidence.capture(db, operation)
            db.execute('''INSERT INTO local_operations VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                       (actor.tenant, request.operation_id, actor.principal, actor.subject,
                        operation.digest(), operation.encoded().decode(),
                        canonical(request.model_dump(mode='json')).decode(), 'PROPOSED', None,
                        None, None, None, None, _now(self.clock).isoformat()))
            self.events.append(db, event_type='operation_proposed', tenant=actor.tenant,
                principal=actor.principal, agent=actor.subject, contract_id=operation.contract_id,
                revision=operation.contract_revision, operation_id=request.operation_id,
                payload={'amount_minor': operation.total_minor, 'currency': operation.currency,
                         'merchant': operation.merchant_id,
                         'products': [{'merchant': operation.merchant_id, 'sku': line.sku,
                                       'unit': line.quantity_unit or 'each', 'quantity': line.quantity}
                                      for line in operation.lines],
                         'catalog_source': 'server_local_catalog'})
            return self._operation_view(db.execute('SELECT * FROM local_operations WHERE tenant=? AND operation_id=?',
                                                   (actor.tenant, request.operation_id)).fetchone())

    @staticmethod
    def _operation_view(row) -> dict:
        return {'operation_id': row['operation_id'], 'operation_digest': row['digest'],
                'state': row['state'], 'reason': row['reason'],
                'approval_id': row['approval_id'], 'reservation_id': row['reservation_id'],
                'permit_id': row['permit_id'], 'actual_external_execution_authorized': False}

    def _load_operation(self, db, actor: _Identity, operation_id: str):
        row = db.execute('SELECT * FROM local_operations WHERE tenant=? AND operation_id=?',
                         (actor.tenant, operation_id)).fetchone()
        if row is None or (row['principal'], row['agent']) != (actor.principal, actor.subject):
            raise FirewallError('operation_access_denied')
        operation = parse_operation(row['operation_json'])
        if operation.digest() != row['digest']:
            raise FirewallError('stored_operation_digest_mismatch')
        return row, operation

    def request_transaction_approval(self, *, auth: tuple[str, str, str], operation_id: str) -> str:
        actor = self._actor(auth, 'agent')
        with self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            row, operation = self._load_operation(db, actor, operation_id)
            if row['state'] != 'PROPOSED' or row['approval_id'] is not None:
                raise FirewallError('transaction_approval_already_requested')
            self._approval(db, kind='contract', tenant=actor.tenant, principal=actor.principal,
                           agent=actor.subject, contract_id=operation.contract_id,
                           revision=operation.contract_revision, contract_digest=operation.contract_digest)
            now = _now(self.clock)
            approval_id = uuid.uuid4().hex
            db.execute('INSERT INTO local_approvals VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                       (approval_id, uuid.uuid4().hex, 'transaction', actor.tenant, actor.principal,
                        actor.subject, operation.contract_id, operation.contract_revision,
                        operation.contract_digest, operation.digest(), 'pending', now.isoformat(),
                        operation.expires_at.isoformat(), None))
            self.evidence.bind(db, operation, 'approval', approval_id)
            db.execute('UPDATE local_operations SET approval_id=? WHERE tenant=? AND operation_id=?',
                       (approval_id, actor.tenant, operation_id))
            self.events.append(db, event_type='approval_requested', tenant=actor.tenant,
                principal=actor.principal, agent=actor.subject, contract_id=operation.contract_id,
                revision=operation.contract_revision, operation_id=operation_id,
                payload={'kind': 'transaction'})
            return approval_id

    def propose_invoice(self, *, auth, request):
        try:
            return self.banking.propose(auth, request)
        except (FirewallError, LedgerError) as exc:
            actor=self._actor(auth,'agent')
            with self._db() as db:
                db.execute('INSERT INTO native_rejections(tenant,principal,agent,operation_id,contract_id,obligation_id,reason,recorded_at) VALUES (?,?,?,?,?,?,?,?)',
                    (actor.tenant,actor.principal,actor.subject,request.operation_id,request.contract_id,
                     request.obligation_id,str(exc),_now(self.clock).isoformat()))
            raise

    def _action(self, operation: CanonicalOperation) -> ProposedAction:
        if isinstance(operation, NativeOperation): return self.banking.action(operation)
        common = dict(contract_id=operation.contract_id, revision=operation.contract_revision,
            tenant_id=operation.tenant_id, principal_id=operation.principal_id,
            agent_id=operation.agent_id, audience=operation.audience, action=operation.action,
            currency=operation.currency, amount_minor=operation.total_minor,
            merchant_id=operation.merchant_id, beneficiary_id=operation.beneficiary_id,
            categories=tuple(sorted({line.category for line in operation.lines})))
        if operation.schema_version == 'razor-local-operation-v2':
            return ProposedActionV2(**common, items=tuple(ProposedItem(
                product=ProductIdentity(merchant_id=operation.merchant_id, sku=line.sku),
                category=line.category, quantity=line.quantity, unit=line.quantity_unit,
                unit_price_minor=line.unit_price_minor) for line in operation.lines))
        return ProposedAction(**common)

    def _require_scope(self, operation: CanonicalOperation) -> dict:
        evidence = self.registry.verify_action(self._action(operation), at=_now(self.clock))
        if not evidence['authorization_verified'] or evidence['contract_digest'] != operation.contract_digest:
            raise FirewallError('authorization_restrictive')
        return evidence

    def _risk(self, operation: CanonicalOperation) -> dict:
        if isinstance(operation, NativeOperation):
            return {'disposition':'not_applied_native_advisory_only', 'source':'native_deterministic_kernel',
                    'reason':'Purchase models and unvalidated AI cannot authorize or block native banking operations.'}
        if self.risk_evaluator is None:
            raise FirewallError('risk_source_unavailable')
        try:
            layer2, layer3 = self.risk_evaluator(operation)
            decision = decide({'verdict': 'pass', 'failed_checks': []}, layer2, layer3)
        except Exception as exc:
            raise FirewallError('risk_source_unavailable') from exc
        if decision.analytical_disposition != 'approved':
            raise FirewallError('risk_disposition_' + decision.analytical_disposition.replace(' ', '_'))
        return {'disposition': decision.analytical_disposition,
                'reason': decision.reason, 'source': 'trusted_local_fixture'}

    def _require_current_quote(self, db, row, operation: CanonicalOperation) -> None:
        if isinstance(operation, NativeOperation):
            self.banking.verify(db, operation)
            return
        request = PurchaseRequest.model_validate_json(row['request_json'])
        beneficiary, currency, lines, revision, total = self.catalog.resolve(
            db, tenant=operation.tenant_id, request=request)
        if operation.schema_version == 'razor-local-operation-v2':
            lines = tuple(line.model_copy(update={'quantity_unit': 'each'}) for line in lines)
        if ((beneficiary, currency, lines, revision, total)
                != (operation.beneficiary_id, operation.currency, operation.lines,
                    operation.quote_revision, operation.total_minor)):
            raise FirewallError('authoritative_quote_changed')

    def _record_denial(self, *, auth: tuple[str, str, str], operation_id: str,
                       phase: str, reason: str) -> None:
        try:
            actor = self._actor(auth, 'agent')
        except FirewallError:
            return
        with self._db() as db:
            row = db.execute('SELECT 1 FROM local_operations WHERE tenant=? AND operation_id=? AND agent=?',
                             (actor.tenant, operation_id, actor.subject)).fetchone()
            if row:
                db.execute('INSERT INTO local_operation_attempts(tenant,operation_id,phase,reason,recorded_at) VALUES (?,?,?,?,?)',
                           (actor.tenant, operation_id, phase, reason, _now(self.clock).isoformat()))
                db.execute('UPDATE local_operations SET reason=? WHERE tenant=? AND operation_id=?',
                           (reason, actor.tenant, operation_id))
                stored = parse_operation(db.execute(
                    'SELECT operation_json FROM local_operations WHERE tenant=? AND operation_id=?',
                    (actor.tenant, operation_id)).fetchone()[0])
                self.events.append(db, event_type='policy_denied', tenant=actor.tenant,
                    principal=actor.principal, agent=actor.subject,
                    contract_id=stored.contract_id, revision=stored.contract_revision,
                    operation_id=operation_id, payload={'phase': phase, 'reason': reason[:200]})

    def prepare(self, *, auth: tuple[str, str, str], operation_id: str) -> dict:
        try:
            return self._prepare_impl(auth=auth, operation_id=operation_id)
        except (FirewallError, LedgerError) as exc:
            self._record_denial(auth=auth, operation_id=operation_id, phase='prepare', reason=str(exc))
            raise

    def _prepare_impl(self, *, auth: tuple[str, str, str], operation_id: str) -> dict:
        actor = self._actor(auth, 'agent')
        with self._db() as db:
            row, operation = self._load_operation(db, actor, operation_id)
        risk = self._risk(operation)  # No lock across purchase analysis.
        with self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            row, operation = self._load_operation(db, actor, operation_id)
            if row['state'] == 'PREPARED':
                return self._operation_view(row)
            if row['state'] != 'PROPOSED' or row['approval_id'] is None:
                raise FirewallError('approval_or_operation_state_invalid')
            if _now(self.clock) >= operation.expires_at:
                raise FirewallError('operation_expired')
            contract = self._contract(db, tenant=actor.tenant, contract_id=operation.contract_id,
                                      revision=operation.contract_revision)
            if contract.digest() != operation.contract_digest:
                raise FirewallError('contract_digest_changed')
            self._require_scope(operation)
            self._approval(db, kind='contract', tenant=actor.tenant, principal=actor.principal,
                agent=actor.subject, contract_id=operation.contract_id,
                revision=operation.contract_revision, contract_digest=operation.contract_digest)
            approval = self._approval(db, kind='transaction', tenant=actor.tenant,
                principal=actor.principal, agent=actor.subject, contract_id=operation.contract_id,
                revision=operation.contract_revision, contract_digest=operation.contract_digest,
                operation_digest=operation.digest())
            if approval['approval_id'] != row['approval_id']:
                raise FirewallError('transaction_approval_mismatch')
            self._require_current_quote(db, row, operation)
            self.evidence.verify(db, operation, 'approval', row['approval_id'])
            reservation = self.ledger.reserve_in_transaction(db, self._action(operation),
                operation_id=operation.operation_id, canonical_operation_digest=operation.digest())
            if reservation['state'] != 'RESERVED' or reservation['transaction_digest'] != operation.digest():
                raise FirewallError('reservation_unavailable')
            if row['reservation_id'] not in (None, reservation['reservation_id']):
                raise FirewallError('reservation_conflict')
            if isinstance(operation, NativeOperation): self.banking.allocate(db, operation, reservation)
            self.evidence.bind(db, operation, 'reservation', reservation['reservation_id'])
            db.execute("UPDATE local_operations SET state='PREPARED', reservation_id=?, risk_json=?, reason=NULL WHERE tenant=? AND operation_id=?",
                       (reservation['reservation_id'], json.dumps(risk, sort_keys=True), actor.tenant, operation_id))
            return self._operation_view(db.execute('SELECT * FROM local_operations WHERE tenant=? AND operation_id=?',
                (actor.tenant, operation_id)).fetchone())

    @staticmethod
    def _provider_ref(tenant: str, operation_id: str) -> str:
        return 'sim-' + hashlib.sha256(f'{tenant}\x00{operation_id}'.encode()).hexdigest()[:32]

    def execute(self, *, auth: tuple[str, str, str], operation_id: str) -> dict:
        try:
            return self._execute_impl(auth=auth, operation_id=operation_id)
        except (FirewallError, LedgerError) as exc:
            self._record_denial(auth=auth, operation_id=operation_id, phase='execute', reason=str(exc))
            raise

    def _execute_impl(self, *, auth: tuple[str, str, str], operation_id: str) -> dict:
        actor = self._actor(auth, 'agent')
        with self._db() as db:
            row, operation = self._load_operation(db, actor, operation_id)
            if row['state'] != 'PREPARED':
                if row['state'] in ('DISPATCH_PENDING', 'COMMITTED', 'FAILED', 'OUTCOME_UNKNOWN'):
                    return self.inspect(auth=auth, operation_id=operation_id)
                raise FirewallError('reservation_missing_or_operation_invalid')
        self._risk(operation)  # No database lock across analytical evaluation.
        with self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            row, operation = self._load_operation(db, actor, operation_id)
            if row['state'] != 'PREPARED':
                return self._operation_view(row)  # Another executor won; never invoke again.
            if _now(self.clock) >= operation.expires_at:
                raise FirewallError('operation_expired')
            contract = self._contract(db, tenant=actor.tenant, contract_id=operation.contract_id,
                                      revision=operation.contract_revision)
            if contract.digest() != operation.contract_digest:
                raise FirewallError('contract_digest_changed')
            self._require_scope(operation)
            self._require_current_quote(db, row, operation)
            self.evidence.verify(db, operation, 'approval', row['approval_id'])
            self._approval(db, kind='contract', tenant=actor.tenant, principal=actor.principal,
                           agent=actor.subject, contract_id=operation.contract_id,
                           revision=operation.contract_revision, contract_digest=operation.contract_digest)
            approval = self._approval(db, kind='transaction', tenant=actor.tenant,
                principal=actor.principal, agent=actor.subject, contract_id=operation.contract_id,
                revision=operation.contract_revision, contract_digest=operation.contract_digest,
                operation_digest=operation.digest())
            if approval['approval_id'] != row['approval_id']:
                raise FirewallError('transaction_approval_mismatch')
            reservation = db.execute('SELECT * FROM financial_reservations WHERE tenant=? AND reservation_id=?',
                                     (actor.tenant, row['reservation_id'])).fetchone()
            if (reservation is None or reservation['state'] != 'RESERVED'
                or reservation['transaction_digest'] != operation.digest()
                or reservation['operation_id'] != operation.operation_id
                or reservation['amount'] != operation.total_minor
                or reservation['authorization_digest'] != operation.contract_digest
                or _now(self.clock) >= datetime.fromisoformat(reservation['expires_at'])):
                raise FirewallError('reservation_invalid_or_expired')
            self.evidence.verify(db, operation, 'reservation', reservation['reservation_id'])
            # Local linearization point: consume approval/permit and retain exposure
            # before any possible provider invocation. SQLite writer lock excludes
            # concurrent revoke, revision, release and duplicate execute.
            permit_id = uuid.uuid4().hex
            now = _now(self.clock)
            if now >= min(operation.expires_at, contract.expires_at,
                    datetime.fromisoformat(approval['expires_at']),datetime.fromisoformat(reservation['expires_at'])):
                raise FirewallError('dispatch_authority_expired')
            snapshot_row=db.execute('SELECT document FROM evidence_snapshots WHERE tenant=? AND operation_id=?',
                (actor.tenant,operation_id)).fetchone()
            if snapshot_row:
                source_rows=json.loads(snapshot_row['document'])['sources']
                if any(now>=datetime.fromisoformat(json.loads(source['document'])['valid_until']) for source in source_rows):
                    raise FirewallError('dispatch_evidence_expired')
            db.execute("UPDATE local_approvals SET state='consumed', decided_at=? WHERE approval_id=?",
                       (now.isoformat(), approval['approval_id']))
            db.execute('INSERT INTO local_permits VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                       (permit_id, actor.tenant, operation_id, operation.digest(),
                        operation.contract_digest, actor.principal, actor.subject,
                        reservation['reservation_id'], approval['approval_id'],
                        'local_simulated_payment', uuid.uuid4().hex,
                        now.isoformat(), operation.expires_at.isoformat(), now.isoformat()))
            self.evidence.bind(db, operation, 'permit', permit_id)
            if isinstance(operation, NativeOperation) and self.integration is not None:
                self.integration.prepare_dispatch(db, operation, approval_id=approval['approval_id'],
                    reservation_id=reservation['reservation_id'], permit_id=permit_id)
            self.ledger.transition_in_transaction(db, tenant=actor.tenant,
                reservation_id=reservation['reservation_id'], target='DISPATCH_PENDING')
            db.execute("UPDATE local_operations SET state='DISPATCH_PENDING', permit_id=?, reason=NULL WHERE tenant=? AND operation_id=?",
                       (permit_id, actor.tenant, operation_id))
        if isinstance(operation, NativeOperation) and self.integration is not None:
            try:
                self.integration.invoke(capability=self.__integration_capability,tenant=actor.tenant,operation_id=operation_id)
            except Exception:
                # Journal/permit commit may precede any known receipt. Retain exposure.
                return self.inspect(auth=auth,operation_id=operation_id)
            self._reconcile_local(tenant=actor.tenant,operation_id=operation_id)
            return self.inspect(auth=auth,operation_id=operation_id)
        provider_ref = self._provider_ref(actor.tenant, operation_id)
        native_payload = {}
        if isinstance(operation, NativeOperation):
            with self._db() as db:
                binding = db.execute("SELECT digest FROM evidence_bindings WHERE tenant=? AND operation_id=? AND stage='permit'",
                    (actor.tenant,operation_id)).fetchone()
            native_payload = {'financial_operation':operation.model_dump(mode='json'), 'evidence_digest':binding['digest']}
        try:
            self.provider.invoke(capability=self.__provider_capability, tenant=actor.tenant,
                provider_ref=provider_ref, operation_digest=operation.digest(),
                amount=operation.total_minor, currency=operation.currency, **native_payload)
        except Exception:
            # A provider result may have persisted before failure. Never retry blindly.
            return self.inspect(auth=auth, operation_id=operation_id)
        self._reconcile_local(tenant=actor.tenant, operation_id=operation_id)
        return self.inspect(auth=auth, operation_id=operation_id)

    def _reconcile_local(self, *, tenant: str, operation_id: str) -> None:
        if self.integration is not None and self.integration.status(tenant,operation_id) is not None:
            self.integration.reconcile(tenant,operation_id)
            return
        provider_ref = self._provider_ref(tenant, operation_id)
        snapshot = self.provider.snapshot(tenant=tenant, provider_ref=provider_ref)
        if snapshot is None:
            return  # Possible dispatch: exposure stays uncertain.
        with self._db() as db:
            row = db.execute('SELECT * FROM local_operations WHERE tenant=? AND operation_id=?',
                             (tenant, operation_id)).fetchone()
            if row is None or row['state'] not in ('DISPATCH_PENDING', 'OUTCOME_UNKNOWN'):
                return
            operation = parse_operation(row['operation_json'])
            if (snapshot['operation_digest'], snapshot['amount'], snapshot['currency']) != (
                    operation.digest(), operation.total_minor, operation.currency):
                raise FirewallError('provider_snapshot_mismatch')
            reservation_id = row['reservation_id']
        reservation = self.ledger.reservation(tenant=tenant, reservation_id=reservation_id)
        if reservation['state'] == 'DISPATCH_PENDING':
            self.ledger.transition(tenant=tenant, reservation_id=reservation_id,
                                   target='DISPATCHED', provider_ref=provider_ref)
        outcome = snapshot['outcome']
        if outcome not in ('success', 'failure', 'unknown'):
            raise FirewallError('provider_outcome_invalid')
        self.ledger.reconcile_simulated(tenant=tenant, reservation_id=reservation_id,
            event_id=provider_ref + ':' + outcome, provider_ref=provider_ref,
            transaction_digest=operation.digest(), amount_minor=operation.total_minor,
            currency=operation.currency, outcome=outcome)
        state = {'success': 'COMMITTED', 'failure': 'FAILED', 'unknown': 'OUTCOME_UNKNOWN'}[outcome]
        with self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute("UPDATE local_operations SET state=? WHERE tenant=? AND operation_id=? AND state IN ('DISPATCH_PENDING','OUTCOME_UNKNOWN')",
                       (state, tenant, operation_id))

    @property
    def investigations(self):
        if not hasattr(self, '_investigations'):
            from layer4_evidence.investigation import Investigations
            self._investigations = Investigations(self)
        return self._investigations

    def recover_undispatched(self, *, auth, limit=100, cancel_operation_id=None, after_operation_id=None):
        from .recovery import recover_undispatched
        return recover_undispatched(self, auth=auth, limit=limit, cancel_operation_id=cancel_operation_id, after_operation_id=after_operation_id)

    def recover_local(self) -> int:
        """Trusted local process recovery. Query provider state; never resend a write."""
        with self._db() as db:
            rows = db.execute("SELECT tenant,operation_id FROM local_operations WHERE state IN ('DISPATCH_PENDING','OUTCOME_UNKNOWN')").fetchall()
        for row in rows:
            self._reconcile_local(tenant=row['tenant'], operation_id=row['operation_id'])
        return len(rows)

    def inspect(self, *, auth: tuple[str, str, str], operation_id: str) -> dict:
        actor = self._actor(auth, 'agent')
        with self._db() as db:
            row, operation = self._load_operation(db, actor, operation_id)
            if isinstance(operation, NativeOperation):
                return self.banking.inspect(db, row, operation, auth)
        actor = self._actor(auth, 'agent')
        with self._db() as db:
            row, operation = self._load_operation(db, actor, operation_id)
            approval = db.execute('SELECT state FROM local_approvals WHERE approval_id=?',
                                  (row['approval_id'],)).fetchone() if row['approval_id'] else None
            permit = db.execute('SELECT permit_id,consumed_at FROM local_permits WHERE permit_id=?',
                                (row['permit_id'],)).fetchone() if row['permit_id'] else None
        reservation = self.ledger.reservation(tenant=actor.tenant, reservation_id=row['reservation_id']) if row['reservation_id'] else None
        provider_ref = self._provider_ref(actor.tenant, operation_id)
        provider = self.provider.snapshot(tenant=actor.tenant, provider_ref=provider_ref)
        account = self.ledger.account(tenant=actor.tenant, contract_id=operation.contract_id)
        risk = json.loads(row['risk_json']) if row['risk_json'] else None
        return {**self._operation_view(row), 'tenant_id': actor.tenant,
            'principal_id': actor.principal, 'agent_id': actor.subject,
            'contract_id': operation.contract_id, 'contract_revision': operation.contract_revision,
            'contract_schema_version': operation.contract_schema_version or 'razor-intent-v1',
            'contract_digest': operation.contract_digest, 'transaction_source': 'server_local_catalog',
            'quote_revision': operation.quote_revision, 'trusted_fact_classification': 'local_fixture_only',
            'resolved_transaction': {'merchant_id': operation.merchant_id,
                'beneficiary_id': operation.beneficiary_id,
                'lines': [line.model_dump(mode='json') for line in operation.lines],
                'fee_minor': operation.fee_minor, 'tax_minor': operation.tax_minor,
                'total_minor': operation.total_minor, 'currency': operation.currency,
                'expires_at': operation.expires_at.isoformat()},
            'amount_minor': operation.total_minor, 'currency': operation.currency,
            'approval_state': approval['state'] if approval else None,
            'analytical_risk_disposition': risk['disposition'] if risk else 'not_evaluated_or_unavailable',
            'authorization_verified_at_reservation': bool(
                reservation and reservation['authorization_digest'] == operation.contract_digest),
            'reservation_state': reservation['state'] if reservation else None,
            'reconciliation_state': reservation['state'] if reservation else None,
            'permit_consumed': bool(permit), 'provider_reference': provider_ref if provider else None,
            'simulated_provider_invoked': provider is not None,
            'provider_attempt_possible': row['state'] in ('DISPATCH_PENDING', 'OUTCOME_UNKNOWN', 'COMMITTED', 'FAILED'),
            'simulated_execution_prevented': bool(row['reason'] and provider is None),
            'simulated_provider_outcome': provider['outcome'] if provider else None,
            'simulated_execution_permitted': bool(permit),
            'simulated_provider_invocation_count': provider['invocation_count'] if provider else 0,
            'financial_account': account,
            'quantity_account': self.ledger.quantity_account(tenant=actor.tenant, contract_id=operation.contract_id),
            'actual_external_execution_authorized': False,
            'payment_prevention_scope': 'controlled_local_simulator_only',
            'observed_at': _now(self.clock).isoformat()}

    def inspect_approval(self, *, auth: tuple[str, str, str], approval_id: str) -> dict:
        actor = self._actor(auth, 'principal')
        with self._db() as db:
            row = db.execute('SELECT * FROM local_approvals WHERE approval_id=?', (approval_id,)).fetchone()
            operation = db.execute('SELECT operation_json FROM local_operations WHERE tenant=? AND digest=?',
                                   (actor.tenant, row['operation_digest'])).fetchone() if row and row['operation_digest'] else None
        if row is None or (row['tenant'], row['principal']) != (actor.tenant, actor.subject):
            raise FirewallError('approval_access_denied')
        result = {'approval_id': approval_id, 'challenge_id': row['challenge_id'],
                'kind': row['kind'], 'state': row['state'],
                'tenant_id': row['tenant'], 'principal_id': row['principal'],
                'agent_id': row['agent'], 'contract_id': row['contract_id'],
                'revision': row['revision'], 'contract_digest': row['contract_digest'],
                'operation_digest': row['operation_digest'],
                'expires_at': row['expires_at'], 'execution_authorized': False}
        if operation:
            canonical_operation = parse_operation(operation['operation_json'])
            if isinstance(canonical_operation, NativeOperation):
                result['transaction_summary'] = canonical_operation.model_dump(mode='json')
                result['financial_evidence'] = self.evidence.export(auth=auth, operation_id=canonical_operation.operation_id)
                return result
            result['transaction_summary'] = {
                'merchant_id': canonical_operation.merchant_id,
                'beneficiary_id': canonical_operation.beneficiary_id,
                'lines': [line.model_dump(mode='json') for line in canonical_operation.lines],
                'total_minor': canonical_operation.total_minor,
                'currency': canonical_operation.currency,
                'expires_at': canonical_operation.expires_at.isoformat(),
                'quote_revision': canonical_operation.quote_revision}
        elif row['kind'] == 'contract':
            found = self.registry.lookup(tenant=actor.tenant, contract_id=row['contract_id'],
                                         revision=row['revision'])
            if found and found[0].contract.digest() == row['contract_digest']:
                contract = found[0].contract
                from authorization.banking import BankingContract
                if isinstance(contract, BankingContract):
                    result['contract_summary'] = contract.model_dump(mode='json')
                    return result
                result['contract_summary'] = {
                    'schema_version': contract.schema_version,
                    'objective': contract.objective, 'currency': contract.currency,
                    'max_amount_minor': contract.max_amount_minor,
                    'max_cumulative_minor': contract.max_cumulative_minor,
                    'allowed_merchants': contract.allowed_merchants,
                    'allowed_beneficiaries': contract.allowed_beneficiaries,
                    'allowed_categories': contract.allowed_categories,
                    'expires_at': contract.expires_at.isoformat()}
                if isinstance(contract, IntentContractV2):
                    result['contract_summary'].update(
                        allowed_products=[x.model_dump() for x in contract.allowed_products],
                        prohibited_products=[x.model_dump() for x in contract.prohibited_products],
                        product_limits=[x.model_dump() for x in contract.product_limits],
                        substitutions=[x.model_dump() for x in contract.substitutions],
                        descriptive_exclusions_not_enforced=contract.exclusions,
                        descriptive_preferences_not_enforced=contract.soft_preferences)
        if operation:
            result['financial_evidence'] = self.evidence.export(auth=auth, operation_id=canonical_operation.operation_id)
        return result

    def inspect_approval_for_agent(self, *, auth: tuple[str, str, str], approval_id: str) -> dict:
        actor = self._actor(auth, 'agent')
        with self._db() as db:
            row = db.execute('SELECT * FROM local_approvals WHERE approval_id=?', (approval_id,)).fetchone()
        if row is None or (row['tenant'], row['agent'], row['principal']) != (
                actor.tenant, actor.subject, actor.principal):
            raise FirewallError('approval_access_denied')
        return {'approval_id': approval_id, 'kind': row['kind'], 'state': row['state'],
                'operation_digest': row['operation_digest'], 'expires_at': row['expires_at'],
                'execution_authorized': False}

    def inspect_budget_for_agent(self, *, auth: tuple[str, str, str], contract_id: str) -> dict:
        actor = self._actor(auth, 'agent')
        with self._db() as db:
            head = db.execute('SELECT revision FROM contract_heads WHERE tenant=? AND contract_id=?',
                              (actor.tenant, contract_id)).fetchone()
        found = (self.registry.lookup(tenant=actor.tenant, contract_id=contract_id,
                                      revision=head['revision']) if head else None)
        if found is None or (found[0].contract.agent_id, found[0].contract.principal_id) != (
                actor.subject, actor.principal):
            raise FirewallError('contract_access_denied')
        return {'account': self.ledger.account(tenant=actor.tenant, contract_id=contract_id),
                'actual_external_execution_authorized': False}
