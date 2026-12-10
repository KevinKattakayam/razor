"""Local-only v2 authorization and quantity accounting regressions."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from pydantic import ValidationError

from authorization import (IntentContract, IntentContractV2, ProductIdentity, ProductLimit,
                           ProductSubstitution, ProposedAction, SignedContract, sign_contract)
from execution_firewall import LocalFirewall, FirewallError, PurchaseRequest
from financial_ledger import LedgerError

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)
PRINCIPAL = ('t', 'person', 'principal-secret-for-local-test')
AGENT = ('t', 'agent', 'agent-secret-for-local-test-000')


def clear_risk(_):
    return ({'verdict': 'pass', 'risk_score': 0.01, 'evidence': {}}, {'verdict': 'clear'})


def identity(sku):
    return ProductIdentity(merchant_id='shop', sku=sku)


def make_contract(**changes):
    rice, alt, milk = identity('rice'), identity('rice-alt'), identity('milk')
    fields = dict(schema_version='razor-intent-v2', contract_id='contract', revision=1,
        issuer_id='issuer', key_id='key', tenant_id='t', principal_id='person', agent_id='agent',
        audience='razor', issued_at=NOW-timedelta(minutes=1), not_before=NOW-timedelta(minutes=1),
        expires_at=NOW+timedelta(days=1), currency='INR', max_amount_minor=600000,
        max_cumulative_minor=1000000, allowed_actions=('payment',), allowed_merchants=('shop',),
        allowed_beneficiaries=('payee',), allowed_categories=('grocery',), objective='Buy rice',
        exclusions=('milk',), allowed_products=(rice,), prohibited_products=(milk,),
        product_limits=(ProductLimit(product=rice, max_per_operation=5, max_cumulative=5,
                                     max_unit_price_minor=200000),
                        ProductLimit(product=alt, max_per_operation=5, max_cumulative=5,
                                     max_unit_price_minor=200000)),
        substitutions=(ProductSubstitution(source=rice, substitute=alt),))
    fields.update(changes)
    return IntentContractV2(**fields)


@pytest.fixture
def setup(tmp_path):
    path = tmp_path / 'v2.sqlite'
    fw = LocalFirewall(path, clock=lambda: NOW, risk_evaluator=clear_risk)
    fw.identities.provision(tenant='t', subject='person', role='principal', principal='person', secret=PRINCIPAL[2])
    fw.identities.provision(tenant='t', subject='agent', role='agent', principal='person', secret=AGENT[2])
    fw.catalog.provision_merchant(tenant='t', merchant='shop', beneficiary='payee')
    for sku in ('rice', 'rice-alt', 'milk'):
        fw.catalog.provision_product(tenant='t', merchant='shop', sku=sku,
                                     category='grocery', price_minor=100000)
    key = Ed25519PrivateKey.generate()
    fw.registry.provision_key(tenant='t', issuer='issuer', key_id='key',
        public_key=key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw),
        valid_from=NOW-timedelta(days=1), valid_until=NOW+timedelta(days=2))
    contract = make_contract()
    fw.registry.register(sign_contract(contract, key))
    approval = fw.request_contract_approval(auth=AGENT, contract_id='contract', revision=1)
    summary = fw.inspect_approval(auth=PRINCIPAL, approval_id=approval)['contract_summary']
    assert summary['schema_version'] == 'razor-intent-v2'
    assert summary['prohibited_products'] == [{'merchant_id': 'shop', 'sku': 'milk'}]
    fw.decide_approval(auth=PRINCIPAL, approval_id=approval, approve=True)
    return fw, key, contract


def propose_approved(fw, op, sku='rice', quantity=1, revision=1, lines=None):
    req = PurchaseRequest(contract_id='contract', revision=revision, operation_id=op,
        merchant_id='shop', action='payment', lines=lines or ({'sku': sku, 'quantity': quantity},))
    proposal = fw.propose(auth=AGENT, request=req)
    approval = fw.request_transaction_approval(auth=AGENT, operation_id=op)
    reviewed=fw.inspect_approval(auth=PRINCIPAL,approval_id=approval)
    evidence=((reviewed.get('financial_evidence') or {}).get('snapshot') or {}).get('digest')
    fw.decide_approval(auth=PRINCIPAL, approval_id=approval, approve=True,
        expected_digest=reviewed['operation_digest'],expected_evidence_digest=evidence)
    return proposal


def test_v2_rice_allowed_milk_and_unknown_denied_without_effect(setup):
    fw, _, _ = setup
    propose_approved(fw, 'rice-op')
    assert fw.prepare(auth=AGENT, operation_id='rice-op')['reservation_id']
    assert fw.execute(auth=AGENT, operation_id='rice-op')['state'] == 'COMMITTED'
    with pytest.raises(FirewallError, match='authorization_restrictive'):
        fw.propose(auth=AGENT, request=PurchaseRequest(contract_id='contract', revision=1,
            operation_id='milk-op', merchant_id='shop', action='payment',
            lines=({'sku': 'milk', 'quantity': 1},)))
    assert fw.provider.invocation_count(tenant='t') == 1
    assert fw.ledger.quantity_account(tenant='t', contract_id='contract')[0]['committed'] == 1


def test_quantity_contention_and_idempotency(setup):
    fw, _, _ = setup
    propose_approved(fw, 'a', quantity=3)
    propose_approved(fw, 'b', quantity=3)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda op: _prepare_status(fw, op), ('a', 'b')))
    assert sorted(results) == ['insufficient_quantity_authority', 'reserved']
    winner = ('a', 'b')[results.index('reserved')]
    before = fw.ledger.quantity_account(tenant='t', contract_id='contract')[0]
    fw.prepare(auth=AGENT, operation_id=winner)
    after = fw.ledger.quantity_account(tenant='t', contract_id='contract')[0]
    assert before == after and after['reserved'] == 3
    assert fw.provider.invocation_count(tenant='t') == 0


def _prepare_status(fw, op):
    try:
        fw.prepare(auth=AGENT, operation_id=op)
        return 'reserved'
    except LedgerError as exc:
        return str(exc)


def test_duplicate_lines_aggregate_and_explicit_substitute(setup):
    fw, _, _ = setup
    with pytest.raises(FirewallError, match='authorization_restrictive'):
        fw.propose(auth=AGENT, request=PurchaseRequest(contract_id='contract', revision=1,
            operation_id='too-many', merchant_id='shop', action='payment',
            lines=({'sku': 'rice', 'quantity': 3}, {'sku': 'rice', 'quantity': 3})))
    propose_approved(fw, 'substitute', sku='rice-alt')
    fw.prepare(auth=AGENT, operation_id='substitute')
    assert fw.execute(auth=AGENT, operation_id='substitute')['state'] == 'COMMITTED'
    assert fw.provider.invocation_count(tenant='t') == 1


def test_signature_tamper_and_version_confusion(setup):
    fw, key, contract = setup
    signed = sign_contract(contract, key)
    raw = signed.model_dump(mode='json')
    raw['contract']['product_limits'][0]['max_cumulative'] = 6
    with pytest.raises(ValueError, match='invalid contract signature'):
        fw.registry.verify_signature(SignedContract.from_json(json.dumps(raw)))
    raw = signed.model_dump(mode='json')
    raw['envelope_version'] = 'razor-ed25519-v1'
    with pytest.raises(ValidationError):
        SignedContract.from_json(json.dumps(raw))
    with pytest.raises(ValidationError):
        make_contract(schema_version='razor-intent-v1')


def test_v2_missing_items_fail_closed_and_revision_continuity(setup):
    fw, key, old = setup
    base = ProposedAction(contract_id='contract', revision=1, tenant_id='t', principal_id='person',
        agent_id='agent', audience='razor', action='payment', currency='INR', amount_minor=100000,
        merchant_id='shop', beneficiary_id='payee', categories=('grocery',))
    assert 'item_facts_required' in fw.registry.verify_action(base)['failed_constraints']
    propose_approved(fw, 'first', quantity=2)
    fw.prepare(auth=AGENT, operation_id='first')
    fw.execute(auth=AGENT, operation_id='first')
    newer = old.model_copy(update={'revision': 2})
    fw.registry.register(sign_contract(newer, key))
    approval = fw.request_contract_approval(auth=AGENT, contract_id='contract', revision=2)
    fw.decide_approval(auth=PRINCIPAL, approval_id=approval, approve=True)
    propose_approved(fw, 'second', quantity=3, revision=2)
    fw.prepare(auth=AGENT, operation_id='second')
    assert fw.ledger.quantity_account(tenant='t', contract_id='contract')[0]['available'] == 0
    assert _prepare_status(fw, 'second') == 'reserved'
    assert fw.provider.invocation_count(tenant='t') == 1


def test_unknown_alias_category_and_price_are_restrictive(setup):
    fw, _, _ = setup
    with pytest.raises(FirewallError, match='product_unavailable'):
        fw.propose(auth=AGENT, request=PurchaseRequest(contract_id='contract', revision=1,
            operation_id='alias', merchant_id='shop', action='payment',
            lines=({'sku': 'milk-as-rice', 'quantity': 1},)))
    with pytest.raises(FirewallError, match='product_identity_conflict'):
        fw.catalog.provision_product(tenant='t', merchant='shop', sku='milk',
                                     category='rice', price_minor=100000)
    fw.catalog.provision_product(tenant='t', merchant='shop', sku='rice',
                                 category='grocery', price_minor=300000)
    with pytest.raises(FirewallError, match='authorization_restrictive'):
        fw.propose(auth=AGENT, request=PurchaseRequest(contract_id='contract', revision=1,
            operation_id='price', merchant_id='shop', action='payment',
            lines=({'sku': 'rice', 'quantity': 1},)))
    assert fw.provider.invocation_count(tenant='t') == 0


def test_quote_change_and_revocation_block_dispatch(setup):
    fw, _, _ = setup
    propose_approved(fw, 'quote')
    fw.prepare(auth=AGENT, operation_id='quote')
    fw.catalog.provision_product(tenant='t', merchant='shop', sku='rice',
                                 category='grocery', price_minor=110000)
    with pytest.raises(FirewallError, match='authoritative_quote_changed'):
        fw.execute(auth=AGENT, operation_id='quote')
    propose_approved(fw, 'revoked')
    fw.prepare(auth=AGENT, operation_id='revoked')
    fw.registry.transition(tenant='t', contract_id='contract', revision=1, state='revoked')
    with pytest.raises(FirewallError, match='contract_inactive_or_stale'):
        fw.execute(auth=AGENT, operation_id='revoked')
    assert fw.provider.invocation_count(tenant='t') == 0


def test_uncertain_quantity_persists_restart_and_failure_releases(setup):
    fw, _, _ = setup
    propose_approved(fw, 'uncertain', quantity=3)
    fw.prepare(auth=AGENT, operation_id='uncertain')
    ref = fw._provider_ref('t', 'uncertain')
    fw.provider.plan_local_outcome(tenant='t', provider_ref=ref, outcome='unknown')
    assert fw.execute(auth=AGENT, operation_id='uncertain')['state'] == 'OUTCOME_UNKNOWN'
    reopened = LocalFirewall(fw.path, clock=lambda: NOW, risk_evaluator=clear_risk)
    q = reopened.ledger.quantity_account(tenant='t', contract_id='contract')[0]
    assert (q['committed'], q['reserved'], q['uncertain'], q['available']) == (0, 0, 3, 2)
    reopened.provider.resolve_local_unknown(tenant='t', provider_ref=ref, outcome='failure')
    reopened.recover_local()
    q = reopened.ledger.quantity_account(tenant='t', contract_id='contract')[0]
    assert (q['committed'], q['reserved'], q['uncertain'], q['available']) == (0, 0, 0, 5)
    assert reopened.provider.invocation_count(tenant='t') == 1


def test_v1_to_v2_migration_with_unknown_quantity_history_rejected(setup):
    fw, key, v2 = setup
    data = v2.model_dump(exclude={'allowed_products', 'prohibited_products',
                                  'product_limits', 'substitutions'})
    data.update(schema_version='razor-intent-v1', contract_id='legacy', revision=1)
    old = IntentContract.model_validate(data)
    fw.registry.register(sign_contract(old, key))
    action = ProposedAction(contract_id='legacy', revision=1, tenant_id='t', principal_id='person',
        agent_id='agent', audience='razor', action='payment', currency='INR', amount_minor=100000,
        merchant_id='shop', beneficiary_id='payee', categories=('grocery',))
    fw.ledger.reserve(action, operation_id='old-reservation')
    newer = make_contract(contract_id='legacy', revision=2)
    with pytest.raises(ValueError, match='v1_quantity_history_requires_reconstruction'):
        fw.registry.register(sign_contract(newer, key))
    assert fw.provider.invocation_count(tenant='t') == 0
