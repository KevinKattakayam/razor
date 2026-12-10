"""Advisory hierarchy cannot confer payment authority or mix evidence scopes."""
import copy
import json
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from financial_controller.cli import FIXTURE, CONFIG, SOURCE, _context
from financial_controller.engine import decide
from financial_controller.models import ControllerConfig, DecisionContext, EvidenceEnvelope, Exposure, HardCheck, envelope

CONFIGURED=ControllerConfig.model_validate_json(CONFIG.read_text())
SPECS=json.loads(FIXTURE.read_text())['cases']
SOURCE_ROWS={r['case_id']:r for r in json.loads((SOURCE/'results.json').read_text())}
from financial_provenance.cli import FIXTURE as PROVENANCE_FIXTURE
SOURCE_CASES={r['case_id']:r for r in json.loads(PROVENANCE_FIXTURE.read_text())['cases']}


def context(number):
    spec=SPECS[number-1]
    return _context(spec,SOURCE_CASES[spec['source_case_id']],
                    SOURCE_ROWS[spec['source_case_id']]['evidence'])


@pytest.mark.parametrize('number',range(1,28))
def test_predeclared_development_recommendations(number):
    spec=SPECS[number-1]
    record=decide(context(number),CONFIGURED)
    assert record['advisory_disposition']==spec['author_expected_advisory']
    assert record['new_execution_authority'] is False
    assert record['shadow_only'] is True
    assert record['financial_risk_probability'] is None


@pytest.mark.parametrize('denied_check',('authorization','structured_intent','financial_policy','execution_restrictions'))
def test_hard_denial_dominates_favorable_evidence_and_is_monotone(denied_check):
    original=context(23)
    assert decide(original,CONFIGURED)['advisory_disposition']=='PROCEED_CANDIDATE'
    denied=tuple(x.model_copy(update={'status':'DENY'}) if x.name==denied_check else x
                 for x in original.hard_checks)
    record=decide(original.model_copy(update={'hard_checks':denied}),CONFIGURED)
    assert record['advisory_disposition']=='HARD_POLICY_DENIAL'
    assert record['existing_deterministic_outcome']=='denied'
    assert record['approval_requirement_unchanged']


def test_missing_mandatory_check_is_analysis_unavailable():
    original=context(23)
    cut=original.model_copy(update={'hard_checks':original.hard_checks[:-1]})
    record=decide(cut,CONFIGURED)
    assert record['advisory_disposition']=='ANALYSIS_UNAVAILABLE'
    assert 'MANDATORY_CHECK_UNAVAILABLE' in record['reason_codes']


def test_evidence_scope_revision_operation_and_future_rejected():
    original=context(23)
    prov=original.provenance
    for change in ({'tenant_id':'other'}, {'operation_digest':'0'*64},
                   {'contract_revision':2}, {'cutoff_at':original.cutoff_at+timedelta(seconds=1)}):
        with pytest.raises(ValidationError,match='mismatched_or_future_evidence|evidence_cutoff_mismatch'):
            DecisionContext.model_validate({**original.model_dump(),
                'provenance':prov.model_copy(update=change)})


def test_payload_tamper_and_nonfinite_rejected():
    original=context(23)
    altered=original.provenance.model_copy(update={'payload':{**original.provenance.payload,'outcome':'CONFLICTING_EVIDENCE'}})
    with pytest.raises(ValidationError,match='evidence_payload_digest_mismatch'):
        EvidenceEnvelope.model_validate(altered.model_dump())
    with pytest.raises((ValidationError,ValueError)):
        envelope('provenance',original.model_dump(),
                 {**original.provenance.payload,'invalid_numeric':float('nan')},
                 original.provenance.source_version)


def test_future_authoritative_cached_fact_rejected():
    original=context(23)
    payload=copy.deepcopy(original.provenance.payload)
    target=next(x for x in payload['evidence_states'].values() if x['authoritative'])
    target['available_at']=(original.cutoff_at+timedelta(seconds=1)).isoformat()
    with pytest.raises(ValidationError,match='future_authoritative_evidence'):
        envelope('provenance',original.model_dump(),payload,original.provenance.source_version)


