from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import sqlite3
import multiprocessing
import threading

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from pydantic import ValidationError

from authorization import AuthorizationRegistry, IntentContract, ProposedAction, sign_contract
from financial_ledger import FinancialLedger, LedgerError

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def process_reserve(args):
    path, payload, operation_id = args
    registry = AuthorizationRegistry(path, clock=lambda: NOW)
    ledger = FinancialLedger(registry)
    try:
        return ledger.reserve(ProposedAction.model_validate(payload), operation_id=operation_id)['reservation_id']
    except LedgerError as exc:
        return str(exc)


@pytest.fixture
def setup(tmp_path):
    private = Ed25519PrivateKey.generate()
    registry = AuthorizationRegistry(tmp_path / 'ledger.sqlite', clock=lambda: NOW)
    registry.provision_key(tenant='t', issuer='i', key_id='k',
                           public_key=private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw),
                           valid_from=NOW-timedelta(days=1), valid_until=NOW+timedelta(days=3))
    def contract(**changes):
        fields = dict(schema_version='razor-intent-v1', contract_id='c', revision=1,
                      issuer_id='i', key_id='k', tenant_id='t', principal_id='p', agent_id='a',
                      audience='razor', issued_at=NOW-timedelta(minutes=1),
                      not_before=NOW-timedelta(minutes=1), expires_at=NOW+timedelta(days=1),
                      currency='INR', max_amount_minor=600000, max_cumulative_minor=1000000,
                      allowed_actions=('payment',), allowed_merchants=('m',),
                      allowed_beneficiaries=('b',), allowed_categories=('grocery',), objective='Buy groceries')
        fields.update(changes)
        return IntentContract.model_validate(fields)
    registry.register(sign_contract(contract(), private))
    def action(**changes):
        fields = dict(contract_id='c', revision=1, tenant_id='t', principal_id='p',
                      agent_id='a', audience='razor', action='payment', currency='INR',
                      amount_minor=600000, merchant_id='m', beneficiary_id='b',
                      categories=('grocery',))
        fields.update(changes)
        return ProposedAction.model_validate(fields)
    return FinancialLedger(registry), registry, private, contract, action


def test_concurrent_over_budget_and_idempotency(setup):
    ledger, registry, _, _, action = setup
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(ledger.reserve, action(), operation_id=f'op-{n}') for n in range(2)]
        outcomes = []
        for f in futures:
            try:
                outcomes.append(f.result())
            except LedgerError as exc:
                outcomes.append(str(exc))
    wins = [x for x in outcomes if isinstance(x, dict)]
    assert len(wins) == 1 and 'insufficient_authority' in outcomes
    winner = wins[0]
    account = ledger.account(tenant='t', contract_id='c')
    assert account['reserved'] == 600000 and account['available'] == 400000
    assert not account['execution_authorized'] and not winner['execution_authorized']
    retry = ledger.reserve(action(), operation_id=winner['operation_id'])
    assert retry['idempotent_retry'] and retry['reservation_id'] == winner['reservation_id']
    with pytest.raises(LedgerError, match='operation_id_content_conflict'):
        ledger.reserve(action(amount_minor=500000), operation_id=winner['operation_id'])
    assert ledger.check_consistency() == []
    reopened = FinancialLedger(AuthorizationRegistry(registry.path, clock=lambda: NOW))
    assert reopened.account(tenant='t', contract_id='c')['reserved'] == 600000


