"""Persistent investigations from actual local payment and existing A6 records."""
import argparse
import copy
import json
import resource
import sys
import time
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.demo_native_banking import fixture,prepared,approve,NOW
from scripts.demo_provider_integration import configure,webhook,SECRET
from execution_firewall import LocalFirewall,FirewallError
from layer4_evidence.investigation import verify_package
from layer4_evidence.investigation.models import ActionRequest,PackageAction,RecoveryRequest

INV=('tenant','investigator','synthetic-investigator-secret-09b')


def add_investigator(f):
    f.fw.identities.provision(tenant='tenant',subject='investigator',role='investigator',principal='person',secret=INV[2])
    return f


def run(output):
    output.mkdir(parents=True,exist_ok=False)
    measurements={'incident_sync_ms':[],'timeline_ms':[],'evidence_generation_ms':[]};results=[]
    def measure(label,fn):
        start=time.perf_counter_ns();result=fn();measurements[label].append((time.perf_counter_ns()-start)/1e6);return result
    def capture(f,label,reason):
        svc=f.fw.investigations
        measure('incident_sync_ms',lambda:svc.sync(auth=INV))
        case=svc.list_cases(auth=INV,refresh=False)['cases'][0];cid=case['case_id']
        timeline=measure('timeline_ms',lambda:svc.timeline(auth=INV,case_id=cid,limit=500))
        package=measure('evidence_generation_ms',lambda:svc.prepare_package(auth=INV,case_id=cid,
            expected_version=case['version'],request_key='package_'+label))
        valid=verify_package(package['package'],package['package']['content_digest']);assert valid['valid']
        (output/(label+'_package.json')).write_text(json.dumps(package['package'],indent=2)+'\n')
        entry={'scenario':label,'observed_reason':reason,'case_id':cid,'initial':svc.detail(auth=INV,case_id=cid),
            'timeline':timeline,'package_id':package['package_id'],'package_stage':package['stage'],'integrity':valid}
        results.append(entry);return entry,package
    # A: a real prepared operation becomes stale after trusted beneficiary revision.
    directory=output/'beneficiary';directory.mkdir();f=add_investigator(fixture(directory/'local.sqlite'));prepared(f)
    f.fw.evidence.ingest(auth=f.source,record=f.beneficiary.model_copy(update={'destination_ref':'synthetic:changed'}))
    try:f.fw.execute(auth=f.agent,operation_id='payment-1');raise AssertionError('stale payment dispatched')
    except FirewallError as exc:reason=str(exc)
    entry,package=capture(f,'beneficiary',reason);svc=f.fw.investigations
    case=svc.detail(auth=INV,case_id=entry['case_id'])['case']
    try:svc.action(auth=f.agent,case_id=case['case_id'],request=ActionRequest(expected_version=case['version'],request_key='bad',action='NOTE',reason='unauthorized'));raise AssertionError('agent edited case')
    except ValueError:entry['unauthorized_actor_rejected']=True
    triaged=svc.action(auth=INV,case_id=case['case_id'],request=ActionRequest(expected_version=case['version'],request_key='triage',action='TRANSITION',target='TRIAGED',reason='Review exact beneficiary revision'))
    recovery=RecoveryRequest(expected_version=triaged['version'],request_key='recover',operation_id='payment-1',confirmed=True,reason='Cancel the proven undispatched stale operation')
    entry['response']=svc.recover_reservation(auth=f.principal,case_id=case['case_id'],request=recovery)
    entry['repeat_response']=svc.recover_reservation(auth=f.principal,case_id=case['case_id'],request=recovery)
    svc.sync(auth=INV);entry['final']=svc.detail(auth=INV,case_id=case['case_id'])
    entry['simulator_invocations']=f.fw.provider.invocation_count(tenant='tenant')
    with f.fw._db() as db:entry['simulator_successful_effects']=db.execute("SELECT count(*) FROM simulated_provider_ops WHERE outcome='success'").fetchone()[0]
    # B/G/H: actual full settlement, distinct-operation duplicate, human review and local handoff.
    directory=output/'duplicate';directory.mkdir();f=add_investigator(fixture(directory/'local.sqlite'));prepared(f)
    f.fw.execute(auth=f.agent,operation_id='payment-1')
    try:approve(f,'duplicate-payment');raise AssertionError('duplicate accepted')
    except FirewallError as exc:reason=str(exc)
    entry,package=capture(f,'duplicate',reason);svc=f.fw.investigations;cid=entry['case_id']
    for action,key in [('REVIEW','review'),('SIMULATE_SUBMISSION','local_handoff')]:
        version=svc.detail(auth=INV,case_id=cid)['case']['version']
        package=svc.package_action(auth=INV,case_id=cid,package_id=package['package_id'],request=PackageAction(
            expected_version=version,request_key=key,action=action,expected_digest=package['package']['content_digest'],
            confirmed=True,reason='Human review and local evidence handoff only'))
    entry['preparation_stage']=package['stage']
    changed=copy.deepcopy(package['package']);changed['artifacts']['case_summary.json']['modified']=True
    entry['tamper_result']=verify_package(changed,package['package']['content_digest']);assert not entry['tamper_result']['valid']
    f.fw=LocalFirewall(f.fw.path,clock=lambda:NOW);f.fw.investigations.sync(auth=INV)
    entry['restart_case_id']=f.fw.investigations.list_cases(auth=INV)['cases'][0]['case_id'];assert entry['restart_case_id']==cid
    entry['audit']=f.fw.investigations.history(auth=INV,case_id=cid)
    entry['simulator_invocations']=f.fw.provider.invocation_count(tenant='tenant')
    with f.fw._db() as db:entry['simulator_successful_effects']=db.execute("SELECT count(*) FROM simulated_provider_ops WHERE outcome='success'").fetchone()[0]
    # C/D: one timeout case follows actual emulator settlement and later reversal.
    directory=output/'provider';directory.mkdir();f=add_investigator(configure(directory/'local.sqlite'));prepared(f)
    runtime=f.fw.integration;transport=runtime.transport;original=transport.request
    def timeout(*args,**kwargs):
        transport.plan(kwargs['headers']['X-Payout-Idempotency'],'timeout_after_accept')
        return original(*args,**kwargs)
    transport.request=timeout;f.fw.execute(auth=f.agent,operation_id='payment-1');transport.request=original
    entry,package=capture(f,'provider','AMBIGUOUS_TRANSPORT_OR_RESPONSE');svc=f.fw.investigations;cid=entry['case_id']
    with f.fw._db() as db:key=db.execute('SELECT idem FROM provider_dispatches').fetchone()[0]
    processed=transport.set_status(key,'processed');signed=webhook(f,processed,'payout.processed','evt_processed')
    runtime.receive(**signed);runtime.receive(**signed);runtime.process();svc.sync(auth=INV)
    entry['after_reconciliation']=svc.detail(auth=INV,case_id=cid)
    reversed_entity=transport.set_status(key,'reversed')
    runtime.receive(**webhook(f,reversed_entity,'payout.reversed','evt_reversed'));runtime.process();svc.sync(auth=INV)
    entry['after_reversal']=svc.detail(auth=INV,case_id=cid)
    current=svc.detail(auth=INV,case_id=cid)['case']
    finalpack=measure('evidence_generation_ms',lambda:svc.prepare_package(auth=INV,case_id=cid,
        expected_version=current['version'],request_key='after_reversal'))
    (output/'provider_reversal_package.json').write_text(json.dumps(finalpack['package'],indent=2)+'\n')
    entry['offline_transport']=transport.counts();entry['simulator_invocations']=f.fw.provider.invocation_count(tenant='tenant');entry['offline_emulated_effects']=transport.counts()['unique_effects']
    # E: import the existing A6 artifact, with explicit diagnostic/unverified scope.
    directory=output/'a6';directory.mkdir();f=add_investigator(fixture(directory/'local.sqlite'))
    packet=json.loads(Path('results/a6_evidence_packet.json').read_text())
    f.fw.investigations.import_diagnostic(auth=INV,packet=packet,source_id='existing-a6')
    entry,package=capture(f,'a6','PERSISTED_A6_ADVISORY_DIAGNOSTIC_NOT_PROOF_OF_CAUSE')
    entry['simulator_invocations']=f.fw.provider.invocation_count(tenant='tenant')
    with f.fw._db() as db:entry['simulator_successful_effects']=db.execute("SELECT count(*) FROM simulated_provider_ops WHERE outcome='success'").fetchone()[0]
    metrics={name:{'samples':len(values),'median_ms':sorted(values)[len(values)//2],'max_ms':max(values)} for name,values in measurements.items()}
    result={'run_version':'razor-financial-investigation-demo-v1','classification':'local_simulation_and_offline_emulator',
        'cases':len(results),'package_count':len(list(output.glob('*_package.json'))),'results':results,'latency':metrics,
        'max_process_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        'local_simulator_invocations':sum(r['simulator_invocations'] for r in results),
        'offline_provider_transport_calls':sum(r.get('offline_transport',{}).get('transport_calls',0) for r in results),
        'external_provider_requests':0,'external_dispute_submissions':0,'new_neural_inference_requests':0}
    # Successful effects are reported by rail, not confused with cases or denied attempts.
    result['local_simulator_effects']=sum(r.get('simulator_successful_effects',0) for r in results)
    result['offline_emulated_effects']=sum(r.get('offline_emulated_effects',0) for r in results)
    (output/'results.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:v for k,v in result.items() if k!='results'},indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True)
    run(parser.parse_args().output)
