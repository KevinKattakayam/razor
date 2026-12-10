from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from pydantic import ValidationError

from authorization import IntentContract, sign_contract
from execution_firewall import LocalFirewall, FirewallError, PurchaseRequest
from financial_ledger import LedgerError

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)
PRINCIPAL = ('t', 'person', 'principal-secret-for-local-test')
AGENT = ('t', 'agent', 'agent-secret-for-local-test-000')


def clear_risk(_):
    return ({'verdict': 'pass', 'risk_score': 0.01, 'evidence': {}}, {'verdict': 'clear'})


def request(operation_id='op', sku='rice', quantity=1, **changes):
    fields = dict(contract_id='contract', revision=1, operation_id=operation_id,
                  merchant_id='shop', action='payment', lines=({'sku': sku, 'quantity': quantity},))
    fields.update(changes)
    return PurchaseRequest.model_validate(fields)


@pytest.fixture
def setup(tmp_path):
    path = tmp_path / 'local.sqlite'
    firewall = LocalFirewall(path, clock=lambda: NOW, risk_evaluator=clear_risk)
    firewall.identities.provision(tenant='t', subject='person', role='principal',
        principal='person', secret=PRINCIPAL[2])
    firewall.identities.provision(tenant='t', subject='agent', role='agent',
        principal='person', secret=AGENT[2])
    firewall.identities.provision(tenant='t', subject='other', role='principal',
        principal='other', secret='other-principal-secret-local')
    firewall.catalog.provision_merchant(tenant='t', merchant='shop', beneficiary='payee')
    firewall.catalog.provision_product(tenant='t', merchant='shop', sku='rice',
                                       category='grocery', price_minor=600000)
    firewall.catalog.provision_product(tenant='t', merchant='shop', sku='milk',
                                       category='grocery', price_minor=400000)
    key = Ed25519PrivateKey.generate()
    firewall.registry.provision_key(tenant='t', issuer='issuer', key_id='key',
        public_key=key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw),
        valid_from=NOW-timedelta(days=1), valid_until=NOW+timedelta(days=2))
    contract = IntentContract(schema_version='razor-intent-v1', contract_id='contract',
        revision=1, issuer_id='issuer', key_id='key', tenant_id='t', principal_id='person',
        agent_id='agent', audience='razor', issued_at=NOW-timedelta(minutes=1),
        not_before=NOW-timedelta(minutes=1), expires_at=NOW+timedelta(days=1),
        currency='INR', max_amount_minor=600000, max_cumulative_minor=1000000,
        allowed_actions=('payment',), allowed_merchants=('shop',),
        allowed_beneficiaries=('payee',), allowed_categories=('grocery',), objective='Buy groceries')
    firewall.registry.register(sign_contract(contract, key))
    approval = firewall.request_contract_approval(auth=AGENT, contract_id='contract', revision=1)
    firewall.decide_approval(auth=PRINCIPAL, approval_id=approval, approve=True)
    return firewall, key, contract, approval


def approved(firewall, operation_id='op', sku='rice'):
    proposed = firewall.propose(auth=AGENT, request=request(operation_id, sku))
    approval = firewall.request_transaction_approval(auth=AGENT, operation_id=operation_id)
    reviewed = firewall.inspect_approval(auth=PRINCIPAL, approval_id=approval)
    evidence = ((reviewed.get('financial_evidence') or {}).get('snapshot') or {}).get('digest')
    firewall.decide_approval(auth=PRINCIPAL, approval_id=approval, approve=True,
        expected_digest=reviewed['operation_digest'], expected_evidence_digest=evidence)
    return proposed, approval


