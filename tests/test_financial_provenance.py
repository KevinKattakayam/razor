"""Provenance checks are field-specific, point-in-time and non-authorizing."""
import json
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from financial_provenance import Assertion, EvidenceCase, SourceGrant, analyze, make_assertion
from financial_provenance.cli import FIXTURE, MODEL, MODEL_MANIFEST
from semantic_shadow.onnx_backend import LocalOnnxNLI, ModelUnavailable

FIXTURES=json.loads(FIXTURE.read_text())['cases']


def case(number):
    return EvidenceCase.model_validate_json(json.dumps(FIXTURES[number-1]['runtime']))


def codes(result): return {x['code'] for x in result['issues']}


@pytest.mark.parametrize('number,outcome,reason', [
    (1,'CONSISTENT_BUT_UNVERIFIED','UNVERIFIED_SOURCE'),
    (2,'CONFLICTING_EVIDENCE','CONFLICTING_FACT'),
    (3,'CONSISTENT_BUT_UNVERIFIED','UNVERIFIED_SOURCE'),
    (4,'CONFLICTING_EVIDENCE','CONFLICTING_FACT'),
    (6,'CONFLICTING_EVIDENCE','CONFLICTING_FACT'),
    (7,'UNSUPPORTED_VERIFICATION','UNSUPPORTED_VERIFICATION'),
    (9,'CONFLICTING_EVIDENCE','CONFLICTING_FACT'),
    (12,'MISSING_REQUIRED_EVIDENCE','MISSING_REQUIRED_EVIDENCE'),
    (13,'STALE_EVIDENCE','STALE_EVIDENCE'),
    (14,'CONSISTENT_BUT_UNVERIFIED','DUPLICATE_CLAIM_ORIGIN'),
    (15,'CONFLICTING_EVIDENCE','CONFLICTING_FACT'),
    (18,'CONFLICTING_EVIDENCE','APPROVAL_EVIDENCE_CHANGED'),
])
def test_banking_fixtures(number,outcome,reason):
    result=analyze(case(number))
    assert result['outcome']==outcome
    assert reason in codes(result)
    assert result['financial_execution_authorized'] is False
    assert result['decision_effect']=='none_shadow_only'


def test_agent_claim_cannot_self_assign_authority():
    original=case(1)
    agent=make_assertion(evidence_id='agent-fact',tenant_id=original.tenant_id,
        principal_id=original.principal_id,fact_type='beneficiary_id',value='attacker',
        source_id='agent',source_type='agent_claim',verification='locally_verified',
        source_revision=1,observed_at=original.cutoff_at,available_at=original.cutoff_at)
    grant=SourceGrant(source_id='agent',source_type='agent_claim',tenant_id=original.tenant_id,
        principal_id=original.principal_id,eligible_facts=('beneficiary_id',))
    modified=original.model_copy(update={'assertions':original.assertions+(agent,),
        'source_grants':original.source_grants+(grant,)})
    result=analyze(modified)
    assert not result['evidence_states']['agent-fact']['authoritative']
    assert 'UNAUTHORIZED_FACT_SOURCE' in codes(result)


def test_digest_tamper_and_strict_amounts():
    original=case(1)
    changed=original.assertions[2].model_copy(update={'value':999999})
    altered=original.model_copy(update={'assertions':original.assertions[:2]+(changed,)+original.assertions[3:]})
    result=analyze(altered)
    assert 'DIGEST_MISMATCH' in codes(result)
    assert not result['evidence_states'][changed.evidence_id]['authoritative']
    payload=original.assertions[2].model_dump(mode='json')
    payload['value']=True
    with pytest.raises(ValidationError): Assertion.model_validate_json(json.dumps(payload))


def test_dependencies_do_not_launder_untrusted_claims():
    original=case(1)
    claim=next(a for a in original.assertions if a.source_type=='invoice_document')
    derived=make_assertion(evidence_id='derived',tenant_id=original.tenant_id,
        principal_id=original.principal_id,fact_type='beneficiary_id',value=claim.value,
        source_id='merchant-reg',source_type='local_merchant_registry',
        verification='locally_verified',source_revision=2,
        observed_at=original.cutoff_at,available_at=original.cutoff_at,
        depends_on=(claim.evidence_id,),origin_id=claim.origin_id,transform='derived')
    result=analyze(original.model_copy(update={'assertions':original.assertions+(derived,)}))
    assert not result['evidence_states']['derived']['authoritative']
    assert 'DERIVED_FROM_UNTRUSTED' in codes(result)


def test_missing_dependency_and_cross_tenant_are_restrictive():
    original=case(1)
    broken=make_assertion(evidence_id='broken',tenant_id='other-tenant',
        principal_id=original.principal_id,fact_type='beneficiary_id',value='supplier-a',
        source_id='merchant-reg',source_type='local_merchant_registry',
        verification='locally_verified',source_revision=2,
        observed_at=original.cutoff_at,available_at=original.cutoff_at,
        depends_on=('missing',),transform='derived')
    result=analyze(original.model_copy(update={'assertions':original.assertions+(broken,)}))
    assert {'CROSS_TENANT_REFERENCE','BROKEN_DEPENDENCY'} <= codes(result)
    assert not result['evidence_states']['broken']['authoritative']


def test_future_evidence_not_available_to_model_or_authority():
    original=case(17)
    future=next(a for a in original.assertions if a.evidence_id.endswith('invoice-purpose'))
    result=analyze(original,semantic_refs=(future.evidence_id,'bank-17-approved-purpose'))
    assert 'FUTURE_EVIDENCE' in codes(result)
    assert result['outcome']=='UNRESOLVED'
    assert result['semantic']['status']=='missing_evidence'


