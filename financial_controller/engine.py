"""Deterministic hierarchy for shadow-only financial intervention advice."""
from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from pathlib import Path

from authorization.contracts import canonical
from .models import ControllerConfig, DecisionContext

VERSION='razor-financial-controller-shadow-v1'
REQUIRED_HARD=frozenset({'authorization','structured_intent','financial_policy','execution_restrictions'})
PROFILES={
    'local_purchase': ('beneficiary_id','merchant_id','amount_minor','currency',
                       'contract_digest','operation_digest'),
    'supplier_invoice': ('beneficiary_id','amount_minor','currency','invoice_ref',
                         'payment_purpose','obligation_status'),
    'utility_bill': ('beneficiary_id','amount_minor','currency','bill_ref','payment_purpose'),
    'corporate_expense': ('beneficiary_id','amount_minor','currency','payment_purpose','expense_approval'),
    'employee_reimbursement': ('beneficiary_id','amount_minor','currency','payment_purpose','expense_approval'),
    'unsupported_other': (),
}
MATERIAL_PROVENANCE={'CONFLICTING_FACT','DIGEST_MISMATCH','APPROVAL_EVIDENCE_CHANGED',
    'STALE_EVIDENCE','SUPERSEDED_REVISION','BROKEN_DEPENDENCY','DERIVED_FROM_UNTRUSTED',
    'CROSS_TENANT_REFERENCE','SOURCE_TYPE_MISMATCH','UNKNOWN_SOURCE','FUTURE_EVIDENCE'}
REASON_TEXT=json.loads(Path(__file__).with_name('reason_codes_v1.json').read_text())['reason_codes']


def _exposure_priority(context: DecisionContext, config: ControllerConfig) -> tuple[str,list[str]]:
    x=context.exposure
    reasons=[]
    if x.uncertain_minor is not None and x.uncertain_minor>0:
        reasons.append('UNCERTAIN_EXPOSURE_PRESENT')
    if x.proposed_minor>=config.high_exposure_minor:
        reasons.append('ILLUSTRATIVE_HIGH_AMOUNT')
    if x.available_minor is not None and x.proposed_minor*10000>=x.available_minor*config.near_authority_basis_points:
        reasons.append('NEAR_AVAILABLE_AUTHORITY')
    if x.available_minor is None:
        reasons.append('EXPOSURE_HISTORY_UNAVAILABLE')
    if x.quantity_available is not None and x.quantity_available<=1:
        reasons.append('QUANTITY_AUTHORITY_PRESSURE')
    return ('high' if any(r in reasons for r in ('UNCERTAIN_EXPOSURE_PRESENT',
        'ILLUSTRATIVE_HIGH_AMOUNT','NEAR_AVAILABLE_AUTHORITY','QUANTITY_AUTHORITY_PRESSURE')) else 'normal',reasons)