def test_approved_local_execution_and_replay(setup):
    firewall, _, _, _ = setup
    proposed, approval = approved(firewall)
    prepared = firewall.prepare(auth=AGENT, operation_id='op')
    assert prepared['reservation_id']
    result = firewall.execute(auth=AGENT, operation_id='op')
    assert result['state'] == 'COMMITTED'
    assert result['operation_digest'] == proposed['operation_digest']
    assert result['approval_state'] == 'consumed'
    assert result['permit_consumed'] and result['simulated_provider_invoked']
    assert result['analytical_risk_disposition'] == 'approved'
    assert result['authorization_verified_at_reservation'] is True
    assert result['simulated_provider_invocation_count'] == 1 and firewall.provider.invocation_count(tenant='t') == 1
    assert result['actual_external_execution_authorized'] is False
    assert result['financial_account']['committed'] == 600000
    again = firewall.execute(auth=AGENT, operation_id='op')
    assert again['state'] == 'COMMITTED' and firewall.provider.invocation_count(tenant='t') == 1
    with pytest.raises(FirewallError, match='approval_not_pending'):
        firewall.decide_approval(auth=PRINCIPAL, approval_id=approval, approve=True)
    assert firewall.ledger.check_consistency() == []


def test_agent_cannot_approve_and_missing_approval_prevents_provider(setup):
    firewall, _, _, _ = setup
    firewall.propose(auth=AGENT, request=request())
    approval = firewall.request_transaction_approval(auth=AGENT, operation_id='op')
    with pytest.raises(FirewallError, match='role_denied'):
        firewall.decide_approval(auth=AGENT, approval_id=approval, approve=True)
    with pytest.raises(FirewallError, match='approval_access_denied'):
        firewall.decide_approval(auth=('t', 'other', 'other-principal-secret-local'),
                                 approval_id=approval, approve=True)
    with pytest.raises(FirewallError, match='transaction_approval_missing'):
        firewall.prepare(auth=AGENT, operation_id='op')
    assert firewall.provider.invocation_count(tenant='t') == 0


def test_server_prices_and_changes_invalidate_approval(setup):
    firewall, _, _, _ = setup
    with pytest.raises(ValidationError):
        request(price_minor=1)
    proposed, _ = approved(firewall)
    assert firewall.inspect(auth=AGENT, operation_id='op')['amount_minor'] == 600000
    firewall.prepare(auth=AGENT, operation_id='op')
    firewall.catalog.provision_product(tenant='t', merchant='shop', sku='rice',
                                       category='grocery', price_minor=599999)
    with pytest.raises(FirewallError, match='authoritative_quote_changed'):
        firewall.execute(auth=AGENT, operation_id='op')
    assert firewall.provider.invocation_count(tenant='t') == 0
    denied = firewall.inspect(auth=AGENT, operation_id='op')
    assert denied['reason'] == 'authoritative_quote_changed'
    assert denied['simulated_execution_prevented'] is True
    assert denied['provider_attempt_possible'] is False


@pytest.mark.parametrize('change', [
    {'lines': ({'sku': 'unknown', 'quantity': 1},)},
    {'lines': ({'sku': 'rice', 'quantity': 0},)},
    {'lines': ({'sku': 'rice', 'quantity': True},)},
    {'lines': ({'sku': 'rice', 'quantity': 2},)},
    {'currency': 'USD'}, {'beneficiary_id': 'attacker'},
])
def test_bad_or_conflicting_purchase_fails(setup, change):
    firewall, _, _, _ = setup
    if 'lines' in change and change['lines'][0]['sku'] == 'unknown':
        with pytest.raises(FirewallError, match='product_unavailable'):
            firewall.propose(auth=AGENT, request=request(**change))
    else:
        with pytest.raises((ValidationError, FirewallError)):
            firewall.propose(auth=AGENT, request=request(**change))
    assert firewall.provider.invocation_count(tenant='t') == 0


def test_budget_and_revocation_prevent_invocation(setup):
    firewall, _, _, _ = setup
    approved(firewall, 'one')
    firewall.prepare(auth=AGENT, operation_id='one')
    firewall.execute(auth=AGENT, operation_id='one')
    approved(firewall, 'two')
    with pytest.raises(LedgerError, match='insufficient_authority'):
        firewall.prepare(auth=AGENT, operation_id='two')
    assert firewall.provider.invocation_count(tenant='t') == 1
    firewall.registry.transition(tenant='t', contract_id='contract', revision=1, state='revoked')
    with pytest.raises(FirewallError, match='contract_inactive_or_stale'):
        firewall.prepare(auth=AGENT, operation_id='two')
    assert firewall.provider.invocation_count(tenant='t') == 1