def test_source_revision_supersession():
    original=case(1)
    old=next(a for a in original.assertions if a.evidence_id.endswith('merchant-beneficiary'))
    newer=make_assertion(**{**old.model_dump(exclude={'content_digest','schema_version'}),
                            'evidence_id':'new-merchant-beneficiary','source_revision':2})
    result=analyze(original.model_copy(update={'assertions':original.assertions+(newer,)}))
    assert 'SUPERSEDED_REVISION' in codes(result)
    assert not result['evidence_states'][old.evidence_id]['authoritative']


def test_future_revision_cannot_supersede_current_fact():
    original=case(1)
    old=next(a for a in original.assertions if a.evidence_id.endswith('merchant-beneficiary'))
    future=make_assertion(**{**old.model_dump(exclude={'content_digest','schema_version'}),
        'evidence_id':'future-merchant-beneficiary','source_revision':2,
        'observed_at':original.cutoff_at+timedelta(seconds=1),
        'available_at':original.cutoff_at+timedelta(seconds=1)})
    result=analyze(original.model_copy(update={'assertions':original.assertions+(future,)}))
    assert result['evidence_states'][old.evidence_id]['authoritative']
    assert 'FUTURE_EVIDENCE' in codes(result)
    assert 'SUPERSEDED_REVISION' not in codes(result)


def test_real_neural_purpose_is_advisory_only():
    try: backend=LocalOnnxNLI(MODEL,MODEL_MANIFEST)
    except ModelUnavailable: pytest.skip('Pinned optional model unavailable')
    result=analyze(case(11),neural_backend=backend,
        semantic_refs=tuple(FIXTURES[10]['semantic_refs']))
    assert backend.request_count==1
    assert result['semantic']['status']=='advisory_general_nli'
    assert result['semantic']['relationship'] in ('contradiction','entailment','neutral')
    assert result['financial_execution_authorized'] is False


def test_unknown_source_and_unsupported_bank_verification():
    original=case(7)
    assert 'UNSUPPORTED_VERIFICATION' in codes(analyze(original))
    fake=original.assertions[-1].model_copy(update={'source_id':'unknown-source'})
    result=analyze(original.model_copy(update={'assertions':original.assertions[:-1]+(fake,)}))
    assert 'UNKNOWN_SOURCE' in codes(result)


def test_schema_rejects_duplicate_ids_and_unsupported_currency():
    original=case(1)
    with pytest.raises(ValidationError):
        EvidenceCase.model_validate({**original.model_dump(),
            'assertions':original.assertions+(original.assertions[0],)})
    payload=original.assertions[3].model_dump(mode='json')
    payload['value']='USD'
    with pytest.raises(ValidationError): Assertion.model_validate_json(json.dumps(payload))


def test_local_shadow_inspection_does_not_mutate_execution(tmp_path):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    from authorization import IntentContract, sign_contract
    from execution_firewall import LocalFirewall, PurchaseRequest
    from financial_provenance.engine import analyze_local

    now=datetime(2026,1,1,tzinfo=timezone.utc)
    agent=('t','agent','agent-secret-for-local-test-000')
    principal=('t','person','principal-secret-for-local-test')
    fw=LocalFirewall(tmp_path/'local.sqlite',clock=lambda:now,
        risk_evaluator=lambda _: ({'verdict':'pass','risk_score':0.01,'evidence':{}},{'verdict':'clear'}))
    fw.identities.provision(tenant='t',subject='person',role='principal',principal='person',secret=principal[2])
    fw.identities.provision(tenant='t',subject='agent',role='agent',principal='person',secret=agent[2])
    fw.catalog.provision_merchant(tenant='t',merchant='shop',beneficiary='payee')
    fw.catalog.provision_product(tenant='t',merchant='shop',sku='rice',category='grocery',price_minor=100000)
    key=Ed25519PrivateKey.generate()
    fw.registry.provision_key(tenant='t',issuer='issuer',key_id='key',
        public_key=key.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw),
        valid_from=now-timedelta(days=1),valid_until=now+timedelta(days=2))
    contract=IntentContract(schema_version='razor-intent-v1',contract_id='contract',revision=1,
        issuer_id='issuer',key_id='key',tenant_id='t',principal_id='person',agent_id='agent',
        audience='razor',issued_at=now-timedelta(minutes=1),not_before=now-timedelta(minutes=1),
        expires_at=now+timedelta(days=1),currency='INR',max_amount_minor=600000,
        max_cumulative_minor=1000000,allowed_actions=('payment',),allowed_merchants=('shop',),
        allowed_beneficiaries=('payee',),allowed_categories=('grocery',),objective='Buy groceries')
    fw.registry.register(sign_contract(contract,key))
    approval=fw.request_contract_approval(auth=agent,contract_id='contract',revision=1)
    fw.decide_approval(auth=principal,approval_id=approval,approve=True)
    fw.propose(auth=agent,request=PurchaseRequest(contract_id='contract',revision=1,
        operation_id='op',merchant_id='shop',action='payment',lines=({'sku':'rice','quantity':1},)))
    before=fw.path.read_bytes()
    result=analyze_local(fw,auth=agent,operation_id='op')
    assert result['outcome']=='VERIFIED_WITHIN_LOCAL_TRUST_BOUNDARY'
    assert result['financial_execution_authorized'] is False
    assert fw.path.read_bytes()==before
    assert fw.provider.invocation_count(tenant='t')==0
    fw.catalog.provision_merchant(tenant='t',merchant='shop',beneficiary='other-payee')
    changed=analyze_local(fw,auth=agent,operation_id='op')
    assert 'APPROVAL_EVIDENCE_CHANGED' in codes(changed)
    assert fw.provider.invocation_count(tenant='t')==0
