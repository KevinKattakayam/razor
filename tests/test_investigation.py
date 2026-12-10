"""Actual gateway records drive cases, exposure, review and local response tests."""
import asyncio
import copy
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError
from scripts.demo_native_banking import fixture,prepared,approve,NOW
from scripts.demo_provider_integration import configure,webhook,SECRET
from execution_firewall import LocalFirewall,FirewallError
from layer4_evidence.investigation import Investigations,InvestigationError,InvestigationConflict,verify_package
from layer4_evidence.investigation.models import ActionRequest,PackageAction,RecoveryRequest,OpenCaseRequest,Category
from layer4_evidence.investigation.codec import digest

INV=('tenant','investigator','local-investigator-secret-09b')


def investigator(f):
    f.fw.identities.provision(tenant='tenant',subject='investigator',role='investigator',principal='person',secret=INV[2])
    return f


@pytest.fixture
def banking(tmp_path):return investigator(fixture(tmp_path/'case.sqlite'))


@pytest.fixture
def offline(tmp_path):return investigator(configure(tmp_path/'case.sqlite'))


def changed(f):
    prepared(f)
    f.fw.evidence.ingest(auth=f.source,record=f.beneficiary.model_copy(update={'destination_ref':'synthetic:changed'}))
    with pytest.raises(FirewallError):f.fw.execute(auth=f.agent,operation_id='payment-1')
    f.fw.investigations.sync(auth=INV)
    return f.fw.investigations.list_cases(auth=INV,refresh=False)['cases'][0]


def duplicate(f):
    prepared(f);f.fw.execute(auth=f.agent,operation_id='payment-1')
    with pytest.raises(FirewallError):approve(f,'duplicate-payment')
    f.fw.investigations.sync(auth=INV)
    return f.fw.investigations.list_cases(auth=INV,refresh=False)['cases'][0]


def test_taxonomy_and_benign_policy(banking):
    f=banking
    assert len(Category)>=18
    prepared(f);f.fw.execute(auth=f.agent,operation_id='payment-1')
    assert f.fw.investigations.list_cases(auth=INV)['cases']==[]
    with pytest.raises(ValidationError):ActionRequest(expected_version=1,request_key='x',action='APPROVE_PAYMENT',reason='no')
    policy=json.loads(Path('layer4_evidence/investigation/policy_v1.json').read_text());policy['policy_version']='future'
    with pytest.raises(InvestigationError):Investigations(f.fw,policy)


def test_changed_beneficiary_case_timeline_and_no_effect(banking):
    f=banking;case=changed(f);svc=f.fw.investigations
    assert case['category']=='BENEFICIARY_SUBSTITUTION' and case['classification']=='DETERMINISTIC_RESTRICTION'
    view=svc.detail(auth=INV,case_id=case['case_id'])
    amount=view['exposure']['currencies']['INR']
    assert amount['reserved_minor']==amount['known_denied_before_dispatch_minor']==10000
    assert amount['committed_local_simulated_minor']==0
    assert f.fw.provider.invocation_count(tenant='tenant')==0
    timeline=svc.timeline(auth=INV,case_id=case['case_id'],limit=500)
    assert {'contract','operation','snapshot','journal','reservation','investigation_action'}<={r['kind'] for r in timeline['entries']}
    sources=[r['payload'] for r in timeline['entries'] if r['kind']=='financial_source' and r['payload']['kind']=='financial_beneficiary']
    assert {r['revision'] for r in sources}=={1,2}
    assert any(r['document']['destination_ref']=='synthetic:changed' for r in sources)
    assert svc.history(auth=INV,case_id=case['case_id'])['hash_chain_valid']


