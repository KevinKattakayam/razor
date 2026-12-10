"""Offline-only gateway, durable provider and raw webhook security regressions."""
import copy
import hashlib
import hmac
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest
from pydantic import ValidationError
from scripts.demo_native_banking import fixture,prepared,approve,NOW,purchase_control
from execution_firewall import LocalFirewall,FirewallError
from payment_provider import AdapterConfig,ExternalExecutionDisabled
from payment_provider.policy import require_offline

SECRET=b'synthetic-webhook-secret-phase09a2'


def configured(path):
    f=fixture(path)
    config=AdapterConfig(tenant_id='tenant',principal_id='person',provider_account_id='acc_fixtureA',
        mappings=({'beneficiary_id':'payee','destination_ref':'synthetic:supplier-a',
            'destination_revision':1,'fund_account_id':'fa_fixtureA'},))
    f.config=config
    f.fw=LocalFirewall(path,clock=lambda:NOW,provider_config=config,provider_webhook_secrets={'current':SECRET,'previous':b'synthetic-previous-webhook-secret'})
    return f


@pytest.fixture
def provider(tmp_path):return configured(tmp_path/'provider.sqlite')


def dispatch(f):
    prepared(f)
    f.fw.execute(auth=f.agent,operation_id='payment-1')
    return row(f)


def row(f):
    with f.fw._db() as db:return dict(db.execute('SELECT * FROM provider_dispatches').fetchone())


def entity(f,status='processed'):
    return f.fw.integration.transport.set_status(row(f)['idem'],status)


def payload(f,data,event=None,account=None):
    event=event or {'processing':'payout.initiated','processed':'payout.processed','reversed':'payout.reversed',
        'queued':'payout.queued','failed':'payout.failed'}.get(data['status'],'payout.updated')
    return json.dumps({'entity':'event','account_id':account or f.config.provider_account_id,'event':event,
        'payload':{'payout':{'entity':data}}},sort_keys=True,separators=(',',':')).encode()


def receive(f,data,event_id='evt_1',**changes):
    raw=payload(f,data,**changes)
    return f.fw.integration.receive(raw=raw,signature=hmac.new(SECRET,raw,hashlib.sha256).hexdigest(),event_id=event_id)


def test_mapping_binding_success_restart_and_duplicates(provider):
    f=provider;r=dispatch(f);request=json.loads(r['request_json'])
    assert request['purpose']=='vendor bill' and request['fund_account_id']=='fa_fixtureA'
    assert request['notes']['razor_operation_digest']==r['operation_digest']
    assert len(r['idem'])==36
    before=f.fw.inspect(auth=f.agent,operation_id='payment-1')
    assert before['financial_account']['uncertain']==10000 and before['state']=='OUTCOME_UNKNOWN'
    receive(f,entity(f));assert f.fw.integration.process()[0]['state']=='APPLIED'
    receive(f,entity(f),'different_event');f.fw.integration.process()
    f.fw=LocalFirewall(f.fw.path,clock=lambda:NOW,provider_config=f.config,provider_webhook_secrets={'current':SECRET})
    f.fw.recover_local();f.fw.execute(auth=f.agent,operation_id='payment-1')
    assert row(f)['idem']==r['idem']
    assert f.fw.inspect(auth=f.agent,operation_id='payment-1')['financial_account']['committed']==10000
    assert f.fw.integration.transport.counts()['unique_effects']==1
    assert f.fw.integration.transport.counts()['dispatch_calls']==1
    assert f.fw.ledger.check_consistency()==[]
    with pytest.raises(FirewallError,match='allocated_or_settled'):approve(f,'duplicate-invoice')


@pytest.mark.parametrize('field,value',[('amount',999),('currency','USD'),('fund_account_id','fa_fixtureB'),
    ('purpose','refund'),('mode','NEFT'),('reference_id','changed'),('notes',{})])
def test_request_substitution_rejected(provider,field,value):
    f=provider;dispatch(f);r=row(f)
    with f.fw._db() as db:op=__import__('execution_firewall.models',fromlist=['parse_operation']).parse_operation(db.execute('SELECT operation_json FROM local_operations').fetchone()[0])
    changed={**json.loads(r['request_json']),field:value}
    with pytest.raises(ValueError,match='binding_mismatch'):f.fw.integration.adapter.validate_request(op,r['evidence_digest'],changed)
    assert f.fw.integration.transport.counts()['dispatch_calls']==1


