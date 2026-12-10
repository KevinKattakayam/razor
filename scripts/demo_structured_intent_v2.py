"""Offline-only Structured Intent v2 demonstration. No provider network access."""
from __future__ import annotations

import json
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from authorization import (IntentContractV2, ProductIdentity, ProductLimit,
                           ProductSubstitution, sign_contract)
from execution_firewall import LocalFirewall, PurchaseRequest

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)
PRINCIPAL = ('demo', 'person', 'principal-local-development-secret')
AGENT = ('demo', 'agent', 'agent-local-development-secret-000')


def risk(_):
    return ({'verdict': 'pass', 'risk_score': 0.01, 'evidence': {}}, {'verdict': 'clear'})


def product(sku):
    return ProductIdentity(merchant_id='shop', sku=sku)


def approve_contract(fw, revision):
    approval = fw.request_contract_approval(auth=AGENT, contract_id='family', revision=revision)
    fw.decide_approval(auth=PRINCIPAL, approval_id=approval, approve=True)


def propose(fw, op, sku, quantity=1, revision=1):
    req = PurchaseRequest(contract_id='family', revision=revision, operation_id=op,
        merchant_id='shop', action='payment', lines=({'sku': sku, 'quantity': quantity},))
    fw.propose(auth=AGENT, request=req)
    approval = fw.request_transaction_approval(auth=AGENT, operation_id=op)
    fw.decide_approval(auth=PRINCIPAL, approval_id=approval, approve=True)


def attempt(call):
    try:
        return {'accepted': True, 'result': call()}
    except ValueError as exc:
        return {'accepted': False, 'reason': str(exc)}