def test_revocation_after_prepare_blocks_dispatch(setup):
    firewall, _, _, _ = setup
    approved(firewall)
    firewall.prepare(auth=AGENT, operation_id='op')
    firewall.registry.transition(tenant='t', contract_id='contract', revision=1, state='revoked')
    with pytest.raises(FirewallError, match='contract_inactive_or_stale'):
        firewall.execute(auth=AGENT, operation_id='op')
    assert firewall.provider.invocation_count(tenant='t') == 0


def test_risk_hold_and_unavailable_block(setup):
    firewall, _, _, _ = setup
    approved(firewall)
    firewall.risk_evaluator = lambda _: ({'verdict': 'attack', 'risk_score': .99, 'evidence': {}}, {'verdict': 'clear'})
    with pytest.raises(FirewallError, match='risk_disposition_pending_review'):
        firewall.prepare(auth=AGENT, operation_id='op')
    firewall.risk_evaluator = lambda _: ({'verdict': 'pass', 'risk_score': .01, 'evidence': {}}, {'verdict': 'flagged'})
    with pytest.raises(FirewallError, match='risk_disposition_blocked'):
        firewall.prepare(auth=AGENT, operation_id='op')
    firewall.risk_evaluator = None
    with pytest.raises(FirewallError, match='risk_source_unavailable'):
        firewall.prepare(auth=AGENT, operation_id='op')
    assert firewall.provider.invocation_count(tenant='t') == 0


def test_cancelled_approval_blocks_dispatch(setup):
    firewall, _, _, _ = setup
    _, approval = approved(firewall)
    firewall.prepare(auth=AGENT, operation_id='op')
    firewall.revoke_approval(auth=PRINCIPAL, approval_id=approval)
    with pytest.raises(FirewallError, match='transaction_approval_missing'):
        firewall.execute(auth=AGENT, operation_id='op')
    assert firewall.provider.invocation_count(tenant='t') == 0


def test_expired_approval_and_operation_block_dispatch(setup):
    firewall, _, _, _ = setup
    tick = [NOW]
    firewall.clock = firewall.registry.clock = firewall.ledger.clock = lambda: tick[0]
    approved(firewall)
    firewall.prepare(auth=AGENT, operation_id='op')
    tick[0] = NOW + timedelta(minutes=16)
    with pytest.raises(FirewallError, match='operation_expired'):
        firewall.execute(auth=AGENT, operation_id='op')
    assert firewall.provider.invocation_count(tenant='t') == 0


def test_cross_tenant_approval_and_direct_provider_denied(setup):
    firewall, _, _, _ = setup
    firewall.identities.provision(tenant='other-tenant', subject='person', role='principal',
        principal='person', secret='other-tenant-principal-secret')
    firewall.propose(auth=AGENT, request=request())
    approval = firewall.request_transaction_approval(auth=AGENT, operation_id='op')
    with pytest.raises(FirewallError, match='approval_access_denied'):
        firewall.decide_approval(auth=('other-tenant', 'person', 'other-tenant-principal-secret'),
                                 approval_id=approval, approve=True)
    with pytest.raises(FirewallError, match='provider_access_denied'):
        firewall.provider.invoke(capability=object(), tenant='t', provider_ref='forged',
            operation_digest='0'*64, amount=1, currency='INR')
    assert firewall.provider.invocation_count(tenant='t') == 0