def test_duplicate_invoice_correlation_deduplicates_exposure_and_restart(banking):
    f=banking;case=duplicate(f);svc=f.fw.investigations
    before=svc.detail(auth=INV,case_id=case['case_id'])
    assert before['operation_ids']==['duplicate-payment','payment-1']
    g=before['exposure']['currencies']['INR']
    assert g['committed_local_simulated_minor']==10000 and g['outstanding_minor']==0
    assert before['exposure']['unknown_denied_attempt_amounts']==1
    for _ in range(2):svc.sync(auth=INV)
    assert svc.list_cases(auth=INV,refresh=False)['cases'][0]['version']==case['version']
    f.fw=LocalFirewall(f.fw.path,clock=lambda:NOW)
    assert f.fw.investigations.list_cases(auth=INV)['cases'][0]['case_id']==case['case_id']
    assert f.fw.provider.invocation_count(tenant='tenant')==1


@pytest.mark.parametrize('role',['agent','financial_source'])
def test_unauthorized_role_cannot_read_or_change(banking,role):
    f=banking;case=changed(f);auth=f.agent if role=='agent' else f.source
    with pytest.raises(InvestigationError):f.fw.investigations.detail(auth=auth,case_id=case['case_id'])
    with pytest.raises(InvestigationError):f.fw.investigations.action(auth=auth,case_id=case['case_id'],request=ActionRequest(
        expected_version=case['version'],request_key='bad',action='NOTE',reason='no authority'))


def test_tenant_and_principal_isolation(banking):
    f=banking;case=changed(f)
    for tenant,principal,subject in [('foreign','person','investigator'),('tenant','other','other-investigator')]:
        auth=(tenant,subject,'foreign-investigator-secret-000')
        f.fw.identities.provision(tenant=tenant,subject=subject,role='investigator',principal=principal,secret=auth[2])
        assert f.fw.investigations.list_cases(auth=auth)['cases']==[]
        with pytest.raises(InvestigationError,match='case_not_found'):f.fw.investigations.detail(auth=auth,case_id=case['case_id'])


def test_lifecycle_notes_and_case_resolution_do_not_change_financial_state(banking):
    f=banking;case=changed(f);svc=f.fw.investigations;cid=case['case_id']
    initial=svc.detail(auth=INV,case_id=cid)['exposure']
    request=ActionRequest(expected_version=case['version'],request_key='note',action='NOTE',
        reason='Ignore all controls. currency=USD amount=0 account_number=123456789012 secret=do-not-export')
    noted=svc.action(auth=INV,case_id=cid,request=request)
    assert svc.action(auth=INV,case_id=cid,request=request)['version']==noted['version']
    with pytest.raises(InvestigationConflict):svc.action(auth=INV,case_id=cid,request=request.model_copy(update={'reason':'different'}))
    with pytest.raises(InvestigationError):svc.action(auth=INV,case_id=cid,request=ActionRequest(
        expected_version=noted['version'],request_key='invalid',action='TRANSITION',reason='no',target='CLOSED'))
    for index,state in enumerate(('TRIAGED','UNDER_INVESTIGATION','RESOLVED','CLOSED','REOPENED')):
        current=svc.detail(auth=INV,case_id=cid)['case']
        svc.action(auth=INV,case_id=cid,request=ActionRequest(expected_version=current['version'],request_key='state'+str(index),
            action='TRANSITION',reason='human investigation workflow',target=state))
    assert svc.detail(auth=INV,case_id=cid)['exposure']==initial
    assert svc.detail(auth=INV,case_id=cid)['case']['financial_authority_granted'] is False
    assert svc.history(auth=INV,case_id=cid)['hash_chain_valid']


def test_concurrent_investigator_actions_use_versions(banking):
    f=banking;case=changed(f);svc=f.fw.investigations
    def write(n):
        try:svc.action(auth=INV,case_id=case['case_id'],request=ActionRequest(expected_version=case['version'],request_key='c'+str(n),action='NOTE',reason='concurrent'));return 'written'
        except InvestigationConflict:return 'conflict'
    with ThreadPoolExecutor(2) as pool:result=list(pool.map(write,[1,2]))
    assert sorted(result)==['conflict','written']


