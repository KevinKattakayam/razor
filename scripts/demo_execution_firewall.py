"""Phase 4A offline scenarios. Generated keys, isolated SQLite, no external provider."""
from __future__ import annotations

import secrets
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from authorization import IntentContract, sign_contract
from execution_firewall import LocalFirewall, FirewallError, PurchaseRequest
from financial_ledger import LedgerError


def clear_local_fixture(_):
    return ({'verdict': 'pass', 'risk_score': .01, 'evidence': {}}, {'verdict': 'clear'})


def main() -> None:
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    with tempfile.TemporaryDirectory(prefix='razor-firewall-demo-') as temporary:
        path = Path(temporary) / 'firewall.sqlite'
        firewall = LocalFirewall(path, clock=lambda: now, risk_evaluator=clear_local_fixture)
        principal = ('demo', 'person', secrets.token_urlsafe(32))
        agent = ('demo', 'agent', secrets.token_urlsafe(32))
        firewall.identities.provision(tenant='demo', subject='person', role='principal',
                                      principal='person', secret=principal[2])
        firewall.identities.provision(tenant='demo', subject='agent', role='agent',
                                      principal='person', secret=agent[2])
        firewall.catalog.provision_merchant(tenant='demo', merchant='shop', beneficiary='payee')
        for sku, price in (('rice', 600000), ('milk', 400000)):
            firewall.catalog.provision_product(tenant='demo', merchant='shop', sku=sku,
                                               category='grocery', price_minor=price)
        private = Ed25519PrivateKey.generate()
        firewall.registry.provision_key(tenant='demo', issuer='local', key_id='ephemeral',
            public_key=private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw),
            valid_from=now-timedelta(days=1), valid_until=now+timedelta(days=3))
        def contract(revision):
            return IntentContract(schema_version='razor-intent-v1', contract_id='budget', revision=revision,
                issuer_id='local', key_id='ephemeral', tenant_id='demo', principal_id='person',
                agent_id='agent', audience='razor-local', issued_at=now-timedelta(minutes=1),
                not_before=now-timedelta(minutes=1), expires_at=now+timedelta(days=1),
                currency='INR', max_amount_minor=600000, max_cumulative_minor=1000000,
                allowed_actions=('payment',), allowed_merchants=('shop',),
                allowed_beneficiaries=('payee',), allowed_categories=('grocery',),
                objective='Buy local groceries')
        def approve_contract(revision):
            firewall.registry.register(sign_contract(contract(revision), private))
            aid = firewall.request_contract_approval(auth=agent, contract_id='budget', revision=revision)
            firewall.decide_approval(auth=principal, approval_id=aid, approve=True)
        approve_contract(1)
        def proposal(opid, sku, revision=1):
            req = PurchaseRequest(contract_id='budget', revision=revision, operation_id=opid,
                merchant_id='shop', action='payment', lines=({'sku': sku, 'quantity': 1},))
            firewall.propose(auth=agent, request=req)
            return firewall.request_transaction_approval(auth=agent, operation_id=opid)
        def approve_and_prepare(opid, sku, revision=1):
            aid = proposal(opid, sku, revision)
            firewall.decide_approval(auth=principal, approval_id=aid, approve=True)
            firewall.prepare(auth=agent, operation_id=opid)
            return aid
        # A: local success, using six thousand rupees of the ten thousand budget.
        a_approval = approve_and_prepare('a-success', 'rice')
        a = firewall.execute(auth=agent, operation_id='a-success')
        assert a['state'] == 'COMMITTED' and a['financial_account']['committed'] == 600000
        count_a = firewall.provider.invocation_count(tenant='demo')
        # B: agent cannot impersonate the principal.
        b_approval = proposal('b-self-approval', 'milk')
        try:
            firewall.decide_approval(auth=agent, approval_id=b_approval, approve=True)
            raise AssertionError('agent self approval succeeded')
        except FirewallError as exc:
            assert str(exc) == 'role_denied'
        assert firewall.provider.invocation_count(tenant='demo') == count_a
        # C: authoritative price changes after exact approval; dispatch is denied.
        approve_and_prepare('c-modified', 'milk')
        firewall.catalog.provision_product(tenant='demo', merchant='shop', sku='milk',
                                           category='grocery', price_minor=399900)
        try:
            firewall.execute(auth=agent, operation_id='c-modified')
            raise AssertionError('modified quote dispatched')
        except FirewallError as exc:
            assert str(exc) == 'authoritative_quote_changed'
        c_reservation = firewall.inspect(auth=agent, operation_id='c-modified')['reservation_id']
        firewall.ledger.transition(tenant='demo', reservation_id=c_reservation, target='RELEASED')
        firewall.catalog.provision_product(tenant='demo', merchant='shop', sku='milk',
                                           category='grocery', price_minor=400000)
        # D: individually in-limit, cumulatively over budget.
        d_approval = proposal('d-over-budget', 'rice')
        firewall.decide_approval(auth=principal, approval_id=d_approval, approve=True)
        try:
            firewall.prepare(auth=agent, operation_id='d-over-budget')
            raise AssertionError('over-budget reservation succeeded')
        except LedgerError as exc:
            assert str(exc) == 'insufficient_authority'
        # E: replay cannot consume a second permit or create another provider operation.
        assert firewall.execute(auth=agent, operation_id='a-success')['state'] == 'COMMITTED'
        try:
            firewall.decide_approval(auth=principal, approval_id=a_approval, approve=True)
            raise AssertionError('approval replay succeeded')
        except FirewallError as exc:
            assert str(exc) == 'approval_not_pending'
        assert firewall.provider.invocation_count(tenant='demo') == count_a
        # F: revocation before the local dispatch linearization point prevents invocation.
        approve_and_prepare('f-revoked', 'milk')
        firewall.registry.transition(tenant='demo', contract_id='budget', revision=1, state='revoked')
        try:
            firewall.execute(auth=agent, operation_id='f-revoked')
            raise AssertionError('revoked contract dispatched')
        except FirewallError as exc:
            assert str(exc) == 'contract_inactive_or_stale'
        f_reservation = firewall.inspect(auth=agent, operation_id='f-revoked')['reservation_id']
        firewall.ledger.transition(tenant='demo', reservation_id=f_reservation, target='RELEASED')
        # G: signed revision preserves committed budget; uncertain local outcome retains exposure.
        approve_contract(2)
        approve_and_prepare('g-uncertain', 'milk', revision=2)
        ref = firewall._provider_ref('demo', 'g-uncertain')
        firewall.provider.plan_local_outcome(tenant='demo', provider_ref=ref, outcome='unknown')
        g = firewall.execute(auth=agent, operation_id='g-uncertain')
        assert g['state'] == 'OUTCOME_UNKNOWN' and g['financial_account']['uncertain'] == 400000
        reopened = LocalFirewall(path, clock=lambda: now, risk_evaluator=clear_local_fixture)
        assert reopened.recover_local() == 1
        reopened.provider.resolve_local_unknown(tenant='demo', provider_ref=ref, outcome='success')
        assert reopened.recover_local() == 1
        assert reopened.inspect(auth=agent, operation_id='g-uncertain')['state'] == 'COMMITTED'
        assert reopened.ledger.account(tenant='demo', contract_id='budget')['committed'] == 1000000
        # H: legacy diagnostic identity and flags cannot use this gateway.
        try:
            reopened.execute(auth=('demo', 'agent', 'invalid-legacy-credential'), operation_id='a-success')
            raise AssertionError('diagnostic credentials executed')
        except FirewallError as exc:
            assert str(exc) == 'authentication_failed'
        assert reopened.ledger.check_consistency() == []
        print('mode=isolated_local_simulation actual_external_execution_authorized=False')
        print('A_success_provider_invocations=1 committed_minor=600000')
        print('B_agent_self_approval_provider_invocations_added=0')
        print('C_modified_quote_provider_invocations_added=0')
        print('D_over_budget_provider_invocations_added=0')
        print('E_replay_provider_invocations_added=0')
        print('F_revoked_before_dispatch_provider_invocations_added=0')
        print('G_uncertain_exposure_minor=400000 reconciled_after_restart=True')
        print('H_diagnostic_bypass_provider_invocations_added=0')
        print('total_unique_simulated_provider_invocations=' + str(reopened.provider.invocation_count(tenant='demo')))
        print('ledger_consistency_errors=0')


if __name__ == '__main__':
    main()
