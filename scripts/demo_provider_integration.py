"""Persisted offline RazorpayX-compatible lifecycle; no HTTP provider is available."""
import argparse
import hashlib
import hmac
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.demo_native_banking import fixture,prepared,approve,purchase_control,NOW
from execution_firewall import LocalFirewall,FirewallError
from payment_provider import AdapterConfig,ExternalExecutionDisabled
from integrations.razorpay.client import RazorpayClient

SECRET=b'synthetic-webhook-demo-phase09a2'


def configure(path):
    f=fixture(path)
    f.config=AdapterConfig(tenant_id='tenant',principal_id='person',provider_account_id='acc_fixtureA',
        mappings=({'beneficiary_id':'payee','destination_ref':'synthetic:supplier-a','destination_revision':1,'fund_account_id':'fa_fixtureA'},))
    f.fw=LocalFirewall(path,clock=lambda:NOW,provider_config=f.config,provider_webhook_secrets={'local':SECRET})
    return f


def webhook(f,entity,event,event_id,account=None):
    raw=json.dumps({'entity':'event','account_id':account or f.config.provider_account_id,'event':event,
        'payload':{'payout':{'entity':entity}}},sort_keys=True,separators=(',',':')).encode()
    return dict(raw=raw,signature=hmac.new(SECRET,raw,hashlib.sha256).hexdigest(),event_id=event_id)


def run(output):
    output.mkdir(parents=True,exist_ok=False)
    f=configure(output/'provider.sqlite');fw=f.fw;r=fw.integration;steps=[]
    prepared(f);steps.append({'case':'A_approved_mapping','result':fw.execute(auth=f.agent,operation_id='payment-1')})
    with fw._db() as db:dispatch=dict(db.execute('SELECT * FROM provider_dispatches').fetchone())
    request=json.loads(dispatch['request_json'])
    op=__import__('execution_firewall.models',fromlist=['parse_operation']).parse_operation(
        json.dumps(steps[0]['result']['operation']))
    try:r.adapter.validate_request(op,dispatch['evidence_digest'],{**request,'amount':1});raise AssertionError('tamper accepted')
    except ValueError as exc:steps.append({'case':'B_tamper','rejected':str(exc)})
    r.retry(auth=f.principal,operation_id='payment-1')
    steps.append({'case':'C_identical_retry','idempotency_key':dispatch['idem'],'counts':r.transport.counts()})
    try:r.transport.request('POST','/v1/payouts',headers={'X-Payout-Idempotency':dispatch['idem']},json={**request,'amount':9});raise AssertionError('conflict accepted')
    except ValueError as exc:steps.append({'case':'D_conflicting_key','rejected':str(exc)})
    r.transport.plan(dispatch['idem'],'timeout_after_accept');r.retry(auth=f.principal,operation_id='payment-1')
    steps.append({'case':'E_timeout','result':fw.inspect(auth=f.agent,operation_id='payment-1')})
    old_processing=r.transport.lookup(r.status('tenant','payment-1')['provider_id'])
    processed=r.transport.set_status(dispatch['idem'],'processed')
    signed=webhook(f,processed,'payout.processed','evt_processed')
    try:r.receive(**{**signed,'raw':signed['raw']+b' '});raise AssertionError('tampered signature accepted')
    except ValueError as exc:steps.append({'case':'G_tampered_webhook','rejected':str(exc)})
    with ThreadPoolExecutor(2) as pool:received=list(pool.map(lambda _:r.receive(**signed),range(2)))
    with ThreadPoolExecutor(2) as pool:applied=list(pool.map(lambda _:r.process(),range(2)))
    steps.append({'case':'F_H_signed_concurrent_duplicate','received':received,'processed':applied,'counts':r.transport.counts()})
    r.receive(**webhook(f,old_processing,'payout.initiated','evt_out_of_order'))
    steps.append({'case':'I_out_of_order','processing':r.process(),'state':r.status('tenant','payment-1')})
    r.receive(**webhook(f,{**processed,'reference_id':'unknown'},'payout.processed','evt_unknown'))
    foreign=r.receive(**webhook(f,processed,'payout.processed','evt_foreign',account='acc_foreign'))
    steps.append({'case':'J_unknown_or_foreign','foreign':foreign,'processed':r.process()})
    reversed_entity=r.transport.set_status(dispatch['idem'],'reversed')
    r.receive(**webhook(f,reversed_entity,'payout.reversed','evt_reversed'));r.process()
    steps.append({'case':'K_reversal_no_authority_restored','state':fw.inspect(auth=f.agent,operation_id='payment-1')})
    fw=LocalFirewall(fw.path,clock=lambda:NOW,provider_config=f.config,provider_webhook_secrets={'local':SECRET});f.fw=fw;r=fw.integration
    fw.recover_local();fw.execute(auth=f.agent,operation_id='payment-1')
    steps.append({'case':'L_restart','idempotency_key':dispatch['idem'],'counts':r.transport.counts()})
    try:approve(f,'duplicate-invoice');raise AssertionError('duplicate paid')
    except FirewallError as exc:steps.append({'case':'N_duplicate_invoice','rejected':str(exc),
        'incident':fw.banking.incident(auth=f.principal,operation_id='duplicate-invoice')})
    class Spy:
        calls=0
        def request(self,*args,**kwargs):self.calls+=1;raise AssertionError('external write reached transport')
    spy=Spy();client=RazorpayClient('synthetic-id','synthetic-secret',session=spy)
    try:client.create_mandate({});raise AssertionError('external write enabled')
    except ExternalExecutionDisabled as exc:steps.append({'case':'O_external_write','rejected':str(exc),'transport_calls':spy.calls})
    control=purchase_control(f)
    steps.append({'case':'P_purchase','result':control})
    other_dir=output/'undispatched';other_dir.mkdir();g=configure(other_dir/'local.sqlite');prepared(g)
    g.fw.evidence.ingest(auth=g.source,record=g.invoice.model_copy(update={'amount_minor':9000}))
    try:g.fw.execute(auth=g.agent,operation_id='payment-1');raise AssertionError('stale operation dispatched')
    except FirewallError:pass
    recovery=g.fw.recover_undispatched(auth=g.principal)
    steps.append({'case':'M_undispatched_recovery','first':recovery,'repeat':g.fw.recover_undispatched(auth=g.principal),
        'counts':g.fw.integration.transport.counts(),'state':g.fw.inspect(auth=g.agent,operation_id='payment-1')})
    result={'run_version':'razor-provider-offline-v1','classification':'offline_emulator_not_real_Razorpay',
        'offline_transport':r.transport.counts(),'local_simulator_invocations':fw.provider.invocation_count(tenant='tenant'),
        'local_simulator_successful_effects':1,'external_provider_API_requests':0,'neural_requests':0,
        'ledger_consistency_errors':fw.ledger.check_consistency(),
        'provider_evidence':r.export('tenant','payment-1'),'steps':steps}
    with fw._db() as db:
        result['local_simulator_successful_effects']=db.execute("SELECT count(*) FROM simulated_provider_ops WHERE outcome='success'").fetchone()[0]
    (output/'results.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:v for k,v in result.items() if k not in ('steps','provider_evidence')},indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True)
    run(parser.parse_args().output)
