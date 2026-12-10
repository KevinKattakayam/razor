"""Field-specific, point-in-time financial provenance checks. Shadow only."""
from __future__ import annotations

import sqlite3
from datetime import datetime

from .models import Assertion, EvidenceCase, SourceGrant, make_assertion

VERSION = 'razor-financial-provenance-shadow-v1'
ELIGIBLE = {
    'signed_contract': {'contract_digest','payment_purpose'},
    'local_merchant_registry': {'merchant_id','beneficiary_id','account_ref_digest'},
    'local_operation': {'merchant_id','beneficiary_id','amount_minor','currency',
                        'payment_purpose','contract_digest','operation_digest'},
    'local_ledger': {'amount_minor','currency','lifecycle_state','operation_digest'},
    'principal_approval': {'operation_digest','contract_digest'},
    'local_simulated_provider': {'amount_minor','currency','lifecycle_state','operation_digest'},
}
ISSUES = ('DIGEST_MISMATCH','CROSS_TENANT_REFERENCE','FUTURE_EVIDENCE','STALE_EVIDENCE',
          'SUPERSEDED_REVISION','UNKNOWN_SOURCE','SOURCE_TYPE_MISMATCH',
          'UNAUTHORIZED_FACT_SOURCE','UNVERIFIED_SOURCE','BROKEN_DEPENDENCY',
          'DERIVED_FROM_UNTRUSTED','CONFLICTING_FACT','MISSING_REQUIRED_EVIDENCE',
          'DUPLICATE_CLAIM_ORIGIN','APPROVAL_EVIDENCE_CHANGED','UNSUPPORTED_VERIFICATION')