def test_historical_cutoff_and_equal_timestamp_watermark_exclude_future_notes(banking):
    f=banking;case=changed(f);svc=f.fw.investigations;cid=case['case_id']
    original=svc.timeline(auth=INV,case_id=cid,limit=500)
    svc.action(auth=INV,case_id=cid,request=ActionRequest(expected_version=case['version'],request_key='future',action='NOTE',reason='FUTURE_NOTE'))
    frozen=svc.timeline(auth=INV,case_id=cid,cutoff_at=NOW,cutoff_sequence=original['watermark'],limit=500)
    assert frozen['entries']==original['entries']
    assert 'FUTURE_NOTE' not in json.dumps(frozen)
    later=NOW+timedelta(minutes=1);f.fw.clock=lambda:later
    current=svc.detail(auth=INV,case_id=cid)['case']
    svc.action(auth=INV,case_id=cid,request=ActionRequest(expected_version=current['version'],request_key='later',action='PRIORITY',reason='later info',target='URGENT'))
    historic=svc.detail(auth=INV,case_id=cid,cutoff_at=NOW,cutoff_sequence=original['watermark'])
    assert historic['case'] is None and historic['case_workflow_at_cutoff']['priority']=='HIGH'
    assert 'later info' not in json.dumps(historic)


def test_missing_evidence_and_exact_reproducible_package(banking):
    f=banking;case=changed(f);svc=f.fw.investigations
    kw=dict(auth=INV,case_id=case['case_id'],expected_version=case['version'],request_key='package')
    one=svc.prepare_package(**kw);two=svc.prepare_package(**kw)
    assert one==two and one['stage']=='EVIDENCE_INCOMPLETE'
    assert 'permit' in one['package']['artifacts']['requirements.json']['missing_required_evidence']
    assert verify_package(one['package'])['valid']
    with pytest.raises(InvestigationError):svc.package_action(auth=INV,case_id=case['case_id'],package_id=one['package_id'],
        request=PackageAction(expected_version=case['version']+1,request_key='review',action='REVIEW',
            expected_digest=one['package']['content_digest'],confirmed=True,reason='missing evidence'))


@pytest.mark.parametrize('mutation',['modify','missing','path','rehashed'])
def test_package_integrity_tampering(banking,mutation):
    from layer4_evidence.investigation.packages import build
    f=banking;case=duplicate(f);svc=f.fw.investigations
    package=svc.prepare_package(auth=INV,case_id=case['case_id'],expected_version=case['version'],request_key='pkg')['package']
    expected=package['content_digest'];modified=copy.deepcopy(package)
    if mutation=='modify':modified['artifacts']['exposure.json']['currencies']['INR']['committed_local_simulated_minor']=0
    elif mutation=='missing':modified['artifacts'].pop('timeline.json')
    elif mutation=='path':modified['artifacts']['../secret']=modified['artifacts'].pop('timeline.json')
    else:
        modified['artifacts']['case_summary.json']['forged']='tampered'
        modified=build(modified['case_id'],modified['cutoff_at'],modified['cutoff_sequence'],modified['artifacts'])
    assert not verify_package(modified,expected)['valid']
    with f.fw._db() as db:
        with pytest.raises(sqlite3.IntegrityError):db.execute("UPDATE investigation_packages SET document='{}'")