def test_canonical_digest_covers_financial_fields(setup):
    from execution_firewall.models import CanonicalOperation
    firewall, _, _, _ = setup
    firewall.propose(auth=AGENT, request=request())
    with firewall._db() as db:
        row = db.execute("SELECT operation_json FROM local_operations WHERE tenant='t' AND operation_id='op'").fetchone()
    operation = CanonicalOperation.model_validate_json(row['operation_json'])
    assert operation.digest() != operation.model_copy(update={'beneficiary_id': 'other'}).digest()
    assert operation.digest() != operation.model_copy(update={'contract_revision': 2}).digest()
    assert operation.digest() != operation.model_copy(update={'operation_id': 'other'}).digest()
    assert operation.digest() != operation.model_copy(update={'lines': (
        operation.lines[0].model_copy(update={'unit_price_minor': 599999}),)}).digest()


def test_concurrent_execute_single_provider_effect(setup):
    firewall, _, _, _ = setup
    approved(firewall)
    firewall.prepare(auth=AGENT, operation_id='op')
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: firewall.execute(auth=AGENT, operation_id='op'), (1, 2)))
    assert firewall.provider.invocation_count(tenant='t') == 1
    assert any(result['state'] == 'COMMITTED' for result in results)
    assert firewall.ledger.check_consistency() == []


def test_unknown_outcome_and_restart_recovery(setup):
    firewall, _, _, _ = setup
    approved(firewall)
    firewall.prepare(auth=AGENT, operation_id='op')
    ref = firewall._provider_ref('t', 'op')
    firewall.provider.plan_local_outcome(tenant='t', provider_ref=ref, outcome='unknown')
    result = firewall.execute(auth=AGENT, operation_id='op')
    assert result['state'] == 'OUTCOME_UNKNOWN'
    assert result['financial_account']['uncertain'] == 600000
    restarted = LocalFirewall(firewall.path, clock=lambda: NOW, risk_evaluator=clear_risk)
    assert restarted.recover_local() == 1
    restarted.provider.resolve_local_unknown(tenant='t', provider_ref=ref, outcome='success')
    assert restarted.recover_local() == 1
    result = restarted.inspect(auth=AGENT, operation_id='op')
    assert result['state'] == 'COMMITTED' and result['financial_account']['committed'] == 600000
    assert restarted.provider.invocation_count(tenant='t') == 1


def test_identity_and_digest_persistence(setup):
    firewall, _, _, _ = setup
    operation = firewall.propose(auth=AGENT, request=request())
    assert firewall.propose(auth=AGENT, request=request())['operation_digest'] == operation['operation_digest']
    with pytest.raises(FirewallError, match='operation_id_content_conflict'):
        firewall.propose(auth=AGENT, request=request(quantity=2))
    with pytest.raises(FirewallError, match='role_denied'):
        firewall.propose(auth=PRINCIPAL, request=request('other'))
    restarted = LocalFirewall(firewall.path, clock=lambda: NOW, risk_evaluator=clear_risk)
    assert restarted.inspect(auth=AGENT, operation_id='op')['operation_digest'] == operation['operation_digest']


def test_key_revocation_after_prepare_blocks_dispatch(setup):
    firewall, _, _, _ = setup
    approved(firewall)
    firewall.prepare(auth=AGENT, operation_id='op')
    firewall.registry.set_key_state(tenant='t', issuer='issuer', key_id='key', revoke=True)
    with pytest.raises(FirewallError, match='contract_signature_or_key_invalid'):
        firewall.execute(auth=AGENT, operation_id='op')
    assert firewall.provider.invocation_count(tenant='t') == 0


def test_reservation_release_prevents_dispatch(setup):
    firewall, _, _, _ = setup
    _, approval = approved(firewall)
    firewall.prepare(auth=AGENT, operation_id='op')
    row = firewall.inspect(auth=AGENT, operation_id='op')
    firewall.ledger.transition(tenant='t', reservation_id=row['reservation_id'], target='RELEASED')
    with pytest.raises(FirewallError, match='reservation_invalid_or_expired'):
        firewall.execute(auth=AGENT, operation_id='op')
    assert firewall.provider.invocation_count(tenant='t') == 0