@pytest.mark.parametrize('mode',['EXTERNAL_TEST_READ_ONLY','EXTERNAL_TEST_WRITE_DISABLED','EXTERNAL_LIVE_DISABLED'])
def test_environment_unreachable(provider,mode):
    with pytest.raises(ValidationError):AdapterConfig.model_validate({**provider.config.model_dump(),'environment':mode})


def test_external_wrapper_and_arbitrary_transport_blocked_before_call(monkeypatch):
    from integrations.razorpay.client import RazorpayClient
    class Spy:
        calls=0
        def request(self,*a,**k):self.calls+=1;raise AssertionError('external transport reached')
    spy=Spy();client=RazorpayClient('synthetic-id','synthetic-secret',session=spy,api_base_url='https://attacker.invalid')
    monkeypatch.setenv('RAZOR_ENABLE_EXTERNAL_WRITES','1')
    with pytest.raises(ExternalExecutionDisabled):client.create_mandate({})
    with pytest.raises(ExternalExecutionDisabled):client.fetch_dispute('synthetic')
    assert spy.calls==0
    with pytest.raises(ExternalExecutionDisabled):require_offline(spy)


def test_stable_retry_conflict_and_timeout_exposure(provider):
    f=provider;prepared(f)
    transport=f.fw.integration.transport;original=transport.request
    def timeout(*args,**kwargs):
        transport.plan(kwargs['headers']['X-Payout-Idempotency'],'timeout_after_accept')
        return original(*args,**kwargs)
    transport.request=timeout
    assert f.fw.execute(auth=f.agent,operation_id='payment-1')['state']=='OUTCOME_UNKNOWN'
    r=row(f);assert f.fw.recover_undispatched(auth=f.principal,cancel_operation_id='payment-1')==[]
    transport.request=original;transport.plan(r['idem'],'processing')
    f.fw.integration.retry(auth=f.principal,operation_id='payment-1')
    assert row(f)['idem']==r['idem'] and transport.counts()['unique_payouts']==1
    modified={**json.loads(r['request_json']),'amount':1}
    with pytest.raises(ValueError,match='idempotency_conflict'):
        transport.request('POST','/v1/payouts',headers={'X-Payout-Idempotency':r['idem']},json=modified)
    assert transport.counts()['dispatch_calls']==3
    assert f.fw.inspect(auth=f.agent,operation_id='payment-1')['financial_account']['uncertain']==10000


@pytest.mark.parametrize('signature',[None,'bad','0'*64])
def test_invalid_raw_signature_rejected(provider,signature):
    with pytest.raises(ValueError):provider.fw.integration.receive(raw=b'{}',signature=signature,event_id='evt')
    with provider.fw._db() as db:assert db.execute('SELECT count(*) FROM provider_inbox').fetchone()[0]==0


def test_signature_raw_bytes_rotation_size_and_event_id(provider):
    f=provider;dispatch(f);raw=payload(f,entity(f))
    sig=hmac.new(SECRET,raw,hashlib.sha256).hexdigest()
    with pytest.raises(ValueError):f.fw.integration.receive(raw=raw+b' ',signature=sig,event_id='evt')
    with pytest.raises(ValueError):f.fw.integration.receive(raw=b'x'*65537,signature=sig,event_id='evt')
    with pytest.raises(ValueError):f.fw.integration.receive(raw=raw,signature=sig,event_id=None)
    previous=hmac.new(b'synthetic-previous-webhook-secret',raw,hashlib.sha256).hexdigest()
    assert f.fw.integration.receive(raw=raw,signature=previous,event_id='rotated')['state']=='PENDING'