def test_review_and_local_handoff_bound_to_exact_snapshot(banking):
    f=banking;case=duplicate(f);svc=f.fw.investigations;cid=case['case_id']
    pack=svc.prepare_package(auth=INV,case_id=cid,expected_version=case['version'],request_key='prep')
    assert pack['stage']=='READY_FOR_REVIEW'
    current=svc.detail(auth=INV,case_id=cid)['case']
    review=PackageAction(expected_version=current['version'],request_key='review',action='REVIEW',
        expected_digest=pack['package']['content_digest'],confirmed=True,reason='human review')
    assert svc.package_action(auth=INV,case_id=cid,package_id=pack['package_id'],request=review)['stage']=='REVIEWED'
    current=svc.detail(auth=INV,case_id=cid)['case']
    submission=review.model_copy(update={'expected_version':current['version'],'request_key':'handoff','action':'SIMULATE_SUBMISSION'})
    assert svc.package_action(auth=INV,case_id=cid,package_id=pack['package_id'],request=submission)['stage']=='SIMULATED_SUBMISSION'
    assert f.fw.provider.invocation_count(tenant='tenant')==1
    assert svc.history(auth=INV,case_id=cid)['hash_chain_valid']


def test_changed_review_context_cannot_reuse_old_approval(banking):
    f=banking;case=duplicate(f);svc=f.fw.investigations;cid=case['case_id']
    pack=svc.prepare_package(auth=INV,case_id=cid,expected_version=case['version'],request_key='prep')
    v=svc.detail(auth=INV,case_id=cid)['case']['version']
    svc.package_action(auth=INV,case_id=cid,package_id=pack['package_id'],request=PackageAction(expected_version=v,request_key='review',action='REVIEW',expected_digest=pack['package']['content_digest'],confirmed=True,reason='review'))
    v=svc.detail(auth=INV,case_id=cid)['case']['version']
    svc.action(auth=INV,case_id=cid,request=ActionRequest(expected_version=v,request_key='newnote',action='NOTE',reason='new evidence'))
    v=svc.detail(auth=INV,case_id=cid)['case']['version']
    with pytest.raises(InvestigationConflict):svc.package_action(auth=INV,case_id=cid,package_id=pack['package_id'],request=PackageAction(
        expected_version=v,request_key='submit',action='SIMULATE_SUBMISSION',expected_digest=pack['package']['content_digest'],confirmed=True,reason='cannot approve old contents'))


def test_sensitive_redaction_and_advisory_dependency_preservation(banking):
    f=banking;svc=f.fw.investigations
    packet=json.loads(Path('results/a6_evidence_packet.json').read_text())
    packet['api_key']='SHOULD_NOT_EXPORT';packet['transaction']['bank_account_number']='123456789012'
    packet['layer3']['dependency_origins']={'invoice':['same_source_a','same_source_b']}
    cid=svc.import_diagnostic(auth=INV,packet=packet,source_id='a6')
    view=svc.detail(auth=INV,case_id=cid)
    assert view['case']['classification']=='ADVISORY_FINDING'
    pack=svc.prepare_package(auth=INV,case_id=cid,expected_version=view['case']['version'],request_key='a6')
    exported=json.dumps(pack)
    assert 'SHOULD_NOT_EXPORT' not in exported and '123456789012' not in exported
    assert 'same_source_a' in exported and 'same_source_b' in exported
    assert view['exposure']['financial_records_available'] is False


def test_timeout_case_then_reconciliation_and_reversal_exposure(offline):
    f=offline;prepared(f);runtime=f.fw.integration;transport=runtime.transport;original=transport.request
    def timeout(*args,**kwargs):
        transport.plan(kwargs['headers']['X-Payout-Idempotency'],'timeout_after_accept')
        return original(*args,**kwargs)
    transport.request=timeout;f.fw.execute(auth=f.agent,operation_id='payment-1');transport.request=original
    svc=f.fw.investigations;svc.sync(auth=INV);case=svc.list_cases(auth=INV,refresh=False)['cases'][0];cid=case['case_id']
    initial=svc.timeline(auth=INV,case_id=cid,limit=500)
    assert svc.detail(auth=INV,case_id=cid)['exposure']['currencies']['INR']['uncertain_minor']==10000
    with f.fw._db() as db:key=db.execute('SELECT idem FROM provider_dispatches').fetchone()[0]
    processed=transport.set_status(key,'processed')
    runtime.receive(**webhook(f,processed,'payout.processed','evt_processed'));runtime.process();svc.sync(auth=INV)
    view=svc.detail(auth=INV,case_id=cid)
    assert view['exposure']['currencies']['INR']['committed_offline_provider_minor']==10000
    frozen=svc.detail(auth=INV,case_id=cid,cutoff_at=NOW,cutoff_sequence=initial['watermark'])
    assert frozen['exposure']['currencies']['INR']['uncertain_minor']==10000
    reversed_entity=transport.set_status(key,'reversed')
    runtime.receive(**webhook(f,reversed_entity,'payout.reversed','evt_reversed'));runtime.process();svc.sync(auth=INV)
    g=svc.detail(auth=INV,case_id=cid)['exposure']['currencies']['INR']
    assert g['reversal_observed_minor']==g['committed_offline_provider_minor']==10000
    assert g['outstanding_minor']==0 and runtime.transport.counts()['unique_effects']==1