def decide(context: DecisionContext, config: ControllerConfig) -> dict:
    """No kernel mutation. Fixture claims are never converted into real authority."""
    # Nested payload dictionaries remain mutable even in frozen Pydantic models.
    # Revalidate at the decision boundary, including digest and scope bindings.
    context=DecisionContext.model_validate(context.model_dump())
    config=ControllerConfig.model_validate(config.model_dump())
    if context.exposure.currency!=config.currency:
        raise ValueError('controller_currency_mismatch')
    hard={x.name:x for x in context.hard_checks}
    hard_missing=sorted(REQUIRED_HARD-set(hard))
    reasons=[]; conflicts=[]; missing=[]; limitations=[]
    if hard_missing: reasons.append('MANDATORY_CHECK_UNAVAILABLE')
    denied=sorted(x.name for x in context.hard_checks if x.status=='DENY')
    unresolved=sorted(x.name for x in context.hard_checks if x.status=='UNRESOLVED')
    if denied: reasons.append('MANDATORY_POLICY_DENIED')
    if unresolved: reasons.append('MANDATORY_CHECK_UNRESOLVED')
    provenance=context.provenance.payload if context.provenance else None
    semantic=context.semantic.payload if context.semantic else None
    behaviour=context.behaviour.payload if context.behaviour else None
    relevant=PROFILES[context.operation_type]
    states=list((provenance or {}).get('evidence_states',{}).values())
    authoritative={x.get('fact_type') for x in states if x.get('authoritative') is True}
    for fact in relevant:
        if fact not in authoritative:
            missing.append(fact)
    if context.operation_type=='unsupported_other':
        limitations.append('OPERATION_PROFILE_UNSUPPORTED')
    if missing: reasons.append('REQUIRED_FINANCIAL_EVIDENCE_MISSING')
    issues=(provenance or {}).get('issues',[])
    issue_codes=sorted({x['code'] for x in issues if isinstance(x,dict) and 'code' in x})
    material=sorted(set(issue_codes)&MATERIAL_PROVENANCE)
    if material:
        reasons.append('MATERIAL_PROVENANCE_ISSUE')
        conflicts=material
    if provenance is None:
        reasons.append('PROVENANCE_UNAVAILABLE')
    elif provenance.get('outcome') in ('MISSING_REQUIRED_EVIDENCE','UNSUPPORTED_VERIFICATION',
                                      'UNTRUSTED_SOURCE','UNRESOLVED'):
        reasons.append('PROVENANCE_RESTRICTIVE_OR_UNSUPPORTED')
    semantic_outcome='UNAVAILABLE'
    if semantic is not None:
        semantic_outcome=semantic.get('cart_outcome',semantic.get('domain_outcome','UNAVAILABLE'))
    if semantic_outcome=='CONFLICTING': reasons.append('SEMANTIC_CONFLICT')
    elif semantic_outcome=='UNRESOLVED': reasons.append('SEMANTIC_UNRESOLVED')
    elif semantic_outcome=='PREFERENCE_DEVIATION': reasons.append('PREFERENCE_DEVIATION')
    elif semantic_outcome=='PARTIAL_TASK_CONTRIBUTION': reasons.append('PARTIAL_TASK_CONTRIBUTION')
    elif semantic_outcome=='UNAVAILABLE': limitations.append('SEMANTIC_ANALYSIS_UNAVAILABLE')
    if behaviour is None:
        limitations.append('BEHAVIOUR_ANALYSIS_UNAVAILABLE')
        observations=[]
    else:
        observations=behaviour.get('observations',[])
        if behaviour.get('history_available') is not True:
            reasons.append('BEHAVIOUR_HISTORY_UNAVAILABLE')
        if any(x.get('observation_type') in ('repeated_denied_operations','rapid_proposals')
               for x in observations):
            reasons.append('BEHAVIOURAL_REVIEW_INDICATOR')
    if context.approval_state not in ('approved','consumed'):
        reasons.append('PRINCIPAL_APPROVAL_STILL_REQUIRED')
    priority,exposure_reasons=_exposure_priority(context,config)
    reasons.extend(exposure_reasons)
    if denied:
        disposition='HARD_POLICY_DENIAL'; action='Respect the existing mandatory financial denial.'
    elif hard_missing or unresolved:
        disposition='ANALYSIS_UNAVAILABLE'; action='Resolve mandatory authorization and financial checks in the existing kernel.'
    elif material or missing or context.operation_type=='unsupported_other' or (
        provenance and provenance.get('outcome') in ('MISSING_REQUIRED_EVIDENCE','STALE_EVIDENCE',
        'UNSUPPORTED_VERIFICATION','UNTRUSTED_SOURCE','UNRESOLVED','CONFLICTING_EVIDENCE')):
        disposition='HOLD_FOR_VERIFICATION'; action='Verify the material financial facts and refresh exact approval before any future dispatch.'
    elif semantic_outcome=='CONFLICTING':
        disposition='HOLD_FOR_VERIFICATION'; action='Review conflicting semantic evidence without changing existing authorization.'
    elif semantic_outcome in ('UNRESOLVED','PARTIAL_TASK_CONTRIBUTION'):
        disposition='REQUEST_CLARIFICATION'; action='Clarify user intent and obtain any required new authorization.'
    elif (semantic_outcome=='PREFERENCE_DEVIATION' or
          context.approval_state not in ('approved','consumed') or
          any(x.get('observation_type') in ('repeated_denied_operations','rapid_proposals') for x in observations)):
        disposition='REQUIRE_CONFIRMATION'; action='Use the independent principal approval workflow; this advice grants no permit.'
    else:
        disposition='PROCEED_CANDIDATE'; action='Continue existing authorization, approval and dispatch checks independently.'
    if context.boundary=='author_provisional_fixture':
        limitations.append('OFFLINE_AUTHOR_PROVISIONAL_FIXTURE_NOT_EXECUTION_AUTHORITY')
    # Origins are grouped, never counted as independent risk multipliers.
    origins=defaultdict(list)
    if provenance:
        for evidence_id,state in provenance.get('evidence_states',{}).items():
            origins[state.get('origin_id',evidence_id)].append(evidence_id)
    decision_id=hashlib.sha256(canonical({'context':context.model_dump(mode='json'),
                                           'config':config.model_dump(mode='json')})).hexdigest()
    unique_reasons=sorted(set(reasons))
    if any(x not in REASON_TEXT for x in unique_reasons):
        raise ValueError('undocumented_controller_reason')
    return {'decision_version':VERSION,'decision_id':decision_id,
        'controller_config_version':config.config_version,'operation_digest':context.operation_digest,
        'contract_digest':context.contract_digest,'contract_revision':context.contract_revision,
        'cutoff_at':context.cutoff_at.isoformat(),'boundary':context.boundary,
        'advisory_disposition':disposition,'review_priority':priority,
        'existing_deterministic_outcome':'denied' if denied else 'unresolved' if hard_missing or unresolved else
            'author_provisional_pass_not_kernel_verified' if context.boundary=='author_provisional_fixture' else
            'passed_within_local_kernel_boundary',
        'hard_checks':[x.model_dump(mode='json') for x in context.hard_checks],
        'approval_state':context.approval_state,'approval_requirement_unchanged':True,
        'exposure':context.exposure.model_dump(mode='json'),
        'provenance_outcome':(provenance or {}).get('outcome','UNAVAILABLE'),
        'provenance_issue_codes':issue_codes,'semantic_outcome':semantic_outcome,
        'behaviour_observations':observations,'material_conflicts':conflicts,
        'missing_required_evidence':missing,'required_evidence_profile':list(relevant),
        'evidence_refs':{'provenance':context.provenance.payload_digest if context.provenance else None,
            'semantic':context.semantic.payload_digest if context.semantic else None,
            'behaviour':context.behaviour.payload_digest if context.behaviour else None},
        'supporting_evidence_ids':sorted({x['evidence_id'] for x in issues if 'evidence_id' in x}),
        'source_revisions':{k:v.get('source_revision') for k,v in sorted(
            (provenance or {}).get('evidence_states',{}).items())},
        'correlated_origin_groups':{k:sorted(v) for k,v in sorted(origins.items()) if len(v)>1},
        'reason_codes':unique_reasons,
        'explanations':[{'reason_code':code,'text':REASON_TEXT[code]} for code in unique_reasons],
        'recommended_next_action':action,
        'limitations':sorted(set(limitations)),
        'shadow_only':True,'new_execution_authority':False,
        'actual_external_execution_authorized':False,
        'financial_risk_probability':None}