def analyze(case: EvidenceCase, *, neural_backend=None, semantic_refs: tuple[str,str] | None = None) -> dict:
    """Input is trusted internal assembly or explicitly provisional offline fixture.

    No HTTP/MCP caller may supply source grants. A fixture grant proves nothing external.
    """
    grants = {g.source_id:g for g in case.source_grants}
    by_id = {a.evidence_id:a for a in case.assertions}
    issues: list[dict] = []
    states: dict[str,dict] = {}
    current_revisions = {}
    for a in case.assertions:
        if (a.available_at <= case.cutoff_at and a.observed_at <= case.cutoff_at
                and a.tenant_id == case.tenant_id and a.principal_id == case.principal_id):
            key=(a.source_id,a.fact_type)
            current_revisions[key]=max(current_revisions.get(key,0),a.source_revision)

    def add(code: str, evidence_id: str | None = None, fact_type: str | None = None):
        item={'code':code}
        if evidence_id is not None: item['evidence_id']=evidence_id
        if fact_type is not None: item['fact_type']=fact_type
        if item not in issues: issues.append(item)

    def verify(a: Assertion, stack: frozenset[str] = frozenset()) -> bool:
        if a.evidence_id in states:
            return states[a.evidence_id]['authoritative']
        if a.evidence_id in stack:
            add('BROKEN_DEPENDENCY',a.evidence_id,a.fact_type)
            return False
        reasons=[]
        def issue(code):
            reasons.append(code); add(code,a.evidence_id,a.fact_type)
        if a.tenant_id != case.tenant_id or a.principal_id != case.principal_id:
            issue('CROSS_TENANT_REFERENCE')
        if not a.digest_valid(): issue('DIGEST_MISMATCH')
        if a.available_at > case.cutoff_at or a.observed_at > case.cutoff_at:
            issue('FUTURE_EVIDENCE')
        if a.valid_until is not None and a.valid_until < case.cutoff_at:
            issue('STALE_EVIDENCE')
        if a.source_revision < current_revisions.get((a.source_id,a.fact_type),a.source_revision):
            issue('SUPERSEDED_REVISION')
        grant = grants.get(a.source_id)
        if grant is None or not grant.active or grant.tenant_id != case.tenant_id or grant.principal_id != case.principal_id:
            issue('UNKNOWN_SOURCE')
        elif grant.source_type != a.source_type:
            issue('SOURCE_TYPE_MISMATCH')
        if (grant is None or a.fact_type not in ELIGIBLE.get(a.source_type,set())
                or a.fact_type not in grant.eligible_facts):
            issue('UNAUTHORIZED_FACT_SOURCE')
        if a.verification != 'locally_verified' or a.source_type == 'model_interpretation':
            issue('UNVERIFIED_SOURCE')
        dependencies=[]
        for dep_id in a.depends_on:
            dep=by_id.get(dep_id)
            if dep is None:
                issue('BROKEN_DEPENDENCY')
            else:
                dependencies.append(verify(dep,stack | {a.evidence_id}))
        if dependencies and not all(dependencies): issue('DERIVED_FROM_UNTRUSTED')
        authoritative=not reasons
        states[a.evidence_id]={'authoritative':authoritative,'reasons':reasons,
            'fact_type':a.fact_type,'source_type':a.source_type,'source_revision':a.source_revision,
            'content_digest':a.content_digest,'origin_id':a.origin_id,
            'available_at':a.available_at.isoformat(),'dependency_ids':list(a.depends_on)}
        return authoritative

    for a in case.assertions: verify(a)
    by_fact: dict[str,list[Assertion]]={}
    for a in case.assertions:
        if (a.available_at <= case.cutoff_at and a.observed_at <= case.cutoff_at
                and a.tenant_id == case.tenant_id and a.principal_id == case.principal_id
                and a.digest_valid()):
            by_fact.setdefault(a.fact_type,[]).append(a)
    for fact,assertions in by_fact.items():
        authoritative={a.value for a in assertions if states[a.evidence_id]['authoritative']}
        claims={a.value for a in assertions}
        if len(claims)>1:
            add('CONFLICTING_FACT',fact_type=fact)
        origins={}
        for a in assertions:
            if states[a.evidence_id]['authoritative']: continue
            origins[a.origin_id]=origins.get(a.origin_id,0)+1
        if any(n>1 for n in origins.values()): add('DUPLICATE_CLAIM_ORIGIN',fact_type=fact)
    for fact in case.required_facts:
        if not any(states[a.evidence_id]['authoritative'] for a in by_fact.get(fact,())):
            add('MISSING_REQUIRED_EVIDENCE',fact_type=fact)
    for check in case.unsupported_checks:
        add('UNSUPPORTED_VERIFICATION',fact_type=check)
    changed=[]
    for fact,approved in case.approval_snapshot.items():
        present={a.value for a in by_fact.get(fact,()) if states[a.evidence_id]['authoritative']}
        if present and present != {approved}:
            changed.append({'fact_type':fact,'approved_value':approved,
                'approved_source_revision':case.approval_snapshot_revisions.get(fact),
                'current_values':sorted(present,key=str),
                'current_source_revisions':sorted({a.source_revision for a in by_fact.get(fact,())
                    if states[a.evidence_id]['authoritative']})})
            add('APPROVAL_EVIDENCE_CHANGED',fact_type=fact)
    codes={x['code'] for x in issues}
    if 'CONFLICTING_FACT' in codes or 'DIGEST_MISMATCH' in codes or 'APPROVAL_EVIDENCE_CHANGED' in codes:
        outcome='CONFLICTING_EVIDENCE'
    elif 'STALE_EVIDENCE' in codes or 'SUPERSEDED_REVISION' in codes:
        outcome='STALE_EVIDENCE'
    elif 'MISSING_REQUIRED_EVIDENCE' in codes:
        outcome='MISSING_REQUIRED_EVIDENCE'
    elif ('BROKEN_DEPENDENCY' in codes or 'DERIVED_FROM_UNTRUSTED' in codes
          or 'FUTURE_EVIDENCE' in codes):
        outcome='UNRESOLVED'
    elif 'UNSUPPORTED_VERIFICATION' in codes:
        outcome='UNSUPPORTED_VERIFICATION'
    elif 'UNKNOWN_SOURCE' in codes or any(
            a.source_type in ('agent_claim','model_interpretation','unknown')
            for a in case.assertions if not states[a.evidence_id]['authoritative']):
        outcome='UNTRUSTED_SOURCE'
    elif 'UNAUTHORIZED_FACT_SOURCE' in codes or 'UNVERIFIED_SOURCE' in codes:
        outcome='CONSISTENT_BUT_UNVERIFIED'
    else:
        outcome='VERIFIED_WITHIN_LOCAL_TRUST_BOUNDARY'
    semantic={'status':'not_requested'}
    if semantic_refs is not None:
        pair_records=[by_id.get(ref) for ref in semantic_refs]
        if (len(semantic_refs)!=2 or any(a is None or a.fact_type!='payment_purpose' or
                a.available_at>case.cutoff_at or a.observed_at>case.cutoff_at or
                a.tenant_id!=case.tenant_id or a.principal_id!=case.principal_id or
                not a.digest_valid() for a in pair_records)):
            semantic={'status':'missing_evidence','reason':'purpose_reference_unavailable_at_cutoff'}
        elif neural_backend is None:
            semantic={'status':'unavailable','reason':'local_backend_unavailable'}
        else:
            try:
                pair=(f'This payment is for {pair_records[0].value.removeprefix("Pay ")}.',
                      f'This payment is for {pair_records[1].value.removeprefix("Pay ")}.')
                raw=neural_backend.infer(*pair)
                semantic={'status':'advisory_general_nli','premise':pair[0],
                          'hypothesis':pair[1],'evidence_refs':list(semantic_refs),**raw}
            except (ValueError,RuntimeError) as exc:
                semantic={'status':'unavailable','reason':type(exc).__name__}
    return {'analysis_version':VERSION,'boundary':case.boundary,
        'cutoff_at':case.cutoff_at.isoformat(),'outcome':outcome,'issues':issues,
        'evidence_states':states,'approval_snapshot_changes':changed,
        'semantic':semantic,'financial_execution_authorized':False,
        'decision_effect':'none_shadow_only','external_provider_invocations':0}