def test_simulated_definitive_failure_releases_exposure(setup):
    firewall, _, _, _ = setup
    approved(firewall)
    firewall.prepare(auth=AGENT, operation_id='op')
    firewall.provider.plan_local_outcome(tenant='t', provider_ref=firewall._provider_ref('t', 'op'),
                                          outcome='failure')
    result = firewall.execute(auth=AGENT, operation_id='op')
    assert result['state'] == 'FAILED' and result['simulated_provider_invocation_count'] == 1
    assert result['financial_account']['available'] == 1000000
    assert firewall.execute(auth=AGENT, operation_id='op')['state'] == 'FAILED'
    assert firewall.provider.invocation_count(tenant='t') == 1


def test_crash_before_provider_call_preserves_uncertain_exposure(setup, monkeypatch):
    firewall, _, _, _ = setup
    approved(firewall)
    firewall.prepare(auth=AGENT, operation_id='op')
    monkeypatch.setattr(firewall.provider, 'invoke', lambda **_: (_ for _ in ()).throw(RuntimeError('crash')))
    result = firewall.execute(auth=AGENT, operation_id='op')
    assert result['state'] == 'DISPATCH_PENDING'
    assert result['financial_account']['uncertain'] == 600000
    restarted = LocalFirewall(firewall.path, clock=lambda: NOW, risk_evaluator=clear_risk)
    assert restarted.recover_local() == 1
    assert restarted.inspect(auth=AGENT, operation_id='op')['state'] == 'DISPATCH_PENDING'
    assert restarted.provider.invocation_count(tenant='t') == 0


def test_crash_after_provider_record_recovers_without_retry(setup, monkeypatch):
    firewall, _, _, _ = setup
    approved(firewall)
    firewall.prepare(auth=AGENT, operation_id='op')
    original = firewall.provider.invoke
    def persisted_then_crash(**kwargs):
        original(**kwargs)
        raise RuntimeError('crash after possible dispatch')
    monkeypatch.setattr(firewall.provider, 'invoke', persisted_then_crash)
    result = firewall.execute(auth=AGENT, operation_id='op')
    assert result['state'] == 'DISPATCH_PENDING' and result['simulated_provider_invocation_count'] == 1
    restarted = LocalFirewall(firewall.path, clock=lambda: NOW, risk_evaluator=clear_risk)
    assert restarted.recover_local() == 1
    assert restarted.inspect(auth=AGENT, operation_id='op')['state'] == 'COMMITTED'
    assert restarted.provider.invocation_count(tenant='t') == 1


def test_price_and_beneficiary_digest_changes(setup):
    firewall, _, _, _ = setup
    first = firewall.propose(auth=AGENT, request=request('first'))
    firewall.catalog.provision_merchant(tenant='t', merchant='shop', beneficiary='new-payee')
    with pytest.raises(FirewallError, match='authorization_restrictive'):
        firewall.propose(auth=AGENT, request=request('second'))
    assert firewall.inspect(auth=AGENT, operation_id='first')['operation_digest'] == first['operation_digest']
    assert firewall.provider.invocation_count(tenant='t') == 0


def test_local_api_separates_agent_and_principal(tmp_path, monkeypatch):
    import asyncio
    import httpx
    import main
    path = tmp_path / 'api.sqlite'
    service = LocalFirewall(path, clock=lambda: NOW, risk_evaluator=clear_risk)
    service.identities.provision(tenant='t', subject='person', role='principal',
        principal='person', secret=PRINCIPAL[2])
    service.identities.provision(tenant='t', subject='agent', role='agent',
        principal='person', secret=AGENT[2])
    monkeypatch.setenv('RAZOR_ENABLE_LOCAL_SIMULATION', '1')
    monkeypatch.setenv('RAZOR_LOCAL_FIREWALL_DB', str(path))
    monkeypatch.setenv('APP_ENV', 'development')
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app),
                                     base_url='http://testserver') as client:
            agent_auth = ('t/agent', AGENT[2])
            principal_auth = ('t/person', PRINCIPAL[2])
            assert (await client.post('/v1/local/operations', json=request().model_dump(mode='json'),
                                      auth=agent_auth)).status_code == 403
            assert (await client.post('/v1/local/operations', json=request().model_dump(mode='json'),
                                      auth=principal_auth)).status_code == 403
            assert (await client.post('/v1/local/operations/op/execute', auth=agent_auth)).status_code == 403
            assert (await client.post('/api/mandates/example/pause', auth=agent_auth)).status_code in (401, 403)
            assert service.provider.invocation_count(tenant='t') == 0
    asyncio.run(run())