def test_release_uncertain_reconcile_and_duplicate(setup):
    ledger, registry, _, _, action = setup
    first = ledger.reserve(action(), operation_id='first')
    ledger.transition(tenant='t', reservation_id=first['reservation_id'], target='RELEASED')
    assert ledger.account(tenant='t', contract_id='c')['available'] == 1000000
    second = ledger.reserve(action(), operation_id='second')
    rid = second['reservation_id']
    ledger.transition(tenant='t', reservation_id=rid, target='DISPATCH_PENDING')
    assert ledger.account(tenant='t', contract_id='c')['uncertain'] == 600000
    with pytest.raises(LedgerError, match='invalid_transition'):
        ledger.transition(tenant='t', reservation_id=rid, target='RELEASED')
    ledger.transition(tenant='t', reservation_id=rid, target='DISPATCHED', provider_ref='sim-1')
    ledger.transition(tenant='t', reservation_id=rid, target='OUTCOME_UNKNOWN')
    kwargs = dict(tenant='t', reservation_id=rid, event_id='event-1', provider_ref='sim-1',
                  transaction_digest=second['transaction_digest'], amount_minor=600000,
                  currency='INR', outcome='success')
    assert ledger.reconcile_simulated(**kwargs)['state'] == 'COMMITTED'
    assert ledger.reconcile_simulated(**kwargs)['state'] == 'COMMITTED'
    assert ledger.account(tenant='t', contract_id='c')['committed'] == 600000
    assert ledger.account(tenant='t', contract_id='c')['uncertain'] == 0
    assert ledger.check_consistency() == []
    reopened = FinancialLedger(AuthorizationRegistry(registry.path, clock=lambda: NOW))
    assert reopened.account(tenant='t', contract_id='c')['committed'] == 600000
    with pytest.raises(LedgerError, match='reconciliation_state_invalid'):
        reopened.reconcile_simulated(**{**kwargs, 'event_id': 'event-2', 'outcome': 'failure'})


def test_revision_continuity_revocation_and_scope(setup):
    ledger, registry, private, contract, action = setup
    ledger.reserve(action(), operation_id='one')
    registry.register(sign_contract(contract(revision=2, max_cumulative_minor=600000), private))
    assert ledger.account(tenant='t', contract_id='c')['available'] == 0
    with pytest.raises(LedgerError, match='authorization_restrictive'):
        ledger.reserve(action(amount_minor=100), operation_id='stale')
    with pytest.raises(LedgerError, match='insufficient_authority'):
        ledger.reserve(action(revision=2, amount_minor=100), operation_id='reduced')
    registry.register(sign_contract(contract(revision=3, max_cumulative_minor=1200000), private))
    ledger.reserve(action(revision=3, amount_minor=600000), operation_id='increased')
    assert ledger.account(tenant='t', contract_id='c')['reserved'] == 1200000
    registry.transition(tenant='t', contract_id='c', revision=3, state='revoked')
    with pytest.raises(LedgerError, match='authorization_restrictive'):
        ledger.reserve(action(revision=3, amount_minor=1), operation_id='revoked')
    assert ledger.reserve(action(), operation_id='one')['current_authorization_verified'] is False
    assert ledger.check_consistency() == []


@pytest.mark.parametrize('changes', [
    {'amount_minor': 0}, {'amount_minor': -1}, {'amount_minor': True},
    {'amount_minor': 1.1}, {'amount_minor': 10**13}, {'currency': 'USD'},
])
def test_strict_amounts(setup, changes):
    _, _, _, _, action = setup
    with pytest.raises(ValidationError):
        action(**changes)


@pytest.mark.parametrize('changes', [
    {'amount_minor': 600001}, {'merchant_id': 'other'}, {'beneficiary_id': 'other'},
    {'agent_id': 'other'}, {'principal_id': 'other'}, {'audience': 'other'},
    {'tenant_id': 'other'}, {'categories': ('other',)},
])
def test_scope_denied(setup, changes):
    ledger, _, _, _, action = setup
    with pytest.raises(LedgerError):
        ledger.reserve(action(**changes), operation_id='bad')
    assert ledger.account(tenant='t', contract_id='c') is None


def test_reconciliation_rejects_mismatch_and_untrusted_claims(setup):
    ledger, _, _, _, action = setup
    row = ledger.reserve(action(), operation_id='one')
    rid = row['reservation_id']
    kwargs = dict(tenant='t', reservation_id=rid, event_id='e', provider_ref='sim',
                  transaction_digest=row['transaction_digest'], amount_minor=600000,
                  currency='INR', outcome='success')
    with pytest.raises(LedgerError, match='reconciliation_mismatch'):
        ledger.reconcile_simulated(**kwargs)
    ledger.transition(tenant='t', reservation_id=rid, target='DISPATCH_PENDING')
    ledger.transition(tenant='t', reservation_id=rid, target='DISPATCHED', provider_ref='sim')
    for altered in ({'amount_minor': 1}, {'currency': 'USD'}, {'transaction_digest': '0'*64},
                    {'provider_ref': 'wrong'}):
        with pytest.raises(LedgerError, match='reconciliation_mismatch'):
            ledger.reconcile_simulated(**{**kwargs, **altered})
    assert ledger.account(tenant='t', contract_id='c')['uncertain'] == 600000
    assert ledger.check_consistency() == []