def test_concurrent_duplicate_deliveries_and_processing(provider):
    f=provider;dispatch(f);data=entity(f)
    with ThreadPoolExecutor(2) as pool:results=list(pool.map(lambda _:receive(f,data),range(2)))
    assert {r['state'] for r in results}=={'PENDING','DUPLICATE'}
    with ThreadPoolExecutor(2) as pool:list(pool.map(lambda _:f.fw.integration.process(),range(2)))
    assert f.fw.inspect(auth=f.agent,operation_id='payment-1')['financial_account']['committed']==10000
    with f.fw._db() as db:
        assert db.execute('SELECT count(*) FROM financial_events').fetchone()[0]==1
        assert db.execute('SELECT duplicate_count FROM provider_inbox').fetchone()[0]==1


@pytest.mark.parametrize('change',[{'amount':999},{'currency':'USD'},{'fund_account_id':'fa_fixtureB'},
    {'status':'unknown'}, {'purpose':'refund'},{'fees':100}])
def test_financial_mismatch_quarantined(provider,change):
    f=provider;dispatch(f);receive(f,{**entity(f),**change})
    assert f.fw.integration.process()[0]['state']=='QUARANTINED'
    assert f.fw.inspect(auth=f.agent,operation_id='payment-1')['financial_account']['uncertain']==10000


def test_unknown_account_operation_and_conflicting_event_ids(provider):
    f=provider;dispatch(f);data=entity(f)
    assert receive(f,data,'account',account='acc_foreign')['state']=='QUARANTINED'
    receive(f,{**data,'reference_id':'unknown'},'unknown')
    assert f.fw.integration.process()[0]['state']=='QUARANTINED'
    receive(f,data,'identity')
    assert receive(f,{**data,'amount':1},'identity')['state']=='QUARANTINED'
    f.fw.integration.process()
    with f.fw._db() as db:assert db.execute('SELECT count(*) FROM provider_conflicts').fetchone()[0]==1


def test_out_of_order_reversal_and_no_authority_restoration(provider):
    f=provider;dispatch(f);receive(f,entity(f));f.fw.integration.process()
    receive(f,entity(f,'processing'),'late');f.fw.integration.process()
    assert f.fw.integration.status('tenant','payment-1')['status']=='processed'
    receive(f,entity(f,'reversed'),'reversal');f.fw.integration.process()
    view=f.fw.inspect(auth=f.agent,operation_id='payment-1')
    assert view['financial_account']['committed']==10000 and view['obligation']['state']=='SETTLED'
    assert f.fw.integration.export('tenant','payment-1')['adjustments']
    assert f.fw.integration.status('tenant','payment-1')['review_required']==1
    with pytest.raises(FirewallError):approve(f,'repaid-after-reversal')
    assert f.fw.ledger.check_consistency()==[]


def test_interrupted_processing_rollback_and_bounded_retry(provider):
    f=provider;dispatch(f);receive(f,entity(f))
    apply=f.fw.integration._apply
    def interrupted(*args):apply(*args);raise RuntimeError('injected crash after account change')
    f.fw.integration._apply=interrupted
    assert f.fw.integration.process()[0]['state']=='FAILED_PROCESSING'
    assert f.fw.inspect(auth=f.agent,operation_id='payment-1')['financial_account']['uncertain']==10000
    f.fw.integration._apply=apply
    assert f.fw.integration.retry_failed()[0]['state']=='APPLIED'
    assert f.fw.ledger.check_consistency()==[]


def test_authorization_commit_crash_restart_never_blindly_resends(provider):
    f=provider;prepared(f)
    original=f.fw.integration.invoke
    def crash(**kwargs):raise RuntimeError('before transport invocation')
    f.fw.integration.invoke=crash
    assert f.fw.execute(auth=f.agent,operation_id='payment-1')['state']=='DISPATCH_PENDING'
    r=row(f)
    assert f.fw.integration.transport.counts()['dispatch_calls']==0
    with pytest.raises(FirewallError,match='configuration_required'):LocalFirewall(f.fw.path,clock=lambda:NOW)
    f.fw=LocalFirewall(f.fw.path,clock=lambda:NOW,provider_config=f.config,provider_webhook_secrets={'current':SECRET})
    f.fw.recover_local();f.fw.execute(auth=f.agent,operation_id='payment-1')
    assert row(f)['idem']==r['idem'] and f.fw.integration.transport.counts()['dispatch_calls']==0
    assert f.fw.recover_undispatched(auth=f.principal,cancel_operation_id='payment-1')==[]


