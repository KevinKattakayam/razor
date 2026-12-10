"""Local financial accounting simulation. No provider calls or payment execution."""
from __future__ import annotations

import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from authorization import AuthorizationRegistry, IntentContract, ProposedAction, sign_contract
from financial_ledger import FinancialLedger, LedgerError


def main() -> None:
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    private = Ed25519PrivateKey.generate()
    with tempfile.TemporaryDirectory(prefix='razor-ledger-demo-') as temporary:
        path = Path(temporary) / 'ledger.sqlite'
        registry = AuthorizationRegistry(path, clock=lambda: now)
        registry.provision_key(tenant='demo', issuer='local', key_id='ephemeral',
            public_key=private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw),
            valid_from=now-timedelta(days=1), valid_until=now+timedelta(days=2))
        contract = IntentContract(schema_version='razor-intent-v1', contract_id='budget', revision=1,
            issuer_id='local', key_id='ephemeral', tenant_id='demo', principal_id='person',
            agent_id='agent', audience='razor-local', issued_at=now-timedelta(minutes=1),
            not_before=now-timedelta(minutes=1), expires_at=now+timedelta(days=1),
            currency='INR', max_amount_minor=600000, max_cumulative_minor=1000000,
            allowed_actions=('payment',), allowed_merchants=('shop',),
            allowed_beneficiaries=('payee',), allowed_categories=('grocery',), objective='Buy groceries')
        registry.register(sign_contract(contract, private))
        ledger = FinancialLedger(registry)
        def action(amount, beneficiary='payee'):
            return ProposedAction(contract_id='budget', revision=1, tenant_id='demo',
                principal_id='person', agent_id='agent', audience='razor-local',
                action='payment', currency='INR', amount_minor=amount,
                merchant_id='shop', beneficiary_id=beneficiary, categories=('grocery',))
        def attempt(n):
            try:
                return ledger.reserve(action(600000), operation_id=f'concurrent-{n}')
            except LedgerError as exc:
                return str(exc)
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(attempt, (1, 2)))
        wins = [x for x in outcomes if isinstance(x, dict)]
        assert len(wins) == 1 and 'insufficient_authority' in outcomes
        won = wins[0]
        retry = ledger.reserve(action(600000), operation_id=won['operation_id'])
        assert retry['reservation_id'] == won['reservation_id'] and retry['idempotent_retry']
        try:
            ledger.reserve(action(500000), operation_id=won['operation_id'])
            raise AssertionError('conflicting operation accepted')
        except LedgerError as exc:
            assert str(exc) == 'operation_id_content_conflict'
        ledger.transition(tenant='demo', reservation_id=won['reservation_id'], target='RELEASED')
        assert ledger.account(tenant='demo', contract_id='budget')['available'] == 1000000
        next_row = ledger.reserve(action(600000), operation_id='next')
        rid = next_row['reservation_id']
        ledger.transition(tenant='demo', reservation_id=rid, target='DISPATCH_PENDING')
        ledger.transition(tenant='demo', reservation_id=rid, target='DISPATCHED', provider_ref='local-sim-1')
        ledger.transition(tenant='demo', reservation_id=rid, target='OUTCOME_UNKNOWN')
        assert ledger.account(tenant='demo', contract_id='budget')['uncertain'] == 600000
        event = dict(tenant='demo', reservation_id=rid, event_id='local-event-1',
                     provider_ref='local-sim-1', transaction_digest=next_row['transaction_digest'],
                     amount_minor=600000, currency='INR', outcome='success')
        ledger.reconcile_simulated(**event)
        ledger.reconcile_simulated(**event)
        restarted = FinancialLedger(AuthorizationRegistry(path, clock=lambda: now))
        account = restarted.account(tenant='demo', contract_id='budget')
        assert account['committed'] == 600000 and account['uncertain'] == 0
        assert restarted.reserve(action(600000), operation_id='next')['idempotent_retry']
        registry.transition(tenant='demo', contract_id='budget', revision=1, state='revoked')
        try:
            restarted.reserve(action(100), operation_id='after-revoke')
            raise AssertionError('revoked authorization accepted')
        except LedgerError as exc:
            assert str(exc).startswith('authorization_restrictive')
        assert restarted.check_consistency() == []
        print('local_simulation=True')
        print('concurrent_6000_successes=1')
        print('concurrent_6000_denials=1')
        print('idempotent_retry=True conflicting_retry_rejected=True')
        print('released_available_minor=1000000')
        print('uncertain_exposure_retained_minor=600000')
        print('reconciled_committed_minor=' + str(account['committed']))
        print('replayed_event_no_double_count=True restart_persistence=True')
        print('revocation_blocks_new_reservation=True')
        print('consistency_errors=0 execution_authorized=False provider_operations=0')


if __name__ == '__main__':
    main()