def test_failed_reconciliation_releases_not_refunds(setup):
    ledger, _, _, _, action = setup
    row = ledger.reserve(action(), operation_id='one')
    rid = row['reservation_id']
    ledger.transition(tenant='t', reservation_id=rid, target='DISPATCH_PENDING')
    ledger.transition(tenant='t', reservation_id=rid, target='DISPATCHED', provider_ref='sim')
    ledger.reconcile_simulated(tenant='t', reservation_id=rid, event_id='e', provider_ref='sim',
                               transaction_digest=row['transaction_digest'], amount_minor=600000,
                               currency='INR', outcome='failure')
    assert ledger.account(tenant='t', contract_id='c')['available'] == 1000000
    with pytest.raises(LedgerError, match='unsupported_outcome'):
        ledger.reconcile_simulated(tenant='t', reservation_id=rid, event_id='refund', provider_ref='sim',
                                   transaction_digest=row['transaction_digest'], amount_minor=600000,
                                   currency='INR', outcome='refund')


def test_consistency_detects_cached_total_corruption(setup):
    ledger, _, _, _, action = setup
    ledger.reserve(action(), operation_id='one')
    with ledger._db() as db:
        db.execute('UPDATE budget_accounts SET reserved=reserved+1')
    assert any('reserved_mismatch' in item for item in ledger.check_consistency())
    with pytest.raises(LedgerError, match='accounting_inconsistent'):
        ledger.reserve(action(amount_minor=1), operation_id='corrupt')


def test_exact_boundary_and_concurrent_identical_operation(setup):
    ledger, _, _, _, action = setup
    with ThreadPoolExecutor(max_workers=2) as pool:
        rows = list(pool.map(lambda _: ledger.reserve(action(), operation_id='same'), (1, 2)))
    assert rows[0]['reservation_id'] == rows[1]['reservation_id']
    ledger.reserve(action(amount_minor=400000), operation_id='boundary')
    account = ledger.account(tenant='t', contract_id='c')
    assert account['reserved'] == 1000000 and account['available'] == 0
    with pytest.raises(LedgerError, match='insufficient_authority'):
        ledger.reserve(action(amount_minor=1), operation_id='over')
    assert ledger.check_consistency() == []


def test_expiry_is_atomic_and_cannot_renew(setup):
    ledger, registry, _, _, action = setup
    tick = [NOW]
    ledger.clock = registry.clock = lambda: tick[0]
    row = ledger.reserve(action(), operation_id='old', ttl=timedelta(minutes=1))
    with pytest.raises(LedgerError, match='reservation_not_expired'):
        ledger.transition(tenant='t', reservation_id=row['reservation_id'], target='EXPIRED')
    tick[0] = NOW + timedelta(minutes=2)
    ledger.transition(tenant='t', reservation_id=row['reservation_id'], target='EXPIRED')
    assert ledger.transition(tenant='t', reservation_id=row['reservation_id'], target='EXPIRED')['state'] == 'EXPIRED'
    assert ledger.reserve(action(), operation_id='old')['state'] == 'EXPIRED'
    with pytest.raises(LedgerError, match='invalid_transition'):
        ledger.transition(tenant='t', reservation_id=row['reservation_id'], target='DISPATCH_PENDING')
    assert ledger.account(tenant='t', contract_id='c')['available'] == 1000000


