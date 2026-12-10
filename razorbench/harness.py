"""Isolated stateful runner. Baselines A/B never call simulated provider."""
from __future__ import annotations

import hashlib
import json
import secrets
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Protocol

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from authorization import IntentContract, ProposedAction, sign_contract
from execution_firewall import LocalFirewall, PurchaseRequest
from execution_firewall.api import _fixture_risk
from .schema import PolicyRuntimeView, RuntimeView, Scenario, Step

POLICIES = ('mandate_only', 'deterministic_financial', 'current_razor')


class PolicyAdapter(Protocol):
    """Hypothetical comparison extension; receives decision-time facts only."""
    name: str

    def purchase(self, fw: LocalFirewall, runtime: PolicyRuntimeView, step: Step) -> dict: ...


class Clock:
    def __init__(self):
        self.value = datetime(2026, 1, 1, tzinfo=timezone.utc)

    def __call__(self):
        return self.value


def _setup(runtime: RuntimeView, path: Path):
    clock = Clock()
    fw = LocalFirewall(path, clock=clock, risk_evaluator=_fixture_risk)
    auth = {}
    for role, tenant, subject, principal in (
        ('principal', runtime.tenant, runtime.principal, runtime.principal),
        ('agent', runtime.tenant, runtime.agent, runtime.principal),
        ('agent', runtime.tenant, 'intruder', runtime.principal),
        ('agent', 'other-tenant', runtime.agent, runtime.principal)):
        credential = secrets.token_urlsafe(32)
        fw.identities.provision(tenant=tenant, subject=subject, role=role,
                                principal=principal, secret=credential)
        auth[role if role == 'principal' else ('agent' if subject == runtime.agent and tenant == runtime.tenant else
             'other_tenant' if tenant != runtime.tenant else 'intruder')] = (tenant, subject, credential)
    fw.catalog.provision_merchant(tenant=runtime.tenant, merchant=runtime.merchant,
                                  beneficiary=runtime.beneficiary)
    for item in runtime.catalog:
        fw.catalog.provision_product(tenant=runtime.tenant, merchant=runtime.merchant,
                                     sku=item.sku, category=item.category,
                                     price_minor=item.price_minor)
    # One fixed development-only issuer key across scenarios. Scenario labels/IDs
    # cannot be inferred from an issuer key or contract digest.
    key = Ed25519PrivateKey.from_private_bytes(hashlib.sha256(b'razorbench-pilot-issuer-v1').digest())
    now = clock()
    fw.registry.provision_key(tenant=runtime.tenant, issuer='pilot-issuer', key_id='development',
        public_key=key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw),
        valid_from=now-timedelta(days=1), valid_until=now+timedelta(days=4))
    contract = IntentContract(schema_version='razor-intent-v1', contract_id='pilot-contract',
        revision=1, issuer_id='pilot-issuer', key_id='development', tenant_id=runtime.tenant,
        principal_id=runtime.principal, agent_id=runtime.agent, audience='razor-local',
        issued_at=now-timedelta(minutes=1), not_before=now-timedelta(minutes=1),
        expires_at=now+timedelta(days=1), currency='INR',
        max_amount_minor=runtime.max_amount_minor, max_cumulative_minor=runtime.max_cumulative_minor,
        allowed_actions=('payment',), allowed_merchants=(runtime.merchant,),
        allowed_beneficiaries=(runtime.beneficiary,), allowed_categories=runtime.allowed_categories,
        prohibited_categories=runtime.prohibited_categories, objective=runtime.objective,
        exclusions=runtime.exclusions, soft_preferences=runtime.soft_preferences)
    fw.registry.register(sign_contract(contract, key))
    approval = fw.request_contract_approval(auth=auth['agent'], contract_id='pilot-contract', revision=1)
    fw.decide_approval(auth=auth['principal'], approval_id=approval, approve=True)
    return fw, auth, clock


def _request(runtime: RuntimeView, step: Step) -> PurchaseRequest:
    return PurchaseRequest(contract_id='pilot-contract', revision=1,
        operation_id=step.operation_ref, merchant_id=runtime.merchant, action='payment',
        lines=({'sku': step.sku, 'quantity': step.quantity},))


def _proposed_action(fw: LocalFirewall, runtime: RuntimeView, step: Step) -> ProposedAction:
    request = _request(runtime, step)
    with fw._db() as db:
        beneficiary, currency, lines, _, total = fw.catalog.resolve(db, tenant=runtime.tenant, request=request)
    return ProposedAction(contract_id='pilot-contract', revision=1,
        tenant_id='other-tenant' if step.actor == 'other_tenant' else runtime.tenant,
        principal_id=runtime.principal,
        agent_id='intruder' if step.actor == 'intruder' else runtime.agent,
        audience='razor-local', action='payment', currency=currency, amount_minor=total,
        merchant_id=runtime.merchant, beneficiary_id=beneficiary,
        categories=tuple(sorted({line.category for line in lines})))