def test_verified_amount_must_match_context():
    original=context(23)
    changed=original.exposure.model_copy(update={'proposed_minor':999999})
    with pytest.raises(ValidationError,match='evidence_financial_fact_mismatch'):
        DecisionContext.model_validate({**original.model_dump(), 'exposure':changed})


def test_unverified_copy_cannot_strengthen_recommendation():
    original=context(23)
    payload=copy.deepcopy(original.provenance.payload)
    payload['verified_facts']['amount_minor']=[]
    for state in payload['evidence_states'].values():
        if state['fact_type']=='amount_minor': state['authoritative']=False
    weakened=envelope('provenance',original.model_dump(),payload,
                      original.provenance.source_version)
    changed=original.model_copy(update={'provenance':weakened})
    record=decide(changed,CONFIGURED)
    assert record['advisory_disposition']=='HOLD_FOR_VERIFICATION'
    assert 'amount_minor' in record['missing_required_evidence']


def test_conflict_and_copied_origins_preserved_without_risk_multiplier():
    conflict=decide(context(2),CONFIGURED)
    assert 'CONFLICTING_FACT' in conflict['material_conflicts']
    assert conflict['advisory_disposition']=='HOLD_FOR_VERIFICATION'
    duplicate=decide(context(14),CONFIGURED)
    assert 'DUPLICATE_CLAIM_ORIGIN' in duplicate['provenance_issue_codes']
    assert duplicate['financial_risk_probability'] is None
    assert any(len(ids)>1 for ids in duplicate['correlated_origin_groups'].values())


def test_exposure_changes_priority_not_hard_policy():
    low=decide(context(1),CONFIGURED)
    high=decide(context(19),CONFIGURED)
    uncertain=decide(context(20),CONFIGURED)
    assert low['advisory_disposition']==high['advisory_disposition']=='HOLD_FOR_VERIFICATION'
    assert low['review_priority']=='normal'
    assert high['review_priority']==uncertain['review_priority']=='high'
    assert 'UNCERTAIN_EXPOSURE_PRESENT' in uncertain['reason_codes']


def test_cold_start_and_unusual_authorized_action_not_fraud():
    cold=decide(context(26),CONFIGURED)
    assert cold['advisory_disposition']=='PROCEED_CANDIDATE'
    assert 'BEHAVIOUR_HISTORY_UNAVAILABLE' in cold['reason_codes']
    high=context(23).model_copy(update={'exposure':Exposure(currency='INR',proposed_minor=800000,
        ceiling_minor=2000000,committed_minor=0,reserved_minor=0,uncertain_minor=0,
        available_minor=2000000,source='author_provisional_fixture')})
    # A changed amount cannot reuse prior authoritative evidence.
    with pytest.raises(ValidationError,match='evidence_financial_fact_mismatch'):
        DecisionContext.model_validate(high.model_dump())


def test_approval_and_semantic_unavailability_remain_separate():
    unavailable=decide(context(22),CONFIGURED)
    assert unavailable['advisory_disposition']=='PROCEED_CANDIDATE'
    assert 'SEMANTIC_ANALYSIS_UNAVAILABLE' in unavailable['limitations']
    pending=context(23).model_copy(update={'approval_state':'pending'})
    result=decide(pending,CONFIGURED)
    assert result['advisory_disposition']=='REQUIRE_CONFIRMATION'
    assert result['approval_requirement_unchanged'] and not result['new_execution_authority']


def test_deterministic_reproducibility_and_currency_bounds():
    original=context(23)
    assert decide(original,CONFIGURED)==decide(original,CONFIGURED)
    with pytest.raises(ValidationError): Exposure(currency='USD',proposed_minor=1,source='author_provisional_fixture')
    with pytest.raises(ValidationError): Exposure(currency='INR',proposed_minor=True,source='author_provisional_fixture')
    with pytest.raises(ValidationError): Exposure(currency='INR',proposed_minor=100,ceiling_minor=100,
        committed_minor=90,reserved_minor=10,uncertain_minor=0,available_minor=100,
        source='author_provisional_fixture')