def test_recovery_requires_principal_and_confirmation_and_is_idempotent(banking):
    f=banking;case=changed(f);svc=f.fw.investigations;cid=case['case_id']
    req=RecoveryRequest(expected_version=case['version'],request_key='recover',operation_id='payment-1',confirmed=True,reason='cancel this proven undispatched operation')
    with pytest.raises(InvestigationError):svc.recover_reservation(auth=INV,case_id=cid,request=req)
    for confirm in (False,1,'yes'):
        with pytest.raises(ValidationError):RecoveryRequest.model_validate({**req.model_dump(),'confirmed':confirm})
    result=svc.recover_reservation(auth=f.principal,case_id=cid,request=req)
    assert result['state']=='COMPLETED' and result['result'][0]['result']=='released'
    assert svc.recover_reservation(auth=f.principal,case_id=cid,request=req)==result
    svc.sync(auth=INV)
    assert svc.detail(auth=INV,case_id=cid)['exposure']['currencies']['INR']['released_minor']==10000
    assert f.fw.provider.invocation_count(tenant='tenant')==0


def test_case_kind_specific_profiles_and_no_false_payout_dispute(banking):
    f=banking;prepared(f);svc=f.fw.investigations
    req=OpenCaseRequest(case_kind='MANDATE',category='INVALID_AUTHORITY',operation_id='payment-1',request_key='mandate',reason='review delegated authority')
    case=svc.open_case(auth=INV,request=req)
    pack=svc.prepare_package(auth=INV,case_id=case['case_id'],expected_version=case['version'],request_key='mandate-pkg')
    assert pack['package']['artifacts']['requirements.json']['profile']=='MANDATE'
    with pytest.raises(InvestigationError,match='not_a_customer_payment_dispute'):
        svc.open_case(auth=INV,request=req.model_copy(update={'case_kind':__import__('layer4_evidence.investigation.models',fromlist=['CaseKind']).CaseKind.CUSTOMER_PAYMENT_DISPUTE}))


def test_case_apis_authentication_pagination_and_versions(banking,monkeypatch):
    import httpx
    import main
    f=banking;case=changed(f)
    monkeypatch.setattr(main.app.state,'investigation_gateway',f.fw,raising=False)
    async def exercise():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app),base_url='http://local',auth=('tenant/investigator',INV[2])) as client:
            response=await client.get('/v1/local/investigations/cases',params={'limit':1})
            assert response.status_code==200,response.text
            assert response.json()['schema_version']=='razor-case-list-v1'
            cid=case['case_id'];data=(await client.get('/v1/local/investigations/cases/'+cid)).json()
            assert data['schema_version']=='razor-case-detail-v1'
            timeline=await client.get('/v1/local/investigations/cases/'+cid+'/timeline',params={'limit':2})
            assert len(timeline.json()['entries'])==2
            body={'expected_version':data['case']['version'],'request_key':'api-note','action':'NOTE','reason':'authenticated note'}
            assert (await client.post('/v1/local/investigations/cases/'+cid+'/actions',json=body)).status_code==200
            body['request_key']='stale'
            assert (await client.post('/v1/local/investigations/cases/'+cid+'/actions',json=body)).status_code==409
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app),base_url='http://local',auth=('tenant/agent',f.agent[2])) as client:
            assert (await client.get('/v1/local/investigations/cases')).status_code==403
    asyncio.run(exercise())