def test_revision_identity_change_and_existing_exposure(setup):
    ledger, registry, private, contract, action = setup
    row = ledger.reserve(action(), operation_id='spent')
    ledger.transition(tenant='t', reservation_id=row['reservation_id'], target='DISPATCH_PENDING')
    ledger.transition(tenant='t', reservation_id=row['reservation_id'], target='DISPATCHED', provider_ref='sim')
    ledger.reconcile_simulated(tenant='t', reservation_id=row['reservation_id'], event_id='success',
        provider_ref='sim', transaction_digest=row['transaction_digest'], amount_minor=600000,
        currency='INR', outcome='success')
    with pytest.raises(ValueError, match='budget family identity'):
        registry.register(sign_contract(contract(revision=2, principal_id='other'), private))
    registry.register(sign_contract(contract(revision=2, max_cumulative_minor=600000), private))
    assert ledger.account(tenant='t', contract_id='c')['committed'] == 600000
    with pytest.raises(LedgerError, match='insufficient_authority'):
        ledger.reserve(action(revision=2, amount_minor=1), operation_id='next')


def test_rollback_after_insert_failure(setup):
    ledger, _, _, _, action = setup
    with ledger._db() as db:
        db.execute("CREATE TRIGGER fail_reservation BEFORE INSERT ON financial_reservations BEGIN SELECT RAISE(FAIL, 'injected'); END")
    with pytest.raises(sqlite3.IntegrityError, match='injected'):
        ledger.reserve(action(), operation_id='failed')
    assert ledger.account(tenant='t', contract_id='c') is None
    assert ledger.check_consistency() == []


def test_duplicate_provider_reference_denied(setup):
    ledger, _, _, _, action = setup
    first = ledger.reserve(action(amount_minor=500000), operation_id='first')
    second = ledger.reserve(action(amount_minor=500000), operation_id='second')
    for row in (first, second):
        ledger.transition(tenant='t', reservation_id=row['reservation_id'], target='DISPATCH_PENDING')
    ledger.transition(tenant='t', reservation_id=first['reservation_id'], target='DISPATCHED', provider_ref='sim')
    with pytest.raises(LedgerError, match='provider_ref_conflict'):
        ledger.transition(tenant='t', reservation_id=second['reservation_id'], target='DISPATCHED', provider_ref='sim')
    assert ledger.check_consistency() == []


def test_separate_process_contention(setup):
    ledger, registry, _, _, action = setup
    args = [(str(registry.path), action().model_dump(), f'process-{n}') for n in range(2)]
    with ProcessPoolExecutor(max_workers=2, mp_context=multiprocessing.get_context('spawn')) as pool:
        outcomes = list(pool.map(process_reserve, args))
    assert sum(value == 'insufficient_authority' for value in outcomes) == 1
    assert ledger.account(tenant='t', contract_id='c')['reserved'] == 600000
    assert ledger.check_consistency() == []


def test_concurrent_release_and_dispatch_is_exclusive(setup):
    ledger, _, _, _, action = setup
    row = ledger.reserve(action(), operation_id='race')
    barrier = threading.Barrier(2)
    def attempt(target):
        barrier.wait()
        try:
            return ledger.transition(tenant='t', reservation_id=row['reservation_id'], target=target)['state']
        except LedgerError as exc:
            return str(exc)
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(attempt, ('RELEASED', 'DISPATCH_PENDING')))
    assert sum(x in ('RELEASED', 'DISPATCH_PENDING') for x in outcomes) == 1
    assert outcomes.count('invalid_transition') == 1
    assert ledger.check_consistency() == []


def test_concurrent_revocation_and_reservation_serialize(setup):
    ledger, registry, _, _, action = setup
    barrier = threading.Barrier(2)
    def reserve():
        barrier.wait()
        try:
            return ledger.reserve(action(), operation_id='race')['state']
        except LedgerError as exc:
            return str(exc)
    def revoke():
        barrier.wait()
        registry.transition(tenant='t', contract_id='c', revision=1, state='revoked')
        return 'revoked'
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda fn: fn(), (reserve, revoke)))
    assert 'revoked' in outcomes
    assert outcomes[0] == 'RESERVED' or outcomes[0].startswith('authorization_restrictive')
    with pytest.raises(LedgerError, match='authorization_restrictive'):
        ledger.reserve(action(amount_minor=1), operation_id='after')
    assert ledger.check_consistency() == []
