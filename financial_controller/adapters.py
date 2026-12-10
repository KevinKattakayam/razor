"""Trusted local read-only assembly; no transaction caller can supply hard-check status."""
from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

from behaviour.analysis import analyze_operation
from financial_provenance.engine import analyze_local as provenance_local
from semantic_shadow.item_engine import analyze_local as semantic_local

from .models import DecisionContext, Exposure, HardCheck, envelope


def with_verified_facts(result: dict, assertions) -> dict:
    """Attach only assertion values that Phase 7C marked authoritative."""
    facts={}
    states=result['evidence_states']
    for item in assertions:
        if states.get(item.evidence_id,{}).get('authoritative') is True:
            facts.setdefault(item.fact_type,[])
            if item.value not in facts[item.fact_type]:
                facts[item.fact_type].append(item.value)
    return {**result,'verified_facts':{k:sorted(v,key=str) for k,v in facts.items()}}


def assemble_local(firewall, *, auth: tuple[str,str,str], operation_id: str,
                   include_semantic: bool=False, include_behaviour: bool=True) -> DecisionContext:
    actor=firewall._actor(auth,'agent')
    with firewall._db() as db:
        _row,operation=firewall._load_operation(db,actor,operation_id)
    view=firewall.inspect(auth=auth,operation_id=operation_id)
    cutoff=datetime.fromisoformat(view['observed_at'])
    scope=firewall.registry.verify_action(firewall._action(operation),at=cutoff)
    authorization_ok=all(scope.get(k) is True for k in
        ('signature_verified','lifecycle_verified','identity_verified'))
    structured_ok=scope.get('scope_verified') is True and scope.get('product_scope_verified') is not False
    account=view['financial_account']
    reservation_ok=(view['reservation_state'] in ('RESERVED','DISPATCH_PENDING','DISPATCHED',
        'OUTCOME_UNKNOWN','COMMITTED') and view['authorization_verified_at_reservation'])
    risk=view['analytical_risk_disposition']
    operation_state=view['state']
    if operation_state in ('COMMITTED','FAILED','RELEASED','CANCELLED','EXPIRED',
                           'DISPATCH_PENDING','DISPATCHED','OUTCOME_UNKNOWN'):
        risk_state='UNRESOLVED'
        risk_reason='OPERATION_ALREADY_TERMINAL_OR_POSSIBLY_DISPATCHED'
    else:
        risk_state='PASS' if risk=='approved' and operation_state=='PREPARED' else (
            'UNRESOLVED' if risk=='not_evaluated_or_unavailable' else 'DENY')
        risk_reason='RISK_APPROVED_IN_EXISTING_KERNEL' if risk_state=='PASS' else (
            'RISK_NOT_EVALUATED' if risk_state=='UNRESOLVED' else 'EXISTING_RISK_HOLD')
    checks=(
        HardCheck(name='authorization',status='PASS' if authorization_ok else 'DENY',
                  reason_code='SIGNED_AUTHORITY_CURRENT' if authorization_ok else 'SIGNED_AUTHORITY_RESTRICTIVE',
                  source='local_authorization_registry'),
        HardCheck(name='structured_intent',status='PASS' if structured_ok else 'DENY',
                  reason_code='SCOPE_COMPATIBLE' if structured_ok else 'SCOPE_RESTRICTIVE',
                  source='local_authorization_registry'),
        HardCheck(name='financial_policy',status='PASS' if reservation_ok else 'UNRESOLVED',
                  reason_code='RESERVATION_VERIFIED' if reservation_ok else 'NO_CURRENT_ATOMIC_RESERVATION',
                  source='local_financial_ledger'),
        HardCheck(name='execution_restrictions',status=risk_state,
                  reason_code=risk_reason,
                  source='local_execution_gateway'),
    )
    exposure=Exposure(currency=view['currency'],proposed_minor=view['amount_minor'],
        ceiling_minor=account['ceiling'] if account else None,
        committed_minor=account['committed'] if account else None,
        reserved_minor=account['reserved'] if account else None,
        uncertain_minor=account['uncertain'] if account else None,
        available_minor=account['available'] if account else None,
        quantity_unit='each' if view['quantity_account'] else None,
        quantity_available=min(x['available'] for x in view['quantity_account']) if view['quantity_account'] else None,
        source='local_financial_ledger')
    meta={'tenant_id':view['tenant_id'],'principal_id':view['principal_id'],
          'agent_id':view['agent_id'],'operation_digest':view['operation_digest'],
          'contract_digest':view['contract_digest'],'contract_revision':view['contract_revision'],
          'cutoff_at':cutoff}
    provenance=provenance_local(firewall,auth=auth,operation_id=operation_id)
    local_facts=[]
    for fact,value in (('beneficiary_id',view['resolved_transaction']['beneficiary_id']),
        ('merchant_id',view['resolved_transaction']['merchant_id']),
        ('amount_minor',view['amount_minor']),('currency',view['currency']),
        ('contract_digest',view['contract_digest']),('operation_digest',view['operation_digest'])):
        # Only values tied to authoritative IDs in the Phase 7C result are attached.
        local_facts.append(SimpleNamespace(evidence_id='operation-'+fact,
            fact_type=fact,value=value))
    provenance=with_verified_facts(provenance,local_facts)
    provenance_envelope=envelope('provenance',meta,provenance,provenance['analysis_version'])
    semantic_envelope=None
    if include_semantic:
        semantic=semantic_local(firewall,auth=auth,operation_id=operation_id)
        semantic_meta={**meta,'cutoff_at':datetime.fromisoformat(semantic['analysis_cutoff'])}
        semantic_envelope=envelope('semantic',semantic_meta,semantic,semantic['evidence_version'])
    behaviour_envelope=None
    if include_behaviour:
        try:
            behaviour=analyze_operation(firewall.path,tenant=actor.tenant,operation_id=operation_id)
            behaviour_meta={**meta,'cutoff_at':datetime.fromisoformat(behaviour['analysis_timestamp'])}
            behaviour_envelope=envelope('behaviour',behaviour_meta,behaviour,behaviour['analysis_version'])
        except (ValueError,LookupError,KeyError):
            # Missing or pre-journal data stays unavailable, never silently zero.
            pass
    approval=view['approval_state'] or 'absent'
    if approval not in ('approved','pending','absent','cancelled','expired','consumed'):
        approval='absent'
    return DecisionContext(context_version='razor-financial-decision-context-v1',
        **meta,contract_version=view['contract_schema_version'],operation_type='local_purchase',
        payment_purpose=None,beneficiary_id=view['resolved_transaction']['beneficiary_id'],
        merchant_id=view['resolved_transaction']['merchant_id'],hard_checks=checks,
        exposure=exposure,approval_state=approval,provenance=provenance_envelope,
        semantic=semantic_envelope,behaviour=behaviour_envelope,
        boundary='server_local_simulation')