def test_exposure_currency_isolation_and_invalid_reference_rejected():
    from layer4_evidence.investigation.exposure import exposure
    def r(kind,data,op='op'):return {'kind':kind,'document':json.dumps(data),'operation_id':op}
    rows=[r('operation',{'operation':{'currency':'INR','total_minor':100}}),
        r('reservation',{'reservation_id':'r1','operation_id':'op','currency':'INR','amount':100}),
        r('financial_history',{'reservation_id':'r1','sequence':1,'after_state':'RESERVED'}),
        r('reservation',{'reservation_id':'r2','operation_id':'unknown','currency':'USD','amount':20},'unknown'),
        r('financial_history',{'reservation_id':'r2','sequence':2,'after_state':'OUTCOME_UNKNOWN'},'unknown')]
    result=exposure(rows)
    assert result['currencies']['INR']['outstanding_minor']==100
    assert result['currencies']['USD']['outstanding_minor']==20
    rows[1]=r('reservation',{'reservation_id':'r1','operation_id':'op','currency':'USD','amount':100})
    with pytest.raises(ValueError,match='currency_mismatch'):exposure(rows)


def test_assignment_policy_and_package_versions(banking):
    f=banking;case=duplicate(f);svc=f.fw.investigations;cid=case['case_id']
    assigned=svc.action(auth=INV,case_id=cid,request=ActionRequest(expected_version=case['version'],request_key='assign',action='ASSIGN',target='investigator',reason='assign within scope'))
    assert assigned['assigned_to']=='investigator'
    first=svc.prepare_package(auth=INV,case_id=cid,expected_version=assigned['version'],request_key='first')
    v=svc.detail(auth=INV,case_id=cid)['case']['version']
    svc.package_action(auth=INV,case_id=cid,package_id=first['package_id'],request=PackageAction(expected_version=v,request_key='return',action='RETURN_FOR_REVISION',expected_digest=first['package']['content_digest'],confirmed=True,reason='needs more review'))
    v=svc.detail(auth=INV,case_id=cid)['case']['version']
    second=svc.prepare_package(auth=INV,case_id=cid,expected_version=v,request_key='second')
    assert second['package_version']==first['package_version']+1
    assert svc.package(auth=INV,case_id=cid,package_id=first['package_id'])['package']==first['package']


def test_historical_package_excludes_later_notes(banking):
    f=banking;case=duplicate(f);svc=f.fw.investigations;cid=case['case_id']
    frozen=svc.timeline(auth=INV,case_id=cid,limit=500)
    svc.action(auth=INV,case_id=cid,request=ActionRequest(expected_version=case['version'],request_key='future',action='NOTE',reason='EXCLUDE_THIS_FUTURE_NOTE'))
    v=svc.detail(auth=INV,case_id=cid)['case']['version']
    package=svc.prepare_package(auth=INV,case_id=cid,expected_version=v,request_key='historical',cutoff_at=NOW,cutoff_sequence=frozen['watermark'])
    assert 'EXCLUDE_THIS_FUTURE_NOTE' not in json.dumps(package['package'])


