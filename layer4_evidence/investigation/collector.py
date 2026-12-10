"""Scope-safe read adapters. Mutable projections are never backdated to creation."""
import json
from datetime import datetime
from .codec import redact


def collect(db,tenant,principal,operation_id,now,limit=1000):
    result=[]
    def add(kind,key,payload,available=None,occurred=None,order=0,trust='server_observed_local'):
        # The service validates aware timestamps and bounds documents on persistence.
        result.append(dict(kind=kind,source_key=key,payload=redact(payload),available_at=available or now,
            occurred_at=occurred,source_order=order,trust=trust,operation_id=operation_id))
    op=db.execute('SELECT * FROM local_operations WHERE tenant=? AND principal=? AND operation_id=?',
        (tenant,principal,operation_id)).fetchone()
    contract_id=None;revision=None;obligation_id=None
    if op:
        operation=json.loads(op['operation_json']);contract_id=operation['contract_id'];revision=operation['contract_revision']
        obligation_id=operation.get('obligation_id')
        add('operation','operation:'+operation_id,{'operation':operation,'operation_digest':op['digest']},op['created_at'],op['created_at'])
        add('operation_projection','operation_projection:'+operation_id,
            {k:op[k] for k in ('state','reason','approval_id','reservation_id','permit_id')},trust='current_projection_observed_at_capture')
        snapshot=db.execute('SELECT * FROM evidence_snapshots WHERE tenant=? AND operation_id=?',(tenant,operation_id)).fetchone()
        if snapshot:
            data=json.loads(snapshot['document'])
            add('snapshot','snapshot:'+snapshot['digest'],{'snapshot':data,'snapshot_digest':snapshot['digest']},data['created_at'],data['created_at'])
            # Preserve both approved and later source revisions, rather than merely
            # exporting a denial reason without the financial fact that changed.
            for source in data.get('sources',[]):
                versions=db.execute('SELECT * FROM financial_records WHERE tenant=? AND principal=? AND kind=? AND record_id=? ORDER BY revision LIMIT ?',
                    (tenant,principal,source['kind'],source['record_id'],limit+1)).fetchall()
                if len(versions)>limit:raise ValueError('financial_source_revision_limit_requires_review')
                for version in versions:
                    add('financial_source','financial_source:'+version['kind']+':'+version['record_id']+':'+str(version['revision']),
                        dict(version),version['available_at'],None,version['revision'],
                        'authenticated_field_specific_local_source_not_external_bank_verification')

        for a in db.execute('SELECT * FROM local_approvals WHERE tenant=? AND principal=? AND operation_digest=?',
                (tenant,principal,op['digest'])):
            add('approval_projection','approval:'+a['approval_id'],dict(a),trust='current_projection_observed_at_capture')
        for p in db.execute('SELECT * FROM local_permits WHERE tenant=? AND operation_id=?',(tenant,operation_id)):
            add('permit','permit:'+p['permit_id'],dict(p),p['created_at'],p['consumed_at'])
        if op['risk_json']:
            add('risk_projection','risk:'+operation_id,json.loads(op['risk_json']),trust='current_analytical_projection_not_financial_authority')
    rejections=db.execute('SELECT * FROM native_rejections WHERE tenant=? AND principal=? AND operation_id=? ORDER BY sequence LIMIT ?',
        (tenant,principal,operation_id,limit)).fetchall()
    for r in rejections:
        if contract_id is None:contract_id=r['contract_id']
        if obligation_id is None:obligation_id=r['obligation_id']
        add('native_rejection','native_rejection:'+str(r['sequence']),dict(r),r['recorded_at'],r['recorded_at'],r['sequence'],
            'server_rejection_with_caller_supplied_request_references')
    if contract_id:
        # All revisions of this scoped contract; principal check prevents cross-principal joins.
        for c in db.execute('SELECT * FROM contracts WHERE tenant=? AND contract_id=? ORDER BY revision',(tenant,contract_id)):
            data=json.loads(c['envelope_json'])
            if data['contract']['principal_id']!=principal:continue
            registered=db.execute("SELECT recorded_at FROM behaviour_events WHERE tenant=? AND principal=? AND contract_id=? AND revision=? AND event_type='contract_registered' ORDER BY sequence LIMIT 1",
                (tenant,principal,contract_id,c['revision'])).fetchone()
            add('contract','contract:'+contract_id+':'+str(c['revision']),{'envelope':data,'contract_digest':c['digest']},
                registered[0] if registered else now,data['contract']['issued_at'],c['revision'],'locally_signed_contract_not_external_bank_verification')
    for event in db.execute('''SELECT * FROM behaviour_events WHERE tenant=? AND principal=? AND
            (operation_id=? OR (operation_id IS NULL AND contract_id=?)) ORDER BY sequence LIMIT ?''',
            (tenant,principal,operation_id,contract_id,limit)):
        data=dict(event);data['payload']=json.loads(data.pop('payload_json'))
        add('journal','journal:'+event['event_id'],data,event['recorded_at'],event['occurred_at'],event['sequence'],event['source_class'])
    reservations=db.execute('SELECT * FROM financial_reservations WHERE tenant=? AND principal=? AND operation_id=?',
        (tenant,principal,operation_id)).fetchall()
    for r in reservations:
        immutable={k:r[k] for k in ('reservation_id','operation_id','principal','agent','contract_id','revision',
            'transaction_digest','amount','currency','created_at','expires_at','authorization_digest')}
        add('reservation','reservation:'+r['reservation_id'],immutable,r['created_at'],r['created_at'])
        for h in db.execute('SELECT * FROM financial_history WHERE reservation_id=? ORDER BY sequence LIMIT ?',(r['reservation_id'],limit)):
            add('financial_history','financial_history:'+str(h['sequence']),dict(h),h['recorded_at'],h['recorded_at'],h['sequence'],'authoritative_local_ledger')
        for e in db.execute('SELECT * FROM financial_events WHERE tenant=? AND reservation_id=?',(tenant,r['reservation_id'])):
            add('reconciliation','reconciliation:'+e['event_id'],dict(e),e['recorded_at'],e['recorded_at'],trust='local_simulated_reconciliation')
    for r in db.execute('SELECT e.* FROM local_recovery_events e JOIN local_operations o ON o.tenant=e.tenant AND o.operation_id=e.operation_id WHERE e.tenant=? AND e.operation_id=? AND o.principal=?',(tenant,operation_id,principal)):
        add('recovery','recovery:'+operation_id,dict(r),r['recorded_at'],r['recorded_at'])
    # Rejected purchase operations may not yet have canonical rows. Only journal events
    # with explicit principal scope above are imported; tenant-only attempt tables are excluded.
    exists=lambda table:bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone())
    if exists('provider_dispatches'):
        dispatch=db.execute('SELECT * FROM provider_dispatches WHERE tenant=? AND principal=? AND operation_id=?',
            (tenant,principal,operation_id)).fetchone()
        if dispatch:
            d={k:dispatch[k] for k in ('provider','environment','account_id','operation_digest','contract_digest','evidence_digest',
                'approval_id','reservation_id','permit_id','request_digest','idem','created_at')}
            add('provider_dispatch','provider_dispatch:'+operation_id,d,dispatch['created_at'],dispatch['created_at'],trust='offline_provider_fixture')
            for a in db.execute('SELECT * FROM provider_attempts WHERE tenant=? AND operation_id=? ORDER BY sequence LIMIT ?',
                    (tenant,operation_id,limit)):
                # Attempt results are mutable; STARTED and final results have separate availability.
                add('provider_attempt_started','provider_attempt_started:'+str(a['sequence']),
                    {'sequence':a['sequence'],'started_at':a['started_at'],'result':'POSSIBLE_RECEIPT'},a['started_at'],a['started_at'],a['sequence'],'offline_provider_fixture')
                if not a['finished_at']:
                    add('provider_attempt_unfinished_projection','provider_attempt_unfinished:'+str(a['sequence']),
                        dict(a),trust='unfinished_attempt_observed_at_capture_possible_receipt')
                if a['finished_at']:
                    add('provider_attempt_result','provider_attempt_result:'+str(a['sequence']),dict(a),a['finished_at'],a['finished_at'],a['sequence'],'offline_provider_fixture')
            request=db.execute('SELECT request_json FROM provider_dispatches WHERE tenant=? AND operation_id=?',(tenant,operation_id)).fetchone()
            reference=json.loads(request[0])['reference_id']
            for w in db.execute("SELECT * FROM provider_inbox WHERE account_id=? AND json_extract(CAST(body AS TEXT),'$.payload.payout.entity.reference_id')=? LIMIT ?",
                    (dispatch['account_id'],reference,limit)):
                raw=json.loads(w['body']);entity=raw.get('payload',{}).get('payout',{}).get('entity',{})
                receipt={k:w[k] for k in ('event_id','payload_digest','received_at','secret_id')}
                receipt.update({'event':raw.get('event'),'entity':redact(entity),
                    'provider_reported_time':raw.get('created_at'),'time_trust':'provider_reported_not_server_time'})
                add('webhook_receipt','webhook:'+w['event_id'],receipt,w['received_at'],None,trust='authenticated_offline_account_observation')
                add('webhook_processing_projection','webhook_processing:'+w['event_id'],
                    {k:w[k] for k in ('event_id','state','reason','duplicate_count')},trust='current_processing_projection_observed_at_capture')
            for o in db.execute('SELECT * FROM provider_observations WHERE tenant=? AND operation_id=? ORDER BY sequence LIMIT ?',
                    (tenant,operation_id,limit)):
                add('provider_observation','provider_observation:'+str(o['sequence']),dict(o),o['recorded_at'],None,o['sequence'],'offline_provider_fixture')
            for a in db.execute('SELECT * FROM provider_adjustments WHERE tenant=? AND operation_id=?',(tenant,operation_id)):
                add('provider_adjustment','provider_adjustment:'+operation_id+':'+a['kind'],dict(a),a['recorded_at'],None,trust='offline_reversal_observation_not_restored_authority')
    if op:
        provider_ref='sim-'+__import__('hashlib').sha256(f'{tenant}\x00{operation_id}'.encode()).hexdigest()[:32]
        effect=db.execute('SELECT * FROM simulated_provider_ops WHERE tenant=? AND provider_ref=?',(tenant,provider_ref)).fetchone()
        if effect:add('simulator_projection','simulator:'+provider_ref,dict(effect),trust='current_local_simulator_projection_observed_at_capture')
    if len(result)>limit:raise ValueError('source_evidence_limit_requires_scoped_review')
    return result,obligation_id