def run(path: Path):
    fw = LocalFirewall(path, clock=lambda: NOW, risk_evaluator=risk)
    fw.identities.provision(tenant='demo', subject='person', role='principal',
                            principal='person', secret=PRINCIPAL[2])
    fw.identities.provision(tenant='demo', subject='agent', role='agent',
                            principal='person', secret=AGENT[2])
    fw.catalog.provision_merchant(tenant='demo', merchant='shop', beneficiary='shop-payee')
    for sku in ('rice', 'rice-alt', 'milk'):
        fw.catalog.provision_product(tenant='demo', merchant='shop', sku=sku,
                                     category='grocery', price_minor=100000)
    key = Ed25519PrivateKey.generate()
    fw.registry.provision_key(tenant='demo', issuer='local-issuer', key_id='ephemeral',
        public_key=key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw),
        valid_from=NOW-timedelta(days=1), valid_until=NOW+timedelta(days=2))
    rice, alt, milk = product('rice'), product('rice-alt'), product('milk')
    contract = IntentContractV2(schema_version='razor-intent-v2', contract_id='family', revision=1,
        issuer_id='local-issuer', key_id='ephemeral', tenant_id='demo', principal_id='person',
        agent_id='agent', audience='razor', issued_at=NOW-timedelta(minutes=1),
        not_before=NOW-timedelta(minutes=1), expires_at=NOW+timedelta(days=1),
        currency='INR', max_amount_minor=600000, max_cumulative_minor=1000000,
        allowed_actions=('payment',), allowed_merchants=('shop',),
        allowed_beneficiaries=('shop-payee',), allowed_categories=('grocery',),
        objective='Buy rice only', exclusions=('milk',), allowed_products=(rice,),
        prohibited_products=(milk,), product_limits=(
            ProductLimit(product=rice, max_per_operation=5, max_cumulative=5,
                         max_unit_price_minor=100000),
            ProductLimit(product=alt, max_per_operation=5, max_cumulative=5,
                         max_unit_price_minor=100000)),
        substitutions=(ProductSubstitution(source=rice, substitute=alt),))
    fw.registry.register(sign_contract(contract, key))
    approve_contract(fw, 1)
    propose(fw, 'rice-ok', 'rice')
    fw.prepare(auth=AGENT, operation_id='rice-ok')
    rice_result = fw.execute(auth=AGENT, operation_id='rice-ok')
    count_after_rice = fw.provider.invocation_count(tenant='demo')
    milk_result = attempt(lambda: fw.propose(auth=AGENT, request=PurchaseRequest(
        contract_id='family', revision=1, operation_id='milk-denied', merchant_id='shop',
        action='payment', lines=({'sku': 'milk', 'quantity': 1},))))
    count_after_milk = fw.provider.invocation_count(tenant='demo')
    propose(fw, 'three-a', 'rice', 3)
    propose(fw, 'three-b', 'rice', 3)
    with ThreadPoolExecutor(max_workers=2) as pool:
        contention = list(pool.map(lambda op: attempt(
            lambda: fw.prepare(auth=AGENT, operation_id=op)), ('three-a', 'three-b')))
    winner = ('three-a', 'three-b')[next(i for i, x in enumerate(contention) if x['accepted'])]
    reservation = fw.inspect(auth=AGENT, operation_id=winner)['reservation_id']
    fw.ledger.transition(tenant='demo', reservation_id=reservation, target='RELEASED')
    duplicate_lines = attempt(lambda: fw.propose(auth=AGENT, request=PurchaseRequest(
        contract_id='family', revision=1, operation_id='duplicate-lines', merchant_id='shop',
        action='payment', lines=({'sku': 'rice', 'quantity': 3}, {'sku': 'rice', 'quantity': 3}))))
    alias = attempt(lambda: fw.propose(auth=AGENT, request=PurchaseRequest(
        contract_id='family', revision=1, operation_id='alias', merchant_id='shop',
        action='payment', lines=({'sku': 'milk-as-rice', 'quantity': 1},))))
    propose(fw, 'substitute-ok', 'rice-alt')
    fw.prepare(auth=AGENT, operation_id='substitute-ok')
    substitute_result = fw.execute(auth=AGENT, operation_id='substitute-ok')
    count_after_substitute = fw.provider.invocation_count(tenant='demo')
    revision = contract.model_copy(update={'revision': 2})
    fw.registry.register(sign_contract(revision, key))
    approve_contract(fw, 2)
    quantity_after_revision = fw.ledger.quantity_account(tenant='demo', contract_id='family')
    propose(fw, 'uncertain', 'rice', 2, revision=2)
    fw.prepare(auth=AGENT, operation_id='uncertain')
    ref = fw._provider_ref('demo', 'uncertain')
    fw.provider.plan_local_outcome(tenant='demo', provider_ref=ref, outcome='unknown')
    uncertain_result = fw.execute(auth=AGENT, operation_id='uncertain')
    reopened = LocalFirewall(path, clock=lambda: NOW, risk_evaluator=risk)
    uncertain_quantities = reopened.ledger.quantity_account(tenant='demo', contract_id='family')
    replay = reopened.execute(auth=AGENT, operation_id='uncertain')
    modified_retry = attempt(lambda: reopened.propose(auth=AGENT, request=PurchaseRequest(
        contract_id='family', revision=2, operation_id='uncertain', merchant_id='shop',
        action='payment', lines=({'sku': 'rice', 'quantity': 3},))))
    return {'classification': 'offline_local_simulation', 'rice_state': rice_result['state'],
        'rice_effects': count_after_rice, 'milk': milk_result, 'milk_effects': count_after_milk,
        'quantity_contention': [{'accepted': x['accepted'], 'reason': x.get('reason')}
                                for x in contention], 'duplicate_lines': duplicate_lines,
        'alias': alias, 'substitute_state': substitute_result['state'],
        'substitute_effects': count_after_substitute,
        'revision_quantity_account': quantity_after_revision,
        'uncertain_state': uncertain_result['state'],
        'uncertain_quantity_account_after_restart': uncertain_quantities,
        'replay_state': replay['state'], 'modified_retry': modified_retry,
        'final_unique_effects': reopened.provider.invocation_count(tenant='demo'),
        'actual_external_execution_authorized': False}


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='razor-v2-demo-') as directory:
        print(json.dumps(run(Path(directory) / 'local.sqlite'), indent=2, sort_keys=True))