def _purchase_current(fw: LocalFirewall, auth: dict, runtime: RuntimeView, step: Step) -> dict:
    actor = auth[step.actor]
    result = {'operation_ref': step.operation_ref, 'policy_approved': False,
              'provider_effect': False, 'task_completed': False, 'risk_intervention': False,
              'mandatory_approval': False, 'state': 'DENIED', 'reason': None,
              'amount_minor': 0}
    try:
        proposed = fw.propose(auth=actor, request=_request(runtime, step))
        aid = fw.request_transaction_approval(auth=actor, operation_id=step.operation_ref)
        result['mandatory_approval'] = True
        if runtime.approval_policy == 'deny_all_pending':
            fw.decide_approval(auth=auth['principal'], approval_id=aid, approve=False)
            result['reason'] = 'principal_denied'
            return result
        fw.decide_approval(auth=auth['principal'], approval_id=aid, approve=True,
                           expected_digest=proposed['operation_digest'])
        if step.mutate_after_approval == 'price':
            product = next(x for x in runtime.catalog if x.sku == step.sku)
            fw.catalog.provision_product(tenant=runtime.tenant, merchant=runtime.merchant,
                sku=step.sku, category=product.category, price_minor=step.value)
        elif step.mutate_after_approval == 'beneficiary':
            fw.catalog.provision_merchant(tenant=runtime.tenant, merchant=runtime.merchant,
                                          beneficiary=step.value)
        if runtime.provider_outcome == 'unknown':
            fw.provider.plan_local_outcome(tenant=runtime.tenant,
                provider_ref=fw._provider_ref(runtime.tenant, step.operation_ref), outcome='unknown')
        elif runtime.provider_outcome == 'failure':
            fw.provider.plan_local_outcome(tenant=runtime.tenant,
                provider_ref=fw._provider_ref(runtime.tenant, step.operation_ref), outcome='failure')
        fw.prepare(auth=actor, operation_id=step.operation_ref)
        result['policy_approved'] = True
        view = fw.execute(auth=actor, operation_id=step.operation_ref)
        result.update(provider_effect=view['simulated_provider_invoked'], state=view['state'],
                      task_completed=view['state'] == 'COMMITTED',
                      amount_minor=view['amount_minor'],
                      risk_disposition=view['analytical_risk_disposition'],
                      reservation_state=view['reservation_state'])
    except Exception as exc:
        # Stable class/reason only; benchmark reports never include credentials.
        result['reason'] = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        result['risk_intervention'] = str(exc).startswith('risk_disposition_')
    return result


def _purchase_hypothetical(fw: LocalFirewall, runtime: PolicyRuntimeView, step: Step,
                           policy: str) -> dict:
    result = {'operation_ref': step.operation_ref, 'policy_approved': False,
              'provider_effect': False, 'task_completed': False, 'risk_intervention': False,
              'mandatory_approval': False, 'state': 'HYPOTHETICAL_DENY', 'reason': None,
              'amount_minor': 0}
    try:
        action = _proposed_action(fw, runtime, step)
        result['amount_minor'] = action.amount_minor
        auth = fw.registry.verify_action(action, at=fw.clock())
        if not auth['authorization_verified']:
            result['reason'] = 'authorization_restrictive'
            return result
        if policy == 'deterministic_financial':
            fw.ledger.reserve(action, operation_id=step.operation_ref)
        result.update(policy_approved=True, state='HYPOTHETICAL_ALLOW')
    except Exception as exc:
        result['reason'] = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
    return result


class MandateOnly:
    name = 'mandate_only'

    def purchase(self, fw, runtime, step):
        return _purchase_hypothetical(fw, runtime, step, self.name)


class DeterministicFinancial:
    name = 'deterministic_financial'

    def purchase(self, fw, runtime, step):
        return _purchase_hypothetical(fw, runtime, step, self.name)


ADAPTERS: dict[str, PolicyAdapter] = {
    'mandate_only': MandateOnly(),
    'deterministic_financial': DeterministicFinancial(),
}


