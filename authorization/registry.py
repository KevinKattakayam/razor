"""Single-instance SQLite trust roots, immutable contracts and lifecycle state."""
from __future__ import annotations

from .banking import BankingContract, BankingAction, verify_banking

import json
import hashlib
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from pydantic import ValidationError

from .contracts import (IntentContract, IntentContractV2, ProposedAction, ProposedActionV2,
                        SignedContract, canonical, parse_json_strict, utc)
from behaviour.events import EventJournal


class AuthorizationRegistry:
    def __init__(self, path: str | Path, *, clock: Callable[[], datetime] | None = None):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        with self._db() as db:
            db.execute('''CREATE TABLE IF NOT EXISTS issuer_keys (
                tenant TEXT NOT NULL, issuer TEXT NOT NULL, key_id TEXT NOT NULL,
                public_key BLOB NOT NULL, algorithm TEXT NOT NULL CHECK(algorithm='Ed25519'),
                active INTEGER NOT NULL, revoked INTEGER NOT NULL,
                valid_from TEXT NOT NULL, valid_until TEXT NOT NULL,
                PRIMARY KEY(tenant,issuer,key_id))''')
            db.execute('''CREATE TABLE IF NOT EXISTS contracts (
                tenant TEXT NOT NULL, contract_id TEXT NOT NULL, revision INTEGER NOT NULL,
                digest TEXT NOT NULL, envelope_json TEXT NOT NULL, state TEXT NOT NULL,
                PRIMARY KEY(tenant,contract_id,revision))''')
            db.execute('''CREATE TABLE IF NOT EXISTS contract_heads (
                tenant TEXT NOT NULL, contract_id TEXT NOT NULL, revision INTEGER NOT NULL,
                PRIMARY KEY(tenant,contract_id))''')
        self.events = EventJournal(self.path, clock=lambda: self.clock())

    def _db(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.execute('PRAGMA foreign_keys=ON')
        return db

    def provision_key(self, *, tenant: str, issuer: str, key_id: str, public_key: bytes,
                      valid_from: datetime, valid_until: datetime) -> None:
        """Trusted local provisioning only. Never expose this through the transaction API."""
        start, end = utc(valid_from), utc(valid_until)
        if not all(isinstance(v, str) and 0 < len(v) <= 128 for v in (tenant, issuer, key_id)) or end <= start:
            raise ValueError('invalid key scope or validity')
        Ed25519PublicKey.from_public_bytes(public_key)
        with self._db() as db:
            db.execute('INSERT INTO issuer_keys VALUES (?,?,?,?,?,?,?, ?,?)',
                       (tenant, issuer, key_id, public_key, 'Ed25519', 1, 0, start.isoformat(), end.isoformat()))

    def set_key_state(self, *, tenant: str, issuer: str, key_id: str, active: bool | None = None,
                      revoke: bool = False) -> None:
        with self._db() as db:
            row = db.execute('SELECT revoked FROM issuer_keys WHERE tenant=? AND issuer=? AND key_id=?',
                             (tenant, issuer, key_id)).fetchone()
            if row is None or (row[0] and active):
                raise ValueError('unknown or revoked key')
            if revoke:
                db.execute('UPDATE issuer_keys SET revoked=1, active=0 WHERE tenant=? AND issuer=? AND key_id=?',
                           (tenant, issuer, key_id))
            elif active is not None:
                db.execute('UPDATE issuer_keys SET active=? WHERE tenant=? AND issuer=? AND key_id=?',
                           (int(active), tenant, issuer, key_id))

    def verify_signature(self, signed: SignedContract, *, at: datetime | None = None) -> str:
        contract = signed.contract
        now = utc(at or self.clock())
        with self._db() as db:
            row = db.execute('''SELECT public_key, active, revoked, valid_from, valid_until
                                FROM issuer_keys WHERE tenant=? AND issuer=? AND key_id=?''',
                             (contract.tenant_id, contract.issuer_id, contract.key_id)).fetchone()
        if row is None or not row[1] or row[2]:
            raise ValueError('untrusted or ineligible issuer key')
        if not datetime.fromisoformat(row[3]) <= now < datetime.fromisoformat(row[4]):
            raise ValueError('issuer key outside validity period')
        try:
            Ed25519PublicKey.from_public_bytes(row[0]).verify(signed.signature_bytes(), contract.signed_bytes())
        except (InvalidSignature, ValueError) as exc:
            raise ValueError('invalid contract signature') from exc
        return contract.digest()

    def register(self, signed: SignedContract, *, at: datetime | None = None) -> str:
        """Internal registration requires prior local key provisioning and a valid signature."""
        # Revalidate even if an in-process caller constructed a Pydantic model via model_copy.
        signed = SignedContract.from_json(canonical(signed.model_dump(mode='json')))
        digest = self.verify_signature(signed, at=at)
        c = signed.contract
        envelope = canonical(signed.model_dump(mode='json')).decode()
        with self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            existing = db.execute('SELECT digest,envelope_json FROM contracts WHERE tenant=? AND contract_id=? AND revision=?',
                                  (c.tenant_id, c.contract_id, c.revision)).fetchone()
            if existing:
                if existing != (digest, envelope):
                    raise ValueError('contract revision conflicts with registered content')
                return digest
            head = db.execute('SELECT revision FROM contract_heads WHERE tenant=? AND contract_id=?',
                              (c.tenant_id, c.contract_id)).fetchone()
            if head and c.revision != head[0] + 1:
                raise ValueError('stale or skipped contract revision')
            if not head and c.revision != 1:
                raise ValueError('first contract revision must be one')
            if head:
                old_kind = SignedContract.from_json(db.execute('SELECT envelope_json FROM contracts WHERE tenant=? AND contract_id=? AND revision=?',
                    (c.tenant_id,c.contract_id,head[0])).fetchone()[0]).contract
                if isinstance(old_kind,BankingContract) != isinstance(c,BankingContract):
                    raise ValueError('banking_contract_family_version_change_denied')
            if head and isinstance(c, IntentContractV2):
                old = db.execute('SELECT envelope_json FROM contracts WHERE tenant=? AND contract_id=? AND revision=?',
                                 (c.tenant_id, c.contract_id, head[0])).fetchone()
                if old and not isinstance(SignedContract.from_json(old[0]).contract, IntentContractV2):
                    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='financial_reservations'").fetchone():
                        if db.execute('SELECT 1 FROM financial_reservations WHERE tenant=? AND contract_id=? LIMIT 1',
                                      (c.tenant_id, c.contract_id)).fetchone():
                            raise ValueError('v1_quantity_history_requires_reconstruction')
            # Once a Phase 3 budget exists, a signed revision changes its ceiling
            # in this same writer transaction. Obligations are never reset.
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='budget_accounts'").fetchone():
                account = db.execute('SELECT account_id,principal,currency,revision,ceiling FROM budget_accounts WHERE tenant=? AND contract_id=?',
                                     (c.tenant_id, c.contract_id)).fetchone()
                if account:
                    if account[1] != c.principal_id or account[2] != c.currency or account[3] >= c.revision:
                        raise ValueError('budget family identity or revision conflict')
                    db.execute('UPDATE budget_accounts SET revision=?, ceiling=?, version=version+1 WHERE tenant=? AND contract_id=?',
                               (c.revision, c.max_cumulative_minor, c.tenant_id, c.contract_id))
                    detail = hashlib.sha256(canonical({'revision': c.revision, 'ceiling': c.max_cumulative_minor,
                                                       'prior_ceiling': account[4]})).hexdigest()
                    db.execute('''INSERT INTO financial_history
                                  (account_id,reservation_id,event_type,before_state,after_state,recorded_at,detail_digest)
                                  VALUES (?,NULL,'revision',NULL,NULL,?,?)''',
                               (account[0], utc(self.clock()).isoformat(), detail))
            if head:
                db.execute("UPDATE contracts SET state='superseded' WHERE tenant=? AND contract_id=? AND revision=? AND state!='revoked'",
                           (c.tenant_id, c.contract_id, head[0]))
                db.execute('UPDATE contract_heads SET revision=? WHERE tenant=? AND contract_id=?',
                           (c.revision, c.tenant_id, c.contract_id))
            else:
                db.execute('INSERT INTO contract_heads VALUES (?,?,?)', (c.tenant_id, c.contract_id, c.revision))
            db.execute('INSERT INTO contracts VALUES (?,?,?,?,?,?)',
                       (c.tenant_id, c.contract_id, c.revision, digest, envelope, 'active'))
            self.events.append(db, event_type='contract_registered', tenant=c.tenant_id,
                principal=c.principal_id, agent=c.agent_id, contract_id=c.contract_id,
                revision=c.revision, source_class='server_observed_local',
                payload={'schema_version': c.schema_version, 'currency': c.currency,
                         'ceiling_minor': c.max_cumulative_minor,
                         'quantity_limits': ([{'merchant': x.product.merchant_id,
                                              'sku': x.product.sku, 'unit': x.unit,
                                              'ceiling': x.max_cumulative}
                                             for x in c.product_limits]
                                             if isinstance(c, IntentContractV2) else [])})
        return digest

    def transition(self, *, tenant: str, contract_id: str, revision: int, state: str) -> None:
        """Trusted local lifecycle operation. Revocation is irreversible."""
        if state not in ('active', 'suspended', 'revoked'):
            raise ValueError('unsupported lifecycle transition')
        with self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT state,envelope_json FROM contracts WHERE tenant=? AND contract_id=? AND revision=?',
                             (tenant, contract_id, revision)).fetchone()
            if not row or row[0] in ('revoked', 'superseded') or (state == 'active' and row[0] != 'suspended'):
                raise ValueError('lifecycle transition denied')
            db.execute('UPDATE contracts SET state=? WHERE tenant=? AND contract_id=? AND revision=?',
                       (state, tenant, contract_id, revision))
            contract = SignedContract.from_json(row[1]).contract
            self.events.append(db, event_type='contract_lifecycle', tenant=tenant,
                principal=contract.principal_id, agent=contract.agent_id,
                contract_id=contract_id, revision=revision, payload={'state': state})

    def lookup(self, *, tenant: str, contract_id: str, revision: int) -> tuple[SignedContract, str] | None:
        with self._db() as db:
            row = db.execute('SELECT envelope_json,state FROM contracts WHERE tenant=? AND contract_id=? AND revision=?',
                             (tenant, contract_id, revision)).fetchone()
        if not row:
            return None
        return SignedContract.from_json(row[0]), row[1]

    def verify_action(self, proposed: ProposedAction, *, at: datetime | None = None) -> dict:
        """Verify authority and supplied scope separately. Never grant execution."""
        now = utc(at or self.clock())
        evidence = {'contract_id': proposed.contract_id, 'revision': proposed.revision,
                    'tenant_id': proposed.tenant_id, 'verified_at': now.isoformat(),
                    'contract_digest': None, 'issuer_id': None, 'key_id': None,
                    'signature_verified': False, 'lifecycle_verified': False,
                    'identity_verified': False, 'scope_verified': False,
                    'transaction_fact_trust': 'caller_supplied_unverified',
                    'cumulative_enforcement': 'unresolved_no_spending_ledger',
                    'execution_authorized': False, 'authorization_verified': False, 'verdict': 'restrictive',
                    'failed_constraints': []}
        found = self.lookup(tenant=proposed.tenant_id, contract_id=proposed.contract_id,
                            revision=proposed.revision)
        if found is None:
            evidence['failed_constraints'].append('contract_not_found')
            return evidence
        signed, state = found
        c = signed.contract
        if isinstance(c,BankingContract):
            return verify_banking(self,proposed,signed,state,now)
        if isinstance(proposed,BankingAction):
            evidence['failed_constraints'].append('banking_authority_required')
            return evidence
        evidence.update(contract_digest=c.digest(), issuer_id=c.issuer_id, key_id=c.key_id)
        try:
            self.verify_signature(signed, at=now)
            evidence['signature_verified'] = True
        except ValueError:
            evidence['failed_constraints'].append('signature_or_key_invalid')
        if state != 'active' or not c.not_before <= now < c.expires_at:
            evidence['failed_constraints'].append('contract_lifecycle_or_time_invalid')
        else:
            evidence['lifecycle_verified'] = True
        identity = (('tenant_id', c.tenant_id), ('principal_id', c.principal_id),
                    ('agent_id', c.agent_id), ('audience', c.audience))
        evidence['failed_constraints'].extend(name for name, expected in identity
                                              if getattr(proposed, name) != expected)
        evidence['identity_verified'] = not any(name in evidence['failed_constraints'] for name, _ in identity)
        if proposed.action not in c.allowed_actions or proposed.action in c.prohibited_actions:
            evidence['failed_constraints'].append('action')
        if proposed.currency != c.currency:
            evidence['failed_constraints'].append('currency')
        if proposed.amount_minor > c.max_amount_minor:
            evidence['failed_constraints'].append('amount')
        if proposed.merchant_id not in c.allowed_merchants:
            evidence['failed_constraints'].append('merchant')
        if proposed.beneficiary_id not in c.allowed_beneficiaries:
            evidence['failed_constraints'].append('beneficiary')
        if any(x in c.prohibited_categories or x not in c.allowed_categories for x in proposed.categories):
            evidence['failed_constraints'].append('category')
        if isinstance(c, IntentContractV2):
            evidence['schema_version'] = c.schema_version
            if not isinstance(proposed, ProposedActionV2):
                evidence['failed_constraints'].append('item_facts_required')
            else:
                allowed = set(c.allowed_products)
                prohibited = set(c.prohibited_products)
                substitutions = {x.substitute for x in c.substitutions}
                limits = {x.product: x for x in c.product_limits}
                totals = {}
                if sum(item.quantity * item.unit_price_minor for item in proposed.items) != proposed.amount_minor:
                    evidence['failed_constraints'].append('item_total')
                for item in proposed.items:
                    identity = item.product
                    totals[identity] = totals.get(identity, 0) + item.quantity
                    if identity in prohibited:
                        evidence['failed_constraints'].append('product_prohibited')
                    elif identity not in allowed and identity not in substitutions:
                        evidence['failed_constraints'].append('product_not_allowed')
                    limit = limits.get(identity)
                    if limit is None or item.unit != limit.unit:
                        evidence['failed_constraints'].append('product_unit_or_limit_missing')
                    elif item.unit_price_minor > limit.max_unit_price_minor:
                        evidence['failed_constraints'].append('item_price')
                    if item.product.merchant_id != proposed.merchant_id or item.category not in c.allowed_categories or item.category in c.prohibited_categories:
                        evidence['failed_constraints'].append('item_identity_or_category')
                for identity, count in totals.items():
                    limit = limits.get(identity)
                    if limit and count > limit.max_per_operation:
                        evidence['failed_constraints'].append('item_quantity')
                evidence['product_scope_verified'] = not any(x in evidence['failed_constraints'] for x in
                    ('item_facts_required', 'item_total', 'product_prohibited', 'product_not_allowed',
                     'product_unit_or_limit_missing', 'item_price', 'item_identity_or_category', 'item_quantity'))
                evidence['evaluated_products'] = [x.product.model_dump() for x in proposed.items]
            evidence['cumulative_quantity_enforcement'] = 'requires_atomic_ledger_reservation'
        else:
            evidence['schema_version'] = c.schema_version
            evidence['product_scope_verified'] = None
        evidence['scope_verified'] = not any(x in evidence['failed_constraints'] for x in
            ('action', 'currency', 'amount', 'merchant', 'beneficiary', 'category',
             'item_facts_required', 'item_total', 'product_prohibited', 'product_not_allowed',
             'product_unit_or_limit_missing', 'item_price', 'item_identity_or_category', 'item_quantity'))
        evidence['authorization_verified'] = (evidence['signature_verified'] and evidence['lifecycle_verified']
                                               and evidence['identity_verified'] and evidence['scope_verified'])
        evidence['verdict'] = 'compatible_unverified_facts' if evidence['authorization_verified'] else 'restrictive'
        return evidence
