"""Durable offline dispatch and authenticated inbox using the gateway's SQLite ledger."""
import hashlib
import hmac
import json
import re
import uuid
from datetime import datetime
from authorization.contracts import canonical,utc
from execution_firewall.local import FirewallError
from execution_firewall.models import parse_operation
from .adapter import AdapterConfig,RazorpayXAdapter,digest
from .transport import OfflineTransport
from .policy import require_offline


class OfflinePayoutRuntime:
    def __init__(self,fw,config,secrets):
        self.fw=fw;self.config=AdapterConfig.model_validate(config.model_dump())
        self.adapter=RazorpayXAdapter(self.config);self.transport=OfflineTransport(fw.path)
        self.__capability=object()
        if (not isinstance(secrets,dict) or not 1<=len(secrets)<=2 or
            any(not isinstance(k,str) or not isinstance(v,bytes) or len(v)<20 for k,v in secrets.items())):
            raise ValueError('explicit_local_webhook_secrets_required')
        self.__secrets=dict(secrets)
        with fw._db() as db:
            db.executescript('''
            CREATE TABLE IF NOT EXISTS provider_settings (singleton INTEGER PRIMARY KEY,config_digest TEXT);
            CREATE TABLE IF NOT EXISTS provider_dispatches (
              tenant TEXT,operation_id TEXT,principal TEXT,provider TEXT,environment TEXT,account_id TEXT,
              operation_digest TEXT,contract_digest TEXT,evidence_digest TEXT,approval_id TEXT,reservation_id TEXT,
              permit_id TEXT,request_json TEXT,request_digest TEXT,idem TEXT UNIQUE,config_digest TEXT,created_at TEXT,
              PRIMARY KEY(tenant,operation_id));
            CREATE TABLE IF NOT EXISTS provider_states (tenant TEXT,operation_id TEXT,provider_id TEXT UNIQUE,
              status TEXT,review_required INTEGER DEFAULT 0,last_reason TEXT,PRIMARY KEY(tenant,operation_id));
            CREATE TABLE IF NOT EXISTS provider_attempts (sequence INTEGER PRIMARY KEY AUTOINCREMENT,
              tenant TEXT,operation_id TEXT,started_at TEXT,finished_at TEXT,result TEXT);
            CREATE TABLE IF NOT EXISTS provider_inbox (account_id TEXT,event_id TEXT,payload_digest TEXT,
              body BLOB,received_at TEXT,secret_id TEXT,state TEXT,reason TEXT,duplicate_count INTEGER DEFAULT 0,
              PRIMARY KEY(account_id,event_id));
            CREATE TABLE IF NOT EXISTS provider_conflicts (account_id TEXT,event_id TEXT,payload_digest TEXT,
              recorded_at TEXT,PRIMARY KEY(account_id,event_id,payload_digest));
            CREATE TABLE IF NOT EXISTS provider_observations (sequence INTEGER PRIMARY KEY AUTOINCREMENT,
              tenant TEXT,operation_id TEXT,source_id TEXT,status TEXT,reason TEXT,recorded_at TEXT);
            CREATE TABLE IF NOT EXISTS provider_adjustments (tenant TEXT,operation_id TEXT,kind TEXT,
              event_id TEXT,amount_minor INTEGER,recorded_at TEXT,PRIMARY KEY(tenant,operation_id,kind));
            ''')
            for table in ('provider_dispatches','provider_observations','provider_adjustments','provider_conflicts'):
                for action in ('UPDATE','DELETE'):
                    db.execute(f"CREATE TRIGGER IF NOT EXISTS immutable_{table}_{action} BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT,'immutable_provider_evidence'); END")
            db.execute('BEGIN IMMEDIATE')
            previous=db.execute('SELECT config_digest FROM provider_settings WHERE singleton=1').fetchone()
            expected=digest(self.config.model_dump(mode='json'))
            if previous and previous[0]!=expected:raise ValueError('provider_configuration_change_requires_review')
            db.execute('INSERT OR IGNORE INTO provider_settings VALUES (1,?)',(expected,))
    def _grant_gateway(self):return self.__capability
    def _now(self):return utc(self.fw.clock()).isoformat()
    def prepare_dispatch(self,db,operation,*,approval_id,reservation_id,permit_id):
        binding=db.execute("SELECT digest FROM evidence_bindings WHERE tenant=? AND operation_id=? AND stage='permit' AND reference=?",
            (operation.tenant_id,operation.operation_id,permit_id)).fetchone()
        if not binding:raise FirewallError('provider_permit_snapshot_binding_missing')
        try:request=self.adapter.build_request(operation,binding[0])
        except ValueError as exc:raise FirewallError(str(exc)) from exc
        existing=db.execute('SELECT * FROM provider_dispatches WHERE tenant=? AND operation_id=?',
            (operation.tenant_id,operation.operation_id)).fetchone()
        if existing:raise FirewallError('provider_dispatch_already_authorized')
        db.execute('INSERT INTO provider_dispatches VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
            (operation.tenant_id,operation.operation_id,operation.principal_id,'RAZORPAYX',self.config.environment,
             self.config.provider_account_id,operation.digest(),operation.contract_digest,binding[0],approval_id,
             reservation_id,permit_id,canonical(request).decode(),digest(request),str(uuid.uuid4()),
             digest(self.config.model_dump(mode='json')),self._now()))
        db.execute("INSERT INTO provider_states VALUES (?,?,NULL,'authorized',0,NULL)",(operation.tenant_id,operation.operation_id))
    def _row(self,db,tenant,operation_id):
        row=db.execute('SELECT * FROM provider_dispatches WHERE tenant=? AND operation_id=?',(tenant,operation_id)).fetchone()
        if row is None:raise FirewallError('provider_dispatch_missing')
        return row
    def _validate_saved(self,db,row):
        stored=db.execute('SELECT * FROM local_operations WHERE tenant=? AND operation_id=?',(row['tenant'],row['operation_id'])).fetchone()
        op=parse_operation(stored['operation_json'])
        request=json.loads(row['request_json'])
        self.adapter.validate_request(op,row['evidence_digest'],request)
        if op.digest()!=row['operation_digest'] or digest(request)!=row['request_digest']:
            raise FirewallError('provider_saved_request_integrity_failure')
        permit=db.execute('SELECT * FROM local_permits WHERE tenant=? AND permit_id=?',(row['tenant'],row['permit_id'])).fetchone()
        if (not permit or permit['operation_digest']!=row['operation_digest'] or
            permit['reservation_id']!=row['reservation_id'] or permit['approval_id']!=row['approval_id']):
            raise FirewallError('provider_saved_permit_mismatch')
        return request
    def invoke(self,*,capability,tenant,operation_id):
        if capability is not self.__capability:raise FirewallError('provider_capability_denied')
        require_offline(self.transport)
        with self.fw._db() as db:
            db.execute('BEGIN IMMEDIATE')
            row=self._row(db,tenant,operation_id);request=self._validate_saved(db,row)
            state=db.execute('SELECT * FROM provider_states WHERE tenant=? AND operation_id=?',(tenant,operation_id)).fetchone()
            if state['review_required'] or state['status'] in ('processed','reversed'):return
            if state['status'] in ('failed','cancelled','rejected'):
                raise FirewallError('provider_terminal_observation_requires_reconciliation')
            if state['last_reason'] in ('AUTH_FAILURE','UNRESOLVED_HTTP'):
                raise FirewallError('provider_failure_requires_operator_review')
            attempts=db.execute('SELECT count(*) FROM provider_attempts WHERE tenant=? AND operation_id=?',(tenant,operation_id)).fetchone()[0]
            if attempts>=3:raise FirewallError('provider_attempt_limit_reconciliation_required')
            cursor=db.execute("INSERT INTO provider_attempts(tenant,operation_id,started_at,result) VALUES (?,?,?,'STARTED_POSSIBLE_RECEIPT')",
                (tenant,operation_id,self._now()));attempt_id=cursor.lastrowid
        # There is deliberately no database write lock across transport I/O.
        try:
            response=self.transport.request('POST','/v1/payouts',headers={'X-Payout-Idempotency':row['idem']},json=request)
            if response.status_code!=200:
                result='AUTH_FAILURE' if response.status_code==401 else 'RATE_LIMIT' if response.status_code==429 else 'UNRESOLVED_HTTP'
            else:
                entity=response.json();self.adapter.normalize(entity,request);result='RESPONSE_OBSERVED_NOT_SETTLEMENT'
        except (TimeoutError,ValueError):result='AMBIGUOUS_TRANSPORT_OR_RESPONSE'
        with self.fw._db() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('UPDATE provider_attempts SET finished_at=?,result=? WHERE sequence=?',(self._now(),result,attempt_id))
            if result=='RESPONSE_OBSERVED_NOT_SETTLEMENT':
                db.execute('INSERT INTO provider_observations(tenant,operation_id,source_id,status,reason,recorded_at) VALUES (?,?,?,?,?,?)',
                    (tenant,operation_id,'attempt:'+str(attempt_id),entity['status'],result,self._now()))
                current=db.execute('SELECT provider_id FROM provider_states WHERE tenant=? AND operation_id=?',(tenant,operation_id)).fetchone()[0]
                if current not in (None,entity['id']):raise ValueError('provider_identifier_conflict')
                db.execute('UPDATE provider_states SET provider_id=?,last_reason=? WHERE tenant=? AND operation_id=?',
                    (entity['id'],result,tenant,operation_id))
            else:db.execute('UPDATE provider_states SET last_reason=? WHERE tenant=? AND operation_id=?',(result,tenant,operation_id))
            self._uncertain(db,row)
    def retry(self,*,auth,operation_id):
        actor=self.fw._actor(auth,'principal')
        with self.fw._db() as db:
            row=self._row(db,actor.tenant,operation_id)
            if row['principal']!=actor.subject:raise FirewallError('provider_retry_scope_denied')
        self.invoke(capability=self.__capability,tenant=actor.tenant,operation_id=operation_id)
        return self.status(actor.tenant,operation_id)
    def _uncertain(self,db,row):
        r=db.execute('SELECT * FROM financial_reservations WHERE tenant=? AND reservation_id=?',(row['tenant'],row['reservation_id'])).fetchone()
        if r['state']=='DISPATCH_PENDING':
            # Unknown provider ID can still be bound to the stable local journal reference.
            reference='offline:'+row['idem']
            self.fw.ledger.transition_in_transaction(db,tenant=row['tenant'],reservation_id=r['reservation_id'],target='DISPATCHED',provider_ref=reference)
            self.fw.ledger.transition_in_transaction(db,tenant=row['tenant'],reservation_id=r['reservation_id'],target='OUTCOME_UNKNOWN')
        if r['state'] not in ('COMMITTED','FAILED'):
            db.execute("UPDATE local_operations SET state='OUTCOME_UNKNOWN' WHERE tenant=? AND operation_id=?",(row['tenant'],row['operation_id']))
    def status(self,tenant,operation_id):
        with self.fw._db() as db:
            state=db.execute('SELECT * FROM provider_states WHERE tenant=? AND operation_id=?',(tenant,operation_id)).fetchone()
        return dict(state) if state else None
    def receive(self,*,raw,signature,event_id):
        if not isinstance(raw,bytes) or len(raw)>65536:raise ValueError('webhook_size_or_type_invalid')
        if not isinstance(signature,str) or re.fullmatch(r'[0-9a-f]{64}',signature) is None:raise ValueError('webhook_signature_invalid')
        matched=None
        for key,secret in self.__secrets.items():
            valid=hmac.compare_digest(hmac.new(secret,raw,hashlib.sha256).hexdigest(),signature)
            if valid:matched=key
        if matched is None:raise ValueError('webhook_authentication_failed')
        if not isinstance(event_id,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',event_id):raise ValueError('webhook_event_identity_invalid')
        def pairs(items):
            result={}
            for k,v in items:
                if k in result:raise ValueError('duplicate_webhook_json_key')
                result[k]=v
            return result
        body=json.loads(raw,object_pairs_hook=pairs,parse_constant=lambda _:(_ for _ in ()).throw(ValueError('nonfinite_webhook')))
        if not isinstance(body,dict) or body.get('entity')!='event':raise ValueError('webhook_structure_invalid')
        state='PENDING';reason=None
        if body.get('account_id')!=self.config.provider_account_id:state='QUARANTINED';reason='provider_account_mismatch'
        payload_hash=hashlib.sha256(raw).hexdigest()
        with self.fw._db() as db:
            db.execute('BEGIN IMMEDIATE')
            previous=db.execute('SELECT payload_digest,state,body FROM provider_inbox WHERE account_id=? AND event_id=?',
                (self.config.provider_account_id,event_id)).fetchone()
            if previous:
                if previous[0]!=payload_hash:
                    db.execute('INSERT OR IGNORE INTO provider_conflicts VALUES (?,?,?,?)',
                        (self.config.provider_account_id,event_id,payload_hash,self._now()))
                    db.execute("UPDATE provider_inbox SET state='QUARANTINED',reason='event_identity_payload_conflict' WHERE account_id=? AND event_id=? AND state IN ('PENDING','FAILED_PROCESSING')",
                        (self.config.provider_account_id,event_id))
                    old_body=json.loads(previous['body'])
                    old_entity=old_body.get('payload',{}).get('payout',{}).get('entity',{})
                    if isinstance(old_entity,dict):
                        db.execute("UPDATE provider_states SET review_required=1,last_reason='event_identity_payload_conflict' WHERE (tenant,operation_id) IN (SELECT tenant,operation_id FROM provider_dispatches WHERE account_id=? AND json_extract(request_json,'$.reference_id')=?)",
                            (self.config.provider_account_id,old_entity.get('reference_id')))
                    return {'state':'QUARANTINED','reason':'event_identity_payload_conflict'}
                db.execute('UPDATE provider_inbox SET duplicate_count=duplicate_count+1 WHERE account_id=? AND event_id=?',
                    (self.config.provider_account_id,event_id))
                return {'state':'DUPLICATE','event_id':event_id}
            db.execute('INSERT INTO provider_inbox VALUES (?,?,?,?,?,?,?,?,0)',
                (self.config.provider_account_id,event_id,payload_hash,raw,self._now(),matched,state,reason))
        return {'state':state,'event_id':event_id}
    def _apply(self,db,event_id,body):
        entity=self.adapter.interpret_webhook(body)
        # Only configured account, persisted immutable request reference and financial fields identify an operation.
        matches=db.execute('SELECT * FROM provider_dispatches WHERE account_id=? AND json_extract(request_json,\'$.reference_id\')=?',
            (self.config.provider_account_id,entity.get('reference_id'))).fetchall()
        if len(matches)!=1:raise ValueError('unknown_or_ambiguous_provider_operation')
        row=matches[0];request=json.loads(row['request_json']);status=self.adapter.normalize(entity,request)
        allowed_events={'pending':'payout.pending','queued':'payout.queued','scheduled':'payout.updated',
            'processing':'payout.initiated','processed':'payout.processed','failed':'payout.failed',
            'reversed':'payout.reversed','cancelled':'payout.updated','rejected':'payout.rejected'}
        if body.get('event') not in (allowed_events[status],'payout.updated'):raise ValueError('webhook_event_status_conflict')
        state=db.execute('SELECT * FROM provider_states WHERE tenant=? AND operation_id=?',(row['tenant'],row['operation_id'])).fetchone()
        if state['provider_id'] not in (None,entity['id']):raise ValueError('provider_identifier_mismatch')
        db.execute('UPDATE provider_states SET provider_id=? WHERE tenant=? AND operation_id=?',(entity['id'],row['tenant'],row['operation_id']))
        self._uncertain(db,row)
        reason='provider_observation_uncertain'
        if status=='reversed':
            db.execute('INSERT OR IGNORE INTO provider_adjustments VALUES (?,?,?,?,?,?)',
                (row['tenant'],row['operation_id'],'REVERSAL_OBSERVED_NO_AUTHORITY_RESTORED',event_id,request['amount'],self._now()))
            db.execute("UPDATE provider_states SET status='reversed',review_required=1,last_reason='authoritative_reconciliation_and_new_authority_required' WHERE tenant=? AND operation_id=?",
                (row['tenant'],row['operation_id']))
            reason='compensating_observation_no_budget_credit'
        elif state['status']=='reversed' or state['review_required']:
            raise ValueError('conflicting_provider_terminal_state_review_required')
        elif state['status']=='processed':
            if status in ('failed','cancelled','rejected'):raise ValueError('contradictory_terminal_provider_status')
            reason='out_of_order_or_duplicate_no_regression'
        elif status=='processed':
            if state['status'] in ('failed','cancelled','rejected'):
                raise ValueError('contradictory_terminal_provider_status')
            reservation=db.execute('SELECT * FROM financial_reservations WHERE tenant=? AND reservation_id=?',
                (row['tenant'],row['reservation_id'])).fetchone()
            if reservation['state']!='COMMITTED':
                self.fw.ledger.reconcile_simulated_in_transaction(db,tenant=row['tenant'],reservation_id=row['reservation_id'],
                    event_id='offline-provider:'+hashlib.sha256(event_id.encode()).hexdigest(),provider_ref=reservation['provider_ref'],
                    transaction_digest=row['operation_digest'],amount_minor=request['amount'],currency=request['currency'],outcome='success')
                db.execute("UPDATE local_operations SET state='COMMITTED' WHERE tenant=? AND operation_id=?",(row['tenant'],row['operation_id']))
            db.execute("UPDATE provider_states SET status='processed',last_reason='offline_fixture_settlement_observed' WHERE tenant=? AND operation_id=?",(row['tenant'],row['operation_id']))
            reason='offline_fixture_settlement_applied_once'
        elif state['status'] in ('failed','cancelled','rejected') and status in ('pending','queued','scheduled','processing'):
            reason='out_of_order_after_failure_no_regression'
        elif state['status']=='processing' and status in ('pending','queued','scheduled'):
            reason='out_of_order_intermediate_no_regression'
        else:
            # Failed/cancelled/rejected do not automatically restore authority; account semantics vary.
            db.execute('UPDATE provider_states SET status=?,last_reason=? WHERE tenant=? AND operation_id=?',
                (status,'retained_pending_authoritative_reconciliation',row['tenant'],row['operation_id']))
        db.execute('INSERT INTO provider_observations(tenant,operation_id,source_id,status,reason,recorded_at) VALUES (?,?,?,?,?,?)',
            (row['tenant'],row['operation_id'],event_id,status,reason,self._now()))
        return reason
    def process(self,limit=100):
        if type(limit) is not int or not 1<=limit<=500:raise ValueError('invalid_inbox_limit')
        results=[]
        with self.fw._db() as db:
            ids=db.execute("SELECT event_id FROM provider_inbox WHERE account_id=? AND state='PENDING' ORDER BY received_at,event_id LIMIT ?",
                (self.config.provider_account_id,limit)).fetchall()
        for item in ids:
            with self.fw._db() as db:
                db.execute('BEGIN IMMEDIATE')
                inbox=db.execute('SELECT * FROM provider_inbox WHERE account_id=? AND event_id=?',(self.config.provider_account_id,item[0])).fetchone()
                if inbox['state']!='PENDING':continue
                db.execute('SAVEPOINT event_application')
                try:
                    reason=self._apply(db,item[0],json.loads(inbox['body']));state='APPLIED'
                    db.execute('RELEASE event_application')
                except Exception as exc:
                    db.execute('ROLLBACK TO event_application');db.execute('RELEASE event_application')
                    state='QUARANTINED' if isinstance(exc,ValueError) else 'FAILED_PROCESSING'
                    reason=str(exc)[:200] if isinstance(exc,ValueError) else type(exc).__name__
                    if reason=='contradictory_terminal_provider_status':
                        entity=json.loads(inbox['body']).get('payload',{}).get('payout',{}).get('entity',{})
                        db.execute("UPDATE provider_states SET review_required=1,last_reason=? WHERE (tenant,operation_id) IN (SELECT tenant,operation_id FROM provider_dispatches WHERE account_id=? AND json_extract(request_json,'$.reference_id')=?)",
                            (reason,self.config.provider_account_id,entity.get('reference_id')))
                db.execute('UPDATE provider_inbox SET state=?,reason=? WHERE account_id=? AND event_id=?',
                    (state,reason,self.config.provider_account_id,item[0]))
                results.append({'event_id':item[0],'state':state,'reason':reason})
        return results
    def retry_failed(self,limit=100):
        if type(limit) is not int or not 1<=limit<=500:raise ValueError('invalid_inbox_limit')
        with self.fw._db() as db:
            db.execute("UPDATE provider_inbox SET state='PENDING' WHERE rowid IN (SELECT rowid FROM provider_inbox WHERE account_id=? AND state='FAILED_PROCESSING' LIMIT ?)",
                (self.config.provider_account_id,limit))
        return self.process(limit)
    def reconcile(self,tenant,operation_id):
        # Restart processing never dispatches/retries a payout. Explicit lookup is offline-only.
        return self.process()
    def lookup_and_reconcile(self,*,auth,operation_id):
        actor=self.fw._actor(auth,'principal')
        with self.fw._db() as db:
            row=self._row(db,actor.tenant,operation_id)
            if row['principal']!=actor.subject:raise FirewallError('provider_lookup_scope_denied')
            state=self.status(actor.tenant,operation_id)
        if not state['provider_id']:return {'state':'UNRESOLVED','reason':'provider_identity_not_yet_correlated'}
        entity=self.transport.lookup(state['provider_id'])
        if entity is None:return {'state':'UNRESOLVED'}
        # An explicit fixture lookup is separate evidence; it cannot clear reversal review.
        body={'entity':'event','account_id':self.config.provider_account_id,'event':'payout.updated',
              'payload':{'payout':{'entity':entity}}}
        with self.fw._db() as db:
            db.execute('BEGIN IMMEDIATE');return {'reason':self._apply(db,'offline-status:'+digest(entity),body)}
    def export(self,tenant,operation_id):
        with self.fw._db() as db:
            row=db.execute('SELECT * FROM provider_dispatches WHERE tenant=? AND operation_id=?',(tenant,operation_id)).fetchone()
            if not row:return None
            attempts=[dict(r) for r in db.execute('SELECT sequence,started_at,finished_at,result FROM provider_attempts WHERE tenant=? AND operation_id=?',(tenant,operation_id))]
            observations=[dict(r) for r in db.execute('SELECT source_id,status,reason,recorded_at FROM provider_observations WHERE tenant=? AND operation_id=?',(tenant,operation_id))]
            request=json.loads(row['request_json'])
            webhooks=[dict(r) for r in db.execute("SELECT event_id,payload_digest,received_at,secret_id,state,reason,duplicate_count FROM provider_inbox WHERE account_id=? AND json_extract(CAST(body AS TEXT),'$.payload.payout.entity.reference_id')=?",
                (self.config.provider_account_id,request['reference_id']))]
            event_ids={r['event_id'] for r in webhooks}
            conflicts=[dict(r) for r in db.execute('SELECT event_id,payload_digest,recorded_at FROM provider_conflicts WHERE account_id=?',
                (self.config.provider_account_id,)) if r['event_id'] in event_ids]
            adjustments=[dict(r) for r in db.execute('SELECT kind,event_id,amount_minor,recorded_at FROM provider_adjustments WHERE tenant=? AND operation_id=?',(tenant,operation_id))]
        return {'provider':'RAZORPAYX','environment':self.config.environment,'classification':'offline_emulator_not_real_provider',
            **{k:row[k] for k in ('operation_digest','contract_digest','evidence_digest','approval_id','reservation_id','permit_id','request_digest','idem','created_at')},
            'provider_account_digest':hashlib.sha256(row['account_id'].encode()).hexdigest(),
            'webhook_identity_conflicts':conflicts,'verified_webhook_references':webhooks,'state':self.status(tenant,operation_id),'attempts':attempts,'observations':observations,'adjustments':adjustments,
            'external_execution_authorized':False}