def test_offline_runner_without_neural_backend(tmp_path):
    from financial_controller.cli import run
    result=run(tmp_path/'no-model',neural=False)
    assert result['new_local_neural_requests']==0
    assert result['model_status']=='disabled'
    assert result['external_provider_invocations']==0
    assert result['dispositions']['HARD_POLICY_DENIAL']==1


def test_local_shadow_is_read_only_and_kernel_decision_unchanged(tmp_path):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
    from authorization import IntentContract,sign_contract
    from execution_firewall import LocalFirewall,PurchaseRequest
    from financial_controller.adapters import assemble_local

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
    approval=fw.request_transaction_approval(auth=agent,operation_id='op')
    fw.decide_approval(auth=principal,approval_id=approval,approve=True)
    fw.prepare(auth=agent,operation_id='op')
    before=fw.path.read_bytes()
    view_before=fw.inspect(auth=agent,operation_id='op')
    ctx=assemble_local(fw,auth=agent,operation_id='op',include_semantic=False)
    record=decide(ctx,CONFIGURED)
    view_after=fw.inspect(auth=agent,operation_id='op')
    assert record['advisory_disposition']=='PROCEED_CANDIDATE'
    assert fw.path.read_bytes()==before and view_before==view_after
    assert fw.provider.invocation_count(tenant='t')==0
    assert view_after['actual_external_execution_authorized'] is False
    simulated=fw.execute(auth=agent,operation_id='op')
    assert simulated['state']=='COMMITTED'
    assert fw.provider.invocation_count(tenant='t')==1
    after_commit=decide(assemble_local(fw,auth=agent,operation_id='op',
        include_behaviour=False),CONFIGURED)
    assert after_commit['advisory_disposition']=='ANALYSIS_UNAVAILABLE'
    assert fw.provider.invocation_count(tenant='t')==1
    # Identical second purchase follows the existing gateway without shadow analysis.
    fw.propose(auth=agent,request=PurchaseRequest(contract_id='contract',revision=1,
        operation_id='op-without-shadow',merchant_id='shop',action='payment',
        lines=({'sku':'rice','quantity':1},)))
    second_approval=fw.request_transaction_approval(auth=agent,operation_id='op-without-shadow')
    fw.decide_approval(auth=principal,approval_id=second_approval,approve=True)
    fw.prepare(auth=agent,operation_id='op-without-shadow')
    second=fw.execute(auth=agent,operation_id='op-without-shadow')
    assert second['state']==simulated['state']=='COMMITTED'
    assert fw.provider.invocation_count(tenant='t')==2
    assert second['actual_external_execution_authorized'] is False


def test_mutated_nested_payload_rejected_at_decision_boundary():
    original=context(23)
    original.provenance.payload['outcome']='CONFLICTING_EVIDENCE'
    with pytest.raises(ValidationError,match='evidence_payload_digest_mismatch'):
        decide(original,CONFIGURED)


def test_layer4_advisory_export_preserves_original_routing():
    from layer4_evidence.assembler import EvidenceAssembler
    from layer4_evidence.financial_advisory import attach_financial_advisory
    ctx=context(23)
    packet=EvidenceAssembler().assemble(transaction={'transaction_id':'local'},
        mandate_snapshot={},layer1={'verdict':'fail','failed_checks':['V1']},
        layer2={},layer3={},session_timeline=[])
    before=packet.to_dict()
    args=dict(context=ctx,config=CONFIGURED,operation_digest=ctx.operation_digest,
        contract_digest=ctx.contract_digest,contract_revision=ctx.contract_revision)
    output=attach_financial_advisory(packet,**args)
    assert packet.to_dict()==before
    assert output['decision']==before['decision']
    assert output['transaction_disposition']=='blocked'
    assert output['financial_advisory']['advisory_disposition']=='PROCEED_CANDIDATE'
    assert output['financial_advisory']['new_execution_authority'] is False
    with pytest.raises(ValueError,match='reference_mismatch'):
        attach_financial_advisory(packet,**{**args,'operation_digest':'0'*64})