def analyze_local(firewall, *, auth: tuple[str,str,str], operation_id: str) -> dict:
    """Read authenticated operation and local registry without financial writes."""
    view=firewall.inspect(auth=auth,operation_id=operation_id)
    cutoff=datetime.fromisoformat(view['observed_at'])
    base={'tenant_id':view['tenant_id'],'principal_id':view['principal_id'],
          'source_revision':1,'observed_at':cutoff,'available_at':cutoff,
          'verification':'locally_verified'}
    operation=view['resolved_transaction']
    assertions=[]
    for fact,value in (('beneficiary_id',operation['beneficiary_id']),
                       ('merchant_id',operation['merchant_id']),
                       ('amount_minor',operation['total_minor']),
                       ('currency',operation['currency']),
                       ('operation_digest',view['operation_digest']),
                       ('contract_digest',view['contract_digest'])):
        assertions.append(make_assertion(evidence_id='operation-'+fact,fact_type=fact,
            value=value,source_id='local-operation:'+operation_id,source_type='local_operation',**base))
    merchant=operation['merchant_id']
    with sqlite3.connect(f'file:{firewall.path}?mode=ro',uri=True) as db:
        db.row_factory=sqlite3.Row
        row=db.execute('SELECT beneficiary,revision FROM local_merchants WHERE tenant=? AND merchant=? AND active=1',
                       (view['tenant_id'],merchant)).fetchone()
    if row:
        assertions.append(make_assertion(evidence_id='merchant-beneficiary',
            fact_type='beneficiary_id',value=row['beneficiary'],source_id='local-merchant:'+merchant,
            source_type='local_merchant_registry',**{**base,'source_revision':row['revision']}))
    grants=(SourceGrant(source_id='local-operation:'+operation_id,source_type='local_operation',
             tenant_id=view['tenant_id'],principal_id=view['principal_id'],
             eligible_facts=('beneficiary_id','merchant_id','amount_minor','currency',
                             'operation_digest','contract_digest')),
            SourceGrant(source_id='local-merchant:'+merchant,source_type='local_merchant_registry',
             tenant_id=view['tenant_id'],principal_id=view['principal_id'],
             eligible_facts=('beneficiary_id',)))
    case=EvidenceCase(tenant_id=view['tenant_id'],principal_id=view['principal_id'],
        cutoff_at=cutoff,assertions=tuple(assertions),source_grants=grants,
        required_facts=('beneficiary_id','merchant_id','amount_minor','currency',
                        'operation_digest','contract_digest'),
        approval_snapshot={'beneficiary_id':operation['beneficiary_id']},
        boundary='server_local_simulation')
    result=analyze(case)
    result['operation_digest']=view['operation_digest']
    result['approval_state']=view['approval_state']
    result['approval_bound_quote_revision']=view['quote_revision']
    result['current_merchant_revision']=row['revision'] if row else None
    result['simulated_provider_invoked']=view['simulated_provider_invoked']
    return result