def test_legacy_purchase_and_safe_undispatched_recovery(provider):
    f=provider
    result=purchase_control(f)
    assert result['status']['state']=='COMMITTED' and result['quantities'][0]['available']==4
    assert f.fw.integration.transport.counts()['dispatch_calls']==0
    assert f.fw.provider.invocation_count(tenant='tenant')==1


def test_layer4_includes_provider_evidence_without_request_secrets(provider):
    from layer4_evidence.assembler import EvidenceAssembler
    from layer4_evidence.financial_binding import attach_financial_binding
    f=provider;dispatch(f);receive(f,entity(f));f.fw.integration.process()
    packet=EvidenceAssembler().assemble(transaction={},mandate_snapshot={},layer1={},layer2={},layer3={},session_timeline=[])
    output=attach_financial_binding(packet,firewall=f.fw,auth=f.principal,operation_id='payment-1',operation_digest=row(f)['operation_digest'])
    provider_evidence=output['financial_evidence_binding']['provider_integration']
    assert provider_evidence['verified_webhook_references'][0]['state']=='APPLIED'
    assert provider_evidence['request_digest']==row(f)['request_digest']
    assert '0000000000000000' not in json.dumps(provider_evidence)
    assert SECRET.decode() not in json.dumps(output)


def test_pending_identity_conflict_cannot_apply_first_payload(provider):
    f=provider;dispatch(f);data=entity(f)
    receive(f,data,'reused')
    receive(f,{**data,'amount':9},'reused')
    assert f.fw.integration.process()==[]
    assert f.fw.inspect(auth=f.agent,operation_id='payment-1')['financial_account']['uncertain']==10000


def test_terminal_conflict_and_out_of_order_failure_do_not_restore_authority(provider):
    f=provider;dispatch(f)
    receive(f,entity(f,'failed'),'failed');f.fw.integration.process()
    receive(f,entity(f,'processing'),'older');f.fw.integration.process()
    assert f.fw.integration.status('tenant','payment-1')['status']=='failed'
    receive(f,entity(f),'conflicting')
    assert f.fw.integration.process()[0]['state']=='QUARANTINED'
    assert f.fw.integration.status('tenant','payment-1')['review_required']==1
    assert f.fw.inspect(auth=f.agent,operation_id='payment-1')['financial_account']['uncertain']==10000


def test_attempt_bound_and_authentication_failure_no_blind_retry(provider):
    f=provider;dispatch(f);r=row(f);transport=f.fw.integration.transport
    transport.plan(r['idem'],'rate_limit')
    f.fw.integration.retry(auth=f.principal,operation_id='payment-1')
    f.fw.integration.retry(auth=f.principal,operation_id='payment-1')
    with pytest.raises(FirewallError,match='attempt_limit'):f.fw.integration.retry(auth=f.principal,operation_id='payment-1')
    assert transport.counts()['dispatch_calls']==3


def test_webhook_http_endpoint_persists_before_ack(provider,monkeypatch):
    import asyncio
    import httpx
    import main
    f=provider;dispatch(f);raw=payload(f,entity(f))
    monkeypatch.setattr(main.app.state,'offline_payment_gateway',f.fw,raising=False)
    async def check():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app),base_url='http://local') as client:
            response=await client.post('/v1/webhooks/razorpay',content=raw,headers={
                'X-Razorpay-Signature':hmac.new(SECRET,raw,hashlib.sha256).hexdigest(),'x-razorpay-event-id':'http_evt'})
            assert response.status_code==200 and response.json()['state']=='PENDING'
            with f.fw._db() as db:assert db.execute('SELECT count(*) FROM provider_inbox').fetchone()[0]==1
            rejected=await client.post('/v1/webhooks/razorpay',content=raw,headers={'X-Razorpay-Signature':'wrong'})
            assert rejected.status_code==400
    asyncio.run(check())


def test_webhook_configuration_default_is_unavailable(monkeypatch):
    import asyncio
    import httpx
    import main
    monkeypatch.setattr(main.app.state,'offline_payment_gateway',None,raising=False)
    async def check():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app),base_url='http://local') as client:
            response=await client.post('/v1/webhooks/razorpay',content=b'{}')
            assert response.status_code==503
    asyncio.run(check())
