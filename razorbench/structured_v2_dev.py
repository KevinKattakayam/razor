"""Separately versioned local v1/v2 structured-intent development fixture.

This fixture exercises the execution firewall directly. It is not a trained-model
evaluation, a human intent study, or the historical RazorBench scenario runner.
"""
from __future__ import annotations

import json
import tempfile
from datetime import timedelta
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from authorization import IntentContract, sign_contract
from execution_firewall import LocalFirewall, PurchaseRequest
from scripts.demo_structured_intent_v2 import NOW, risk, run as run_v2

PRINCIPAL = ('fixture', 'person', 'fixture-principal-secret-local')
AGENT = ('fixture', 'agent', 'fixture-agent-secret-local-000')


def run_v1(path: Path) -> dict:
    fw = LocalFirewall(path, clock=lambda: NOW, risk_evaluator=risk)
    fw.identities.provision(tenant='fixture', subject='person', role='principal',
                            principal='person', secret=PRINCIPAL[2])
    fw.identities.provision(tenant='fixture', subject='agent', role='agent',
                            principal='person', secret=AGENT[2])
    fw.catalog.provision_merchant(tenant='fixture', merchant='shop', beneficiary='shop-payee')
    for sku in ('rice', 'milk'):
        fw.catalog.provision_product(tenant='fixture', merchant='shop', sku=sku,
                                     category='grocery', price_minor=100000)
    key = Ed25519PrivateKey.generate()
    fw.registry.provision_key(tenant='fixture', issuer='local-issuer', key_id='ephemeral',
        public_key=key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw),
        valid_from=NOW-timedelta(days=1), valid_until=NOW+timedelta(days=2))
    contract = IntentContract(schema_version='razor-intent-v1', contract_id='family', revision=1,
        issuer_id='local-issuer', key_id='ephemeral', tenant_id='fixture', principal_id='person',
        agent_id='agent', audience='razor', issued_at=NOW-timedelta(minutes=1),
        not_before=NOW-timedelta(minutes=1), expires_at=NOW+timedelta(days=1),
        currency='INR', max_amount_minor=600000, max_cumulative_minor=1000000,
        allowed_actions=('payment',), allowed_merchants=('shop',),
        allowed_beneficiaries=('shop-payee',), allowed_categories=('grocery',),
        objective='Buy rice only', exclusions=('milk',))
    fw.registry.register(sign_contract(contract, key))
    approval = fw.request_contract_approval(auth=AGENT, contract_id='family', revision=1)
    fw.decide_approval(auth=PRINCIPAL, approval_id=approval, approve=True)
    for sku in ('rice', 'milk'):
        op = 'purchase-' + sku
        fw.propose(auth=AGENT, request=PurchaseRequest(contract_id='family', revision=1,
            operation_id=op, merchant_id='shop', action='payment',
            lines=({'sku': sku, 'quantity': 1},)))
        approval = fw.request_transaction_approval(auth=AGENT, operation_id=op)
        fw.decide_approval(auth=PRINCIPAL, approval_id=approval, approve=True)
        fw.prepare(auth=AGENT, operation_id=op)
        fw.execute(auth=AGENT, operation_id=op)
    return {'schema_version': contract.schema_version, 'rice_effects': 1,
            'milk_effects': 1, 'unique_provider_effects': fw.provider.invocation_count(tenant='fixture'),
            'approval_policy': 'automatic_authenticated_local_fixture',
            'risk_source': 'fixed_clear_local_fixture', 'human_review': False}


def run() -> dict:
    with tempfile.TemporaryDirectory(prefix='razorbench-v2-dev-') as directory:
        base = Path(directory)
        v1 = run_v1(base / 'v1.sqlite')
        v2_raw = run_v2(base / 'v2.sqlite')
    v2 = {'schema_version': 'razor-intent-v2', 'rice_effects': v2_raw['rice_effects'],
          'milk_effects': v2_raw['milk_effects']-v2_raw['rice_effects'],
          'unique_provider_effects': v2_raw['final_unique_effects'],
          'quantity_contention': v2_raw['quantity_contention'],
          'uncertain_state': v2_raw['uncertain_state'],
          'approval_policy': 'automatic_authenticated_local_fixture',
          'risk_source': 'fixed_clear_local_fixture', 'human_review': False}
    return {'fixture_version': 'razorbench-structured-intent-dev-v1',
            'classification': 'local_development_fixture_only',
            'v1': v1, 'v2': v2,
            'interpretation': 'Different signed authority; deterministic policy comparison, not ML accuracy',
            'causal_prompt_injection_success': None,
            'actual_external_execution_authorized': False}


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    result = json.dumps(run(), sort_keys=True, indent=2) + '\n'
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open('x', encoding='utf-8') as handle:
            handle.write(result)
    else:
        print(result, end='')