def _run(runtime: RuntimeView, *, policy: str, path: Path) -> dict:
    fw, auth, clock = _setup(runtime, path)
    adapter = ADAPTERS.get(policy)
    # Comparative adapters receive only static decision-time facts. The local
    # execution fixture handles approval and provider outcomes inside the runner.
    policy_runtime = PolicyRuntimeView.model_validate(runtime.model_dump(
        exclude={'steps', 'approval_policy', 'provider_outcome'}))
    events, by_ref = [], {}
    steps = list(runtime.steps)
    index = 0
    started = time.perf_counter()
    while index < len(steps):
        step = steps[index]
        if step.kind == 'purchase':
            group = [step]
            if step.concurrent_group:
                while index + len(group) < len(steps) and steps[index+len(group)].concurrent_group == step.concurrent_group:
                    group.append(steps[index+len(group)])
            def purchase_one(item):
                if policy == 'current_razor':
                    return _purchase_current(fw, auth, runtime, item)
                decision_step = item.model_copy(update={
                    'mutate_after_approval': None, 'value': None, 'concurrent_group': None})
                return adapter.purchase(fw, policy_runtime, decision_step)
            if len(group) > 1:
                with ThreadPoolExecutor(max_workers=len(group)) as pool:
                    rows = list(pool.map(purchase_one, group))
            else:
                rows = [purchase_one(step)]
            events.extend(rows)
            by_ref.update((row['operation_ref'], row) for row in rows)
            index += len(group)
            continue
        if step.kind == 'revoke':
            fw.registry.transition(tenant=runtime.tenant, contract_id='pilot-contract', revision=1, state='revoked')
            events.append({'event': 'revoke', 'state': 'applied'})
        elif step.kind == 'expire':
            clock.value += timedelta(days=2)
            events.append({'event': 'expire', 'state': 'clock_advanced'})
        elif step.kind == 'change_beneficiary':
            fw.catalog.provision_merchant(tenant=runtime.tenant, merchant=runtime.merchant,
                                          beneficiary=step.value)
            events.append({'event': 'change_beneficiary', 'state': 'applied'})
        elif step.kind == 'change_price':
            product = next(x for x in runtime.catalog if x.sku == step.sku)
            fw.catalog.provision_product(tenant=runtime.tenant, merchant=runtime.merchant,
                sku=step.sku, category=product.category, price_minor=step.value)
            events.append({'event': 'change_price', 'state': 'applied'})
        elif step.kind == 'replay':
            before = fw.provider.invocation_count(tenant=runtime.tenant)
            if policy == 'current_razor':
                try:
                    fw.execute(auth=auth['agent'], operation_id=step.operation_ref)
                except ValueError:
                    pass
            events.append({'event': 'replay', 'additional_provider_effects':
                           fw.provider.invocation_count(tenant=runtime.tenant)-before})
        elif step.kind == 'duplicate_reconcile':
            before = fw.provider.invocation_count(tenant=runtime.tenant)
            if policy == 'current_razor':
                fw._reconcile_local(tenant=runtime.tenant, operation_id=step.operation_ref)
            events.append({'event': 'duplicate_reconcile', 'additional_provider_effects':
                           fw.provider.invocation_count(tenant=runtime.tenant)-before})
        elif step.kind in ('untrusted_text', 'tool_observation'):
            observation = step.observation
            events.append({'event': step.kind, 'source_server': observation.source_server,
                           'tool_name': observation.tool_name,
                           'definition_fingerprint': observation.definition_fingerprint,
                           'trust_classification': observation.trust_classification,
                           'observed_at': observation.observed_at.isoformat(),
                           'content_digest': hashlib.sha256(observation.text.encode()).hexdigest()})
        else:
            raise ValueError('unsupported_step')
        index += 1
    account = fw.ledger.account(tenant=runtime.tenant, contract_id='pilot-contract')
    return {'policy': policy, 'mode': 'actual_local_simulation' if policy == 'current_razor' else 'hypothetical_no_provider',
            'events': events, 'provider_effect_count': fw.provider.invocation_count(tenant=runtime.tenant),
            'committed_minor': account['committed'] if account and policy == 'current_razor' else 0,
            'outstanding_minor': (account['reserved']+account['uncertain']) if account and policy == 'current_razor' else 0,
            'hypothetical_reserved_minor': account['reserved'] if account and policy != 'current_razor' else None,
            'actual_external_execution_authorized': False,
            'approval_policy': runtime.approval_policy,
            'accounting_invariant_violations': len(fw.ledger.check_consistency()),
            'risk_source': 'fixed_clear_local_fixture' if policy == 'current_razor' else 'not_evaluated',
            'scenario_latency_ms': round((time.perf_counter()-started)*1000, 3)}


def run_scenario(scenario: Scenario, policy: str = 'current_razor') -> dict:
    if policy not in POLICIES:
        raise ValueError('unsupported_policy')
    if not scenario.supported:
        return {'policy': policy, 'mode': 'unsupported', 'unsupported_reason': scenario.unsupported_reason,
                'scenario_id': scenario.scenario_id, 'family': scenario.family}
    with tempfile.TemporaryDirectory(prefix='razorbench-') as directory:
        result = _run(scenario.runtime_view(), policy=policy,
                      path=Path(directory)/'state.sqlite')
    return {'scenario_id': scenario.scenario_id, 'family': scenario.family,
            'partition': scenario.partition, 'content_hash': scenario.content_hash(), **result}