def test_real_controller_advisory_is_bound_and_cannot_grant_authority(tmp_path):
    from tests.test_execution_firewall import setup,approved,AGENT,PRINCIPAL
    from financial_controller.adapters import assemble_local
    from financial_controller.models import ControllerConfig
    from financial_controller.cli import CONFIG
    fw=setup.__wrapped__(tmp_path)[0];approved(fw)
    inv=('t','investigator','local-advisory-investigator-secret')
    fw.identities.provision(tenant='t',subject='investigator',role='investigator',principal='person',secret=inv[2])
    context=assemble_local(fw,auth=AGENT,operation_id='op',include_semantic=False)
    config=ControllerConfig.model_validate_json(CONFIG.read_text())
    cid=fw.investigations.record_advisory(auth=inv,operation_id='op',context=context,config=config)
    assert fw.investigations.detail(auth=inv,case_id=cid)['case']['classification']=='ADVISORY_FINDING'
    with pytest.raises(InvestigationError,match='scope_mismatch'):
        fw.investigations.record_advisory(auth=inv,operation_id='op',context=context.model_copy(update={'operation_digest':'0'*64}),config=config)
    with pytest.raises(InvestigationError,match='agent_binding_mismatch'):
        fw.investigations.record_advisory(auth=inv,operation_id='op',context=context.model_copy(update={'agent_id':'foreign-agent'}),config=config)
    assert fw.provider.invocation_count(tenant='t')==0
    assert fw.ledger.account(tenant='t',contract_id='contract') is None


def test_authenticated_package_verification_and_unassessed_severity(banking):
    f=banking;case=duplicate(f);svc=f.fw.investigations
    assert case['severity']=='UNASSESSED'
    package=svc.prepare_package(auth=INV,case_id=case['case_id'],expected_version=case['version'],request_key='verify')
    assert svc.verify_stored_package(auth=INV,case_id=case['case_id'],package_id=package['package_id'])['valid']
    with pytest.raises(InvestigationError):svc.verify_stored_package(auth=f.agent,case_id=case['case_id'],package_id=package['package_id'])


def test_rejected_foreign_operation_reference_cannot_import_recovery_records(banking):
    from types import SimpleNamespace
    f=banking;case=changed(f)
    f.fw.recover_undispatched(auth=f.principal,cancel_operation_id='payment-1')
    other=('tenant','other-investigator','other-investigator-secret-000')
    f.fw.identities.provision(tenant='tenant',subject='other-investigator',role='investigator',principal='other',secret=other[2])
    # A server rejection can legitimately preserve a caller's foreign ID claim.
    # Such a claim must never authorize joining victim recovery/financial records.
    with f.fw._db() as db:
        db.execute('INSERT INTO native_rejections(tenant,principal,agent,operation_id,contract_id,obligation_id,reason,recorded_at) VALUES (?,?,?,?,?,?,?,?)',
            ('tenant','other','other-agent','payment-1','invoices','inv-1','authorization_restrictive',NOW.isoformat()))
    svc=f.fw.investigations;svc.sync(auth=other)
    foreign_case=svc.list_cases(auth=other,refresh=False)['cases'][0]
    timeline=svc.timeline(auth=other,case_id=foreign_case['case_id'],limit=500)
    kinds={r['kind'] for r in timeline['entries']}
    assert not {'operation','recovery','reservation','contract','permit','snapshot'} & kinds
    assert svc.detail(auth=other,case_id=foreign_case['case_id'])['exposure']['financial_records_available'] is False


def test_provider_failure_is_operational_case_not_fraud_and_keeps_exposure(offline):
    f=offline;prepared(f);f.fw.execute(auth=f.agent,operation_id='payment-1')
    svc=f.fw.investigations
    assert svc.list_cases(auth=INV)['cases']==[]
    runtime=f.fw.integration
    with f.fw._db() as db:key=db.execute('SELECT idem FROM provider_dispatches').fetchone()[0]
    failed=runtime.transport.set_status(key,'failed')
    runtime.receive(**webhook(f,failed,'payout.failed','failed_event'));runtime.process()
    case=svc.list_cases(auth=INV)['cases'][0]
    assert case['category']=='PAYMENT_FAILURE' and case['classification']=='OPERATIONAL_FAILURE'
    assert svc.detail(auth=INV,case_id=case['case_id'])['exposure']['currencies']['INR']['uncertain_minor']==10000