def test_local_api_disabled_in_production(tmp_path, monkeypatch):
    import asyncio
    import httpx
    import main
    monkeypatch.setenv('RAZOR_ENABLE_LOCAL_SIMULATION', '1')
    monkeypatch.setenv('RAZOR_LOCAL_FIREWALL_DB', str(tmp_path / 'disabled.sqlite'))
    monkeypatch.setenv('APP_ENV', 'production')
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app),
                                     base_url='http://testserver') as client:
            response = await client.post('/v1/local/operations/op/execute', auth=('t/agent', AGENT[2]))
            assert response.status_code == 404
    asyncio.run(run())


def test_local_api_end_to_end_is_simulator_only(setup, monkeypatch):
    import asyncio
    import httpx
    import main
    import execution_firewall.api as local_api
    firewall, _, _, _ = setup
    monkeypatch.setenv('RAZOR_ENABLE_LOCAL_SIMULATION', '1')
    monkeypatch.setenv('RAZOR_LOCAL_FIREWALL_DB', str(firewall.path))
    monkeypatch.setenv('APP_ENV', 'development')
    monkeypatch.setattr(local_api, '_service', lambda _: firewall)
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app),
                                     base_url='http://testserver') as client:
            agent_auth = ('t/agent', AGENT[2])
            principal_auth = ('t/person', PRINCIPAL[2])
            proposed = await client.post('/v1/local/operations',
                json=request().model_dump(mode='json'), auth=agent_auth)
            assert proposed.status_code == 200, proposed.text
            challenge = await client.post('/v1/local/operations/op/approval-requests', auth=agent_auth)
            assert challenge.status_code == 200, challenge.text
            approval_id = challenge.json()['approval_id']
            inspected = await client.get(f'/v1/local/approvals/{approval_id}', auth=principal_auth)
            assert inspected.status_code == 200 and inspected.json()['transaction_summary']['total_minor'] == 600000
            bound_digest = inspected.json()['operation_digest']
            denied = await client.post(f'/v1/local/approvals/{approval_id}/decide',
                                       json={'approve': True, 'expected_digest': bound_digest}, auth=agent_auth)
            assert denied.status_code == 403
            wrong_digest = await client.post(f'/v1/local/approvals/{approval_id}/decide',
                json={'approve': True, 'expected_digest': '0'*64}, auth=principal_auth)
            assert wrong_digest.status_code == 403
            approved_result = await client.post(f'/v1/local/approvals/{approval_id}/decide',
                json={'approve': True, 'expected_digest': bound_digest}, auth=principal_auth)
            assert approved_result.status_code == 200, approved_result.text
            prepared = await client.post('/v1/local/operations/op/prepare', auth=agent_auth)
            assert prepared.status_code == 200, prepared.text
            executed = await client.post('/v1/local/operations/op/execute', auth=agent_auth)
            assert executed.status_code == 200, executed.text
            assert executed.json()['state'] == 'COMMITTED'
            assert executed.json()['actual_external_execution_authorized'] is False
            repeat = await client.post('/v1/local/operations/op/execute', auth=agent_auth)
            assert repeat.status_code == 200 and repeat.json()['simulated_provider_invocation_count'] == 1
            assert firewall.provider.invocation_count(tenant='t') == 1
    asyncio.run(run())
