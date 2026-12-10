"""Persistent local investigations; financial records remain owned by the security kernel."""
import json
import uuid
from pathlib import Path
from datetime import datetime
from authorization.contracts import utc
from .codec import digest,encode,redact
from .models import Category,CaseKind,CaseState,TRANSITIONS,ActionRequest,RecoveryRequest
from .collector import collect


class InvestigationError(ValueError):pass
class InvestigationConflict(InvestigationError):pass


class Investigations:
    def __init__(self,firewall,policy=None):
        self.fw=firewall
        self.policy=json.loads(Path(__file__).with_name('policy_v1.json').read_text()) if policy is None else json.loads(encode(policy))
        from .models import IncidentPolicy
        try:self.policy=IncidentPolicy.model_validate_json(encode(self.policy)).model_dump(mode='json')
        except ValueError as exc:raise InvestigationError('invalid_incident_policy') from exc
        if (self.policy.get('policy_version')!='razor-financial-incident-policy-v1' or
            set(self.policy)!={'policy_version','routine_recovery_opens_case','ordinary_validation_opens_case','advisory_proceed_opens_case','rules'}):
            raise InvestigationError('unsupported_incident_policy')
        for rule in self.policy['rules']:
            Category(rule['category'])
            if rule['priority'] not in ('LOW','NORMAL','HIGH','URGENT') or rule['classification']!='DETERMINISTIC_RESTRICTION':
                raise InvestigationError('invalid_incident_policy_rule')
        with self.fw._db() as db:
            db.executescript('''
            CREATE TABLE IF NOT EXISTS investigation_cases (
              case_id TEXT PRIMARY KEY,tenant TEXT,principal TEXT,kind TEXT,anchor TEXT,category TEXT,
              classification TEXT,state TEXT,priority TEXT,assigned_to TEXT,version INTEGER,created_at TEXT,
              updated_at TEXT,resolution TEXT,UNIQUE(tenant,principal,kind,anchor));
            CREATE TABLE IF NOT EXISTS investigation_observations (
              sequence INTEGER PRIMARY KEY AUTOINCREMENT,tenant TEXT,principal TEXT,operation_id TEXT,
              source_key TEXT,kind TEXT,source_order INTEGER,occurred_at TEXT,available_at TEXT,captured_at TEXT,
              trust TEXT,document TEXT,digest TEXT,UNIQUE(tenant,principal,source_key,digest));
            CREATE TABLE IF NOT EXISTS investigation_links (
              case_id TEXT,observation_id INTEGER,PRIMARY KEY(case_id,observation_id));
            CREATE TABLE IF NOT EXISTS investigation_findings (
              case_id TEXT,observation_id INTEGER,category TEXT,priority TEXT,classification TEXT,policy_digest TEXT,
              recorded_at TEXT,PRIMARY KEY(case_id,observation_id));
            CREATE TABLE IF NOT EXISTS investigation_origins (
              tenant TEXT,principal TEXT,origin_key TEXT,case_id TEXT,PRIMARY KEY(tenant,principal,origin_key));
            CREATE TABLE IF NOT EXISTS investigation_actions (
              sequence INTEGER PRIMARY KEY AUTOINCREMENT,case_id TEXT,actor TEXT,action TEXT,request_key TEXT,
              request_digest TEXT,document TEXT,previous_hash TEXT,content_hash TEXT,recorded_at TEXT,
              UNIQUE(case_id,request_key));
            CREATE TABLE IF NOT EXISTS investigation_packages (
              package_id TEXT PRIMARY KEY,case_id TEXT,version INTEGER,document TEXT,content_digest TEXT,
              captured_case_version INTEGER,created_at TEXT,UNIQUE(case_id,version));
            CREATE TABLE IF NOT EXISTS investigation_preparation (
              package_id TEXT PRIMARY KEY,state TEXT,review_case_version INTEGER,review_actor TEXT);
            CREATE TABLE IF NOT EXISTS investigation_responses (
              case_id TEXT,request_key TEXT,operation_id TEXT,actor TEXT,state TEXT,result TEXT,
              PRIMARY KEY(case_id,request_key));
            ''')
            for table in ('investigation_observations','investigation_links','investigation_findings','investigation_origins','investigation_actions','investigation_packages'):
                for action in ('UPDATE','DELETE'):
                    db.execute(f"CREATE TRIGGER IF NOT EXISTS immutable_{table}_{action} BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT,'immutable_investigation_evidence'); END")
    def _now(self):return utc(self.fw.clock()).isoformat()
    def _actor(self,auth,write=False):
        if not isinstance(auth,tuple) or len(auth)!=3:raise InvestigationError('investigation_authentication_required')
        actor=self.fw.identities.authenticate(tenant=auth[0],subject=auth[1],secret=auth[2])
        if actor.role not in (('investigator',) if write else ('investigator','principal')):
            raise InvestigationError('investigator_permission_required')
        return actor
    def _case(self,db,actor,case_id):
        row=db.execute('SELECT * FROM investigation_cases WHERE case_id=? AND tenant=? AND principal=?',
            (case_id,actor.tenant,actor.principal)).fetchone()
        if not row:raise InvestigationError('case_not_found_in_scope')
        return row
    @staticmethod
    def _view(row):
        return {'schema_version':'razor-financial-case-v1','case_id':row['case_id'],'tenant_id':row['tenant'],
            'principal_id':row['principal'],'case_kind':row['kind'],'anchor':row['anchor'],'category':row['category'],
            'classification':row['classification'],'state':row['state'],'priority':row['priority'],'severity':'UNASSESSED',
            'assigned_to':row['assigned_to'],'version':row['version'],'created_at':row['created_at'],
            'updated_at':row['updated_at'],'resolution':row['resolution'],'financial_authority_granted':False}
    def _audit(self,db,case_id,actor,action,key,request,detail):
        prior=db.execute('SELECT content_hash FROM investigation_actions WHERE case_id=? ORDER BY sequence DESC LIMIT 1',(case_id,)).fetchone()
        previous=prior[0] if prior else ''
        now=self._now();body={'actor':actor,'action':action,'detail':redact(detail),'recorded_at':now}
        raw=encode(body).decode();content=digest({'case_id':case_id,'previous_hash':previous,'body':body})
        cursor=db.execute('INSERT INTO investigation_actions(case_id,actor,action,request_key,request_digest,document,previous_hash,content_hash,recorded_at) VALUES (?,?,?,?,?,?,?,?,?)',
            (case_id,actor,action,key,digest(request),raw,previous,content,now))
        from types import SimpleNamespace
        case=db.execute('SELECT tenant,principal FROM investigation_cases WHERE case_id=?',(case_id,)).fetchone()
        scoped=SimpleNamespace(tenant=case['tenant'],principal=case['principal'])
        event=self._store(db,scoped,dict(kind='investigation_action',source_key='case_action:'+case_id+':'+content,
            operation_id='case:'+case_id,payload={'content_hash':content,**body},available_at=now,occurred_at=now,
            source_order=cursor.lastrowid,trust='authenticated_case_workflow_notes_are_untrusted'))
        db.execute('INSERT INTO investigation_links VALUES (?,?)',(case_id,event['sequence']))

    def _version(self,db,row):
        db.execute('UPDATE investigation_cases SET version=version+1,updated_at=? WHERE case_id=?',(self._now(),row['case_id']))
    def _retry(self,db,case_id,key,request):
        old=db.execute('SELECT request_digest FROM investigation_actions WHERE case_id=? AND request_key=?',(case_id,key)).fetchone()
        if old and old[0]!=digest(request):raise InvestigationConflict('investigation_request_key_conflict')
        return bool(old)
    def _store(self,db,actor,observation):
        available=utc(datetime.fromisoformat(observation['available_at'])).isoformat()
        occurred=utc(datetime.fromisoformat(observation['occurred_at'])).isoformat() if observation['occurred_at'] else None
        body=redact(observation['payload']);raw=encode(body).decode();h=digest(body)
        db.execute('INSERT OR IGNORE INTO investigation_observations(tenant,principal,operation_id,source_key,kind,source_order,occurred_at,available_at,captured_at,trust,document,digest) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
            (actor.tenant,actor.principal,observation['operation_id'],observation['source_key'],observation['kind'],
             observation['source_order'],occurred,available,self._now(),observation['trust'],raw,h))
        return db.execute('SELECT * FROM investigation_observations WHERE tenant=? AND principal=? AND source_key=? AND digest=?',
            (actor.tenant,actor.principal,observation['source_key'],h)).fetchone()
    def _finding(self,row):
        data=json.loads(row['document']);reason=''
        if row['kind']=='native_rejection':reason=data['reason']
        elif row['kind']=='journal' and data['event_type']=='policy_denied':reason=data['payload'].get('reason','')
        elif row['kind']=='provider_attempt_result' and data.get('result') in ('AMBIGUOUS_TRANSPORT_OR_RESPONSE','RATE_LIMIT','AUTH_FAILURE','UNRESOLVED_HTTP'):
            return ('UNCERTAIN_OUTCOME','HIGH','OPERATIONAL_UNCERTAINTY')
        elif row['kind']=='provider_attempt_unfinished_projection':
            return ('UNCERTAIN_OUTCOME','NORMAL','OPERATIONAL_UNCERTAINTY')
        elif row['kind']=='provider_observation' and data.get('status') in ('failed','cancelled','rejected'):
            return ('PAYMENT_FAILURE','NORMAL','OPERATIONAL_FAILURE')
        elif row['kind']=='provider_adjustment':return ('PROVIDER_REVERSAL','HIGH','OFFLINE_PROVIDER_OBSERVATION')
        elif row['kind']=='webhook_processing_projection' and data.get('state')=='QUARANTINED':
            category='RECONCILIATION_CONFLICT' if 'contradict' in (data.get('reason') or '') else 'WEBHOOK_INTEGRITY'
            return (category,'HIGH','OPERATIONAL_UNCERTAINTY')
        elif row['kind']=='financial_history' and data.get('after_state')=='OUTCOME_UNKNOWN':
            return ('UNCERTAIN_OUTCOME','HIGH','OPERATIONAL_UNCERTAINTY')
        elif row['kind']=='financial_history' and data.get('after_state')=='FAILED':
            return ('PAYMENT_FAILURE','NORMAL','OPERATIONAL_FAILURE')
        elif row['kind']=='advisory':
            if data.get('advisory_disposition')=='PROCEED_CANDIDATE' and not self.policy['advisory_proceed_opens_case']:return None
            if data.get('semantic_outcome') in ('CONFLICTING','UNRESOLVED','PARTIAL_TASK_CONTRIBUTION','PREFERENCE_DEVIATION'):
                category='INTENT_INCONSISTENCY'
            elif data.get('behaviour_observations'):category='BEHAVIOURAL_OBSERVATION'
            elif data.get('provenance_issue_codes'):category='UNTRUSTED_SOURCE'
            else:category='INSUFFICIENT_EVIDENCE'
            return (category,'NORMAL','ADVISORY_FINDING')
        elif row['kind']=='legacy_diagnostic':
            if data.get('layer3',{}).get('verdict')=='flagged':return ('SUSPECTED_PROMPT_MANIPULATION','NORMAL','ADVISORY_FINDING')
            return None
        elif row['kind']=='recovery' and self.policy['routine_recovery_opens_case']:
            return ('RESERVATION_RECOVERY','LOW','OPERATIONAL_FAILURE')
        for rule in self.policy['rules']:
            if reason and any(token in reason.lower() for token in rule['matches']):
                return (rule['category'],rule['priority'],rule['classification'])
        if reason and self.policy['ordinary_validation_opens_case']:return ('UNAUTHORIZED_OPERATION','LOW','UNVERIFIED_ALLEGATION')
        return None
    def _attach(self,db,actor,case,observations,reason):
        added=0
        for row in observations:
            cursor=db.execute('INSERT OR IGNORE INTO investigation_links VALUES (?,?)',(case['case_id'],row['sequence']))
            added+=cursor.rowcount
            finding=self._finding(row)
            if finding:
                db.execute('INSERT OR IGNORE INTO investigation_findings VALUES (?,?,?,?,?,?,?)',
                    (case['case_id'],row['sequence'],finding[0],finding[1],finding[2],digest(self.policy),self._now()))
        if added:
            self._version(db,case)
            self._audit(db,case['case_id'],'system','EVIDENCE_LINKED','link_'+digest([r['sequence'] for r in observations]),
                {'evidence_ids':[r['sequence'] for r in observations]}, {'new_evidence_count':added,'reason':reason,'previous_state':case['state'],'resulting_state':case['state']})
    def _correlate(self,db,actor,op_id,obligation,observations):
        if not observations:return None
        findings=[(r,self._finding(r)) for r in observations];findings=[(r,f) for r,f in findings if f]
        has_normal_provider_response=any(r['kind']=='provider_attempt_result' and json.loads(r['document']).get('result')=='RESPONSE_OBSERVED_NOT_SETTLEMENT' for r in observations)
        has_ambiguous_provider_response=any(r['kind']=='provider_attempt_result' and json.loads(r['document']).get('result')!='RESPONSE_OBSERVED_NOT_SETTLEMENT' for r in observations)
        if has_normal_provider_response and not has_ambiguous_provider_response:
            findings=[(r,f) for r,f in findings if not (r['kind']=='financial_history' and f[0]=='UNCERTAIN_OUTCOME')]
        verified_obligation=obligation and db.execute("SELECT 1 FROM financial_records WHERE tenant=? AND principal=? AND kind='supplier_invoice' AND record_id=?",
            (actor.tenant,actor.principal,obligation)).fetchone()
        anchor='obligation:'+obligation if verified_obligation else ('diagnostic_import:'+op_id if all(r['kind']=='legacy_diagnostic' for r in observations) else 'operation:'+op_id)
        native=bool(verified_obligation)
        kind='SUPPLIER_PAYOUT' if native else 'AI_AGENT_SECURITY'
        case=db.execute('SELECT * FROM investigation_cases WHERE tenant=? AND principal=? AND kind=? AND anchor=?',
            (actor.tenant,actor.principal,kind,anchor)).fetchone()
        if case is None and not findings:return None
        if case is None:
            first,finding=findings[0];category,priority,classification=finding
            now=self._now();case_id=uuid.uuid4().hex
            db.execute("INSERT INTO investigation_cases VALUES (?,?,?,?,?,?,?,'OPEN',?,NULL,1,?,?,NULL)",
                (case_id,actor.tenant,actor.principal,kind,anchor,category,classification,priority,now,now))
            self._audit(db,case_id,'system','CASE_OPENED','open',{'origin':first['source_key'],'policy':self.policy},
                {'reason_code':category,'classification':classification,'priority':priority,'previous_state':None,'resulting_state':'OPEN'})
            case=db.execute('SELECT * FROM investigation_cases WHERE case_id=?',(case_id,)).fetchone()
        for r,f in findings:
            db.execute('INSERT OR IGNORE INTO investigation_origins VALUES (?,?,?,?)',
                (actor.tenant,actor.principal,r['source_key']+':'+r['digest'],case['case_id']))
        self._attach(db,actor,case,observations,'scoped_operation_or_authoritative_obligation')
        return case['case_id']
    def sync(self,*,auth,limit=100,after_operation_id=None):
        actor=self._actor(auth)
        if type(limit) is not int or not 1<=limit<=200:raise InvestigationError('invalid_sync_limit')
        if after_operation_id is not None and (not isinstance(after_operation_id,str) or len(after_operation_id)>128):raise InvestigationError('invalid_sync_cursor')
        cases=set();processed=[]
        with self.fw._db() as db:
            db.execute('BEGIN IMMEDIATE')
            ids=db.execute('''SELECT operation_id FROM (
                SELECT operation_id FROM local_operations WHERE tenant=? AND principal=?
                UNION SELECT operation_id FROM native_rejections WHERE tenant=? AND principal=?
                UNION SELECT operation_id FROM behaviour_events WHERE tenant=? AND principal=? AND operation_id IS NOT NULL)
                WHERE (? IS NULL OR operation_id>?) ORDER BY operation_id LIMIT ?''',
                (actor.tenant,actor.principal,actor.tenant,actor.principal,actor.tenant,actor.principal,
                 after_operation_id,after_operation_id,limit)).fetchall()
            ids=[r[0] for r in ids]
            for op_id in ids:
                source,obligation=collect(db,actor.tenant,actor.principal,op_id,self._now())
                observations=[self._store(db,actor,o) for o in source]
                case_id=self._correlate(db,actor,op_id,obligation,observations)
                if case_id:cases.add(case_id)
                # Correlate original allocation(s) only through an authoritative scoped invoice key.
                if case_id and obligation:
                    related=db.execute('''SELECT r.operation_id FROM invoice_allocations a JOIN financial_reservations r
                        ON r.reservation_id=a.reservation_id WHERE a.tenant=? AND a.principal=? AND a.obligation_id=?''',
                        (actor.tenant,actor.principal,obligation)).fetchall()
                    for other in related:
                        if other[0]==op_id:continue
                        extra,_=collect(db,actor.tenant,actor.principal,other[0],self._now())
                        rows=[self._store(db,actor,o) for o in extra]
                        case=db.execute('SELECT * FROM investigation_cases WHERE case_id=?',(case_id,)).fetchone()
                        self._attach(db,actor,case,rows,'authoritative_invoice_allocation_reference')
                processed.append(op_id)
        return {'policy_version':self.policy['policy_version'],'case_ids':sorted(cases),'scanned':len(processed),
            'next_operation_cursor':processed[-1] if len(processed)==limit else None}
    def list_cases(self,*,auth,state=None,kind=None,priority=None,limit=50,after_case_id=None,refresh=True):
        actor=self._actor(auth)
        if state is not None:CaseState(state)
        if kind is not None:CaseKind(kind)
        if priority is not None and priority not in ('LOW','NORMAL','HIGH','URGENT'):raise InvestigationError('invalid_priority')
        if type(limit) is not int or not 1<=limit<=100:raise InvestigationError('invalid_case_limit')
        if refresh:self.sync(auth=auth)
        with self.fw._db() as db:
            rows=db.execute('''SELECT * FROM investigation_cases WHERE tenant=? AND principal=?
              AND (? IS NULL OR state=?) AND (? IS NULL OR kind=?) AND (? IS NULL OR priority=?)
              AND (? IS NULL OR case_id>?) ORDER BY case_id LIMIT ?''',
              (actor.tenant,actor.principal,state,state,kind,kind,priority,priority,after_case_id,after_case_id,limit)).fetchall()
        return {'cases':[self._view(r) for r in rows],'next_case_id':rows[-1]['case_id'] if len(rows)==limit else None}
    def _selected(self,db,case,cutoff_at=None,cutoff_sequence=None):
        cutoff=utc(cutoff_at).isoformat() if cutoff_at else self._now()
        if cutoff_sequence is not None and (type(cutoff_sequence) is not int or cutoff_sequence<0):raise InvestigationError('invalid_evidence_watermark')
        rows=db.execute('''SELECT o.* FROM investigation_observations o JOIN investigation_links l ON l.observation_id=o.sequence
            WHERE l.case_id=? AND o.tenant=? AND o.principal=? AND o.available_at<=?
            AND (? IS NULL OR o.sequence<=?) ORDER BY o.available_at,o.kind,o.source_order,o.sequence LIMIT 2001''',
            (case['case_id'],case['tenant'],case['principal'],cutoff,cutoff_sequence,cutoff_sequence)).fetchall()
        if len(rows)>2000:raise InvestigationError('case_evidence_limit_requires_scoped_review')
        return rows,cutoff
    @staticmethod
    def _entries(rows):
        return [{'schema_version':'razor-financial-timeline-entry-v1','evidence_id':r['sequence'],'operation_id':r['operation_id'],
            'source_key':r['source_key'],'kind':r['kind'],'source_order':r['source_order'],'occurred_at':r['occurred_at'],
            'available_at':r['available_at'],'captured_at':r['captured_at'],'trust':r['trust'],'content_digest':r['digest'],
            'payload':json.loads(r['document'])} for r in rows]
    def timeline(self,*,auth,case_id,cutoff_at=None,cutoff_sequence=None,limit=100,after_evidence_id=0):
        actor=self._actor(auth)
        if type(limit) is not int or not 1<=limit<=500:raise InvestigationError('invalid_timeline_limit')
        with self.fw._db() as db:
            case=self._case(db,actor,case_id);rows,cutoff=self._selected(db,case,cutoff_at,cutoff_sequence)
        # Cursor is an offset in the frozen ordering, not a misleading source sequence predicate.
        offset=after_evidence_id
        if type(offset) is not int or offset<0:raise InvestigationError('invalid_timeline_cursor')
        selected=rows[offset:offset+limit]
        return {'entries':self._entries(selected),'cutoff_at':cutoff,'watermark':max((r['sequence'] for r in rows),default=0),
            'next_offset':offset+limit if offset+limit<len(rows) else None,
            'gaps':['Provider-reported times are unverified; mutable projections are available only from capture time.',
                    'Source limits are bounded; absence is not proof an event never occurred.',
                    'Equal-time cross-source order is deterministic, not proof of causal ordering.']+
                ['DECLARED_TIME_AFTER_AVAILABILITY:'+r['source_key'] for r in rows if r['occurred_at'] and r['occurred_at']>r['available_at']]}
    def action(self,*,auth,case_id,request):
        actor=self._actor(auth,write=True);request=ActionRequest.model_validate(request.model_dump())
        body=request.model_dump(mode='json')
        with self.fw._db() as db:
            db.execute('BEGIN IMMEDIATE');case=self._case(db,actor,case_id)
            if self._retry(db,case_id,request.request_key,{'actor':actor.subject,**body}):return self._view(case)
            if case['version']!=request.expected_version:raise InvestigationConflict('case_version_conflict')
            state=case['state'];target=request.target
            if request.action=='TRANSITION':
                if target not in TRANSITIONS[state]:raise InvestigationError('case_transition_not_permitted')
                db.execute('UPDATE investigation_cases SET state=?,resolution=? WHERE case_id=?',
                    (target,'investigation_resolved_financial_status_independent' if target in ('RESOLVED','CLOSED') else None,case_id))
            elif request.action=='REQUEST_VERIFICATION':
                if state!='AWAITING_VERIFICATION' and 'AWAITING_VERIFICATION' not in TRANSITIONS[state]:raise InvestigationError('case_transition_not_permitted')
                db.execute("UPDATE investigation_cases SET state='AWAITING_VERIFICATION' WHERE case_id=?",(case_id,))
                target='AWAITING_VERIFICATION'
            elif request.action=='PRIORITY':
                if target not in ('LOW','NORMAL','HIGH','URGENT'):raise InvestigationError('invalid_priority')
                db.execute('UPDATE investigation_cases SET priority=? WHERE case_id=?',(target,case_id))
            elif request.action=='ASSIGN':
                identity=db.execute("SELECT 1 FROM local_identities WHERE tenant=? AND principal=? AND subject=? AND role='investigator' AND active=1",
                    (actor.tenant,actor.principal,target)).fetchone()
                if not identity:raise InvestigationError('assignee_not_in_case_scope')
                db.execute('UPDATE investigation_cases SET assigned_to=? WHERE case_id=?',(target,case_id))
            self._version(db,case)
            self._audit(db,case_id,actor.subject,request.action,request.request_key,{'actor':actor.subject,**body},
                {'reason':request.reason,'target':target,'previous_state':state,
                 'resulting_state':target if request.action in ('TRANSITION','REQUEST_VERIFICATION') else state,
                 'note_trust':'untrusted_investigator_text_not_financial_authority'})
            return self._view(db.execute('SELECT * FROM investigation_cases WHERE case_id=?',(case_id,)).fetchone())
    def history(self,*,auth,case_id):
        actor=self._actor(auth)
        with self.fw._db() as db:
            self._case(db,actor,case_id)
            case=self._case(db,actor,case_id)
            rows=db.execute('SELECT * FROM investigation_actions WHERE case_id=? ORDER BY sequence LIMIT 2001',(case_id,)).fetchall()
            if len(rows)>2000:raise InvestigationError('case_history_limit_requires_review')
        previous='';valid=True;events=[]
        for row in rows:
            body=json.loads(row['document'])
            expected=digest({'case_id':case_id,'previous_hash':previous,'body':body})
            valid=valid and row['previous_hash']==previous and row['content_hash']==expected
            previous=row['content_hash'];events.append({'sequence':row['sequence'],'content_hash':previous,**body})
        valid=valid and case['version']==len(rows) and (not events or events[-1]['detail'].get('resulting_state')==case['state'])
        return {'events':events,'hash_chain_valid':bool(valid),'trust_boundary':'local_application_append_only_not_legal_authenticity'}

    def detail(self,*,auth,case_id,cutoff_at=None,cutoff_sequence=None):
        from .exposure import exposure
        actor=self._actor(auth)
        with self.fw._db() as db:
            case=self._case(db,actor,case_id);rows,cutoff=self._selected(db,case,cutoff_at,cutoff_sequence)
        entries=self._entries(rows)
        with self.fw._db() as db:findings=self._findings(db,case_id,rows,cutoff)
        return {'case':self._view(case) if cutoff_at is None and cutoff_sequence is None else None,
            'case_reference':{'case_id':case_id,'case_kind':case['kind']},
            'case_workflow_at_cutoff':self._workflow(rows),'cutoff_at':cutoff,'cutoff_sequence':max((r['sequence'] for r in rows),default=0),
            'operation_ids':sorted({r['operation_id'] for r in rows if r['kind'] not in ('investigation_action','legacy_diagnostic')}),
            'findings':findings,'exposure':exposure(rows),
            'explanation':{'method':'deterministic_structured_evidence_v1','observed_findings':len(findings),
                'recommended_verification':['Review exact signed scope and source revisions.',
                    'Reconcile uncertain provider outcomes through the existing authorized lifecycle.',
                    'Treat notes/model findings as allegations or advice, not financial authority.'],
                'financial_settlement_independent_from_case_state':True,
                'limitations':['Current case workflow is separate from the historical financial evidence cutoff.',
                    'No inferred fraud intent, external bank outcome, or payment prevention claim.']}}
    def record_advisory(self,*,auth,operation_id,context,config):
        from financial_controller import decide
        actor=self._actor(auth,write=True)
        with self.fw._db() as db:
            db.execute('BEGIN IMMEDIATE')
            op=db.execute('SELECT * FROM local_operations WHERE tenant=? AND principal=? AND operation_id=?',
                (actor.tenant,actor.principal,operation_id)).fetchone()
            if op is None or (context.tenant_id,context.principal_id,context.operation_digest)!=(actor.tenant,actor.principal,op['digest']):
                raise InvestigationError('advisory_operation_scope_mismatch')
            data=json.loads(op['operation_json'])
            if context.agent_id!=data['agent_id']:raise InvestigationError('advisory_agent_binding_mismatch')
            if not datetime.fromisoformat(op['created_at'])<=context.cutoff_at<=utc(self.fw.clock()):
                raise InvestigationError('advisory_cutoff_outside_observed_operation_lifetime')
            if (context.contract_digest,context.contract_revision)!=(data['contract_digest'],data['contract_revision']):
                raise InvestigationError('advisory_contract_binding_mismatch')
            record=decide(context,config)
            observation=dict(kind='advisory',source_key='advisory:'+record['decision_id'],operation_id=operation_id,
                payload=record,available_at=self._now(),occurred_at=context.cutoff_at.isoformat(),source_order=0,trust='advisory_no_execution_authority')
            row=self._store(db,actor,observation)
            return self._correlate(db,actor,operation_id,data.get('obligation_id'),[row])
    def import_diagnostic(self,*,auth,packet,source_id):
        actor=self._actor(auth,write=True)
        if not isinstance(source_id,str) or not 1<=len(source_id)<=128:raise InvestigationError('invalid_diagnostic_source')
        if not isinstance(packet,dict) or any(k not in packet for k in ('transaction','mandate_snapshot','layer1','layer2','layer3')):
            raise InvestigationError('diagnostic_packet_incomplete')
        if packet.get('merchant_id') not in (None,actor.tenant):raise InvestigationError('diagnostic_tenant_mismatch')
        if packet.get('tenant_id') not in (None,actor.tenant) or packet.get('principal_id') not in (None,actor.principal):
            raise InvestigationError('diagnostic_scope_mismatch')
        # Historical pandas-derived packets contain NaN for absent simulator facts.
        # Keep canonical exports strict and record these explicit missing values.
        import math
        missing=[]
        def normalize(value,path=''):
            if isinstance(value,float) and not math.isfinite(value):
                missing.append(path);return None
            if isinstance(value,dict):return {k:normalize(v,path+'.'+str(k)) for k,v in value.items()}
            if isinstance(value,list):return [normalize(v,path+'['+str(i)+']') for i,v in enumerate(value)]
            return value
        packet=normalize(packet)
        packet['legacy_normalization']={'non_finite_values_replaced_with_null':missing,
            'interpretation':'Missing legacy fields are not established financial facts.'}

        # Import is a scoped investigator allegation/diagnostic snapshot, never trusted financial ingestion.
        op_id='diagnostic:'+source_id
        with self.fw._db() as db:
            db.execute('BEGIN IMMEDIATE')
            row=self._store(db,actor,dict(kind='legacy_diagnostic',source_key='diagnostic:'+source_id,operation_id=op_id,
                payload=packet,available_at=self._now(),occurred_at=None,source_order=0,
                trust='unverified_legacy_diagnostic_import_not_financial_authority'))
            return self._correlate(db,actor,op_id,None,[row])
    def prepare_package(self,*,auth,case_id,expected_version,request_key,cutoff_at=None,cutoff_sequence=None):
        from .packages import build,required
        from .exposure import exposure
        actor=self._actor(auth,write=True)
        if not isinstance(request_key,str) or not 1<=len(request_key)<=128:raise InvestigationError('invalid_package_request_key')
        request={'actor':actor.subject,'action':'PREPARE_PACKAGE','expected_version':expected_version,'cutoff_at':cutoff_at.isoformat() if cutoff_at else None,
            'cutoff_sequence':cutoff_sequence}
        with self.fw._db() as db:
            db.execute('BEGIN IMMEDIATE');case=self._case(db,actor,case_id)
            if self._retry(db,case_id,request_key,request):
                action=db.execute('SELECT document FROM investigation_actions WHERE case_id=? AND request_key=?',(case_id,request_key)).fetchone()
                package_id=json.loads(action[0])['detail']['package_id']
                return self._package(db,case_id,package_id)
            if type(expected_version) is not int or case['version']!=expected_version:raise InvestigationConflict('case_version_conflict')
            rows,cutoff=self._selected(db,case,cutoff_at,cutoff_sequence);entries=self._entries(rows)
            profile=required(case['kind'],entries)
            history=[r for r in rows if r['kind']=='investigation_action']
            artifacts={'case_summary.json':{'case_id':case_id,'tenant_id':case['tenant'],'principal_id':case['principal'],'case_kind':case['kind'],'workflow_at_cutoff':self._workflow(rows),
                'structured_findings':self._findings(db,case_id,rows,cutoff),
                'recommended_verification':['Review bound authority and financial source revisions.',
                    'Independently reconcile uncertain or reversed provider observations.'],
                'malicious_intent_established':False,'financial_status_independent_from_case_closure':True},'timeline.json':entries,'exposure.json':exposure(rows),
                'requirements.json':profile,'investigation_history.json':[json.loads(r['document']) for r in history],
                'trust_boundary.json':{'external_submission':False,'financial_authority':False,
                    'source_authenticity':'local_records_or_explicitly_unverified_diagnostic',
                    'notes':'untrusted_text','hashes':'integrity_only_not_legal_admissibility'}}
            watermark=max((r['sequence'] for r in rows),default=0)
            package=build(case_id,cutoff,watermark,artifacts);package_id=uuid.uuid4().hex
            previous=db.execute('SELECT max(version) FROM investigation_packages WHERE case_id=?',(case_id,)).fetchone()[0] or 0
            # Incremented capture version includes the generation action; subsequent changes invalidate review.
            db.execute('INSERT INTO investigation_packages VALUES (?,?,?,?,?,?,?)',
                (package_id,case_id,previous+1,encode(package).decode(),package['content_digest'],case['version']+1,self._now()))
            stage='EVIDENCE_INCOMPLETE' if profile['missing_required_evidence'] else 'READY_FOR_REVIEW'
            db.execute('INSERT INTO investigation_preparation VALUES (?,?,NULL,NULL)',(package_id,stage))
            self._version(db,case)
            self._audit(db,case_id,actor.subject,'PACKAGE_PREPARED',request_key,request,
                {'package_id':package_id,'content_digest':package['content_digest'],'stage':stage,'previous_state':case['state'],'resulting_state':case['state']})
            return self._package(db,case_id,package_id)
    @staticmethod
    def _package(db,case_id,package_id):
        row=db.execute('SELECT p.*,s.state,s.review_case_version,s.review_actor FROM investigation_packages p JOIN investigation_preparation s ON s.package_id=p.package_id WHERE p.case_id=? AND p.package_id=?',
            (case_id,package_id)).fetchone()
        if row is None:raise InvestigationError('package_not_found_in_case')
        return {'package_id':row['package_id'],'package_version':row['version'],'stage':row['state'],
            'captured_case_version':row['captured_case_version'],'review_case_version':row['review_case_version'],
            'package':json.loads(row['document'])}
    def package(self,*,auth,case_id,package_id):
        actor=self._actor(auth)
        with self.fw._db() as db:self._case(db,actor,case_id);return self._package(db,case_id,package_id)
    def package_action(self,*,auth,case_id,package_id,request):
        from .models import PackageAction
        from .packages import verify
        actor=self._actor(auth,write=True);request=PackageAction.model_validate(request.model_dump())
        body={'actor':actor.subject,'package_id':package_id,**request.model_dump(mode='json')}
        with self.fw._db() as db:
            db.execute('BEGIN IMMEDIATE');case=self._case(db,actor,case_id);package=self._package(db,case_id,package_id)
            if self._retry(db,case_id,request.request_key,body):return package
            if case['version']!=request.expected_version:raise InvestigationConflict('case_version_conflict')
            if request.expected_digest!=package['package']['content_digest'] or not verify(package['package'])['valid']:
                raise InvestigationError('review_package_integrity_mismatch')
            if request.action=='REVIEW':
                if package['stage']!='READY_FOR_REVIEW':raise InvestigationError('package_not_ready_for_review')
                if case['version']!=package['captured_case_version']:raise InvestigationConflict('case_changed_since_package_capture')
                target='REVIEWED'
                db.execute('UPDATE investigation_preparation SET state=?,review_case_version=?,review_actor=? WHERE package_id=?',
                    (target,case['version']+1,actor.subject,package_id))
            elif request.action=='RETURN_FOR_REVISION':
                target='RETURNED_FOR_REVISION'
                db.execute('UPDATE investigation_preparation SET state=?,review_case_version=NULL WHERE package_id=?',(target,package_id))
            else:
                if package['stage']!='REVIEWED' or case['version']!=package['review_case_version']:
                    raise InvestigationConflict('package_not_reviewed_or_case_changed')
                target='SIMULATED_SUBMISSION'
                db.execute('UPDATE investigation_preparation SET state=? WHERE package_id=?',(target,package_id))
            self._version(db,case)
            self._audit(db,case_id,actor.subject,'PACKAGE_'+request.action,request.request_key,body,
                {'package_id':package_id,'content_digest':request.expected_digest,'stage':target,'reason':request.reason,
                    'target':'LOCAL_INVESTIGATION_HANDOFF_ONLY','provider_submission':False,
                    'previous_state':case['state'],'resulting_state':case['state']})
            return self._package(db,case_id,package_id)
    def response_eligibility(self,*,auth,case_id):
        actor=self._actor(auth);detail=self.detail(auth=auth,case_id=case_id)
        return {'case_id':case_id,'recovery':{'eligible_role':'principal','explicit_confirmation_required':True,
            'operation_ids':detail['operation_ids'],'actual_eligibility':'rechecked_by_existing_gateway_under_writer_transaction'},
            'external_provider_actions':False,'external_dispute_submission':False,
            'mandate_and_dispute_simulation':'Existing authenticated console simulation remains separate; no financial authority from case state.'}
    def recover_reservation(self,*,auth,case_id,request):
        request=RecoveryRequest.model_validate(request.model_dump());actor=self._actor(auth)
        if actor.role!='principal' or actor.subject!=actor.principal:raise InvestigationError('principal_recovery_permission_required')
        body={'actor':actor.subject,**request.model_dump(mode='json')}
        with self.fw._db() as db:
            db.execute('BEGIN IMMEDIATE');case=self._case(db,actor,case_id)
            old=db.execute('SELECT * FROM investigation_responses WHERE case_id=? AND request_key=?',(case_id,request.request_key)).fetchone()
            if old:
                self._retry(db,case_id,request.request_key,body)
                return {'state':old['state'],'result':json.loads(old['result']) if old['result'] else None}
            if case['version']!=request.expected_version:raise InvestigationConflict('case_version_conflict')
            linked=db.execute('SELECT 1 FROM investigation_links l JOIN investigation_observations o ON l.observation_id=o.sequence WHERE l.case_id=? AND o.operation_id=?',
                (case_id,request.operation_id)).fetchone()
            if not linked:raise InvestigationError('response_operation_not_in_case')
            db.execute("INSERT INTO investigation_responses VALUES (?,?,?,?,'PENDING',NULL)",(case_id,request.request_key,request.operation_id,actor.subject))
            self._version(db,case);self._audit(db,case_id,actor.subject,'RECOVERY_REQUESTED',request.request_key,body,
                {'operation_id':request.operation_id,'reason':request.reason,'confirmed':True,'previous_state':case['state'],'resulting_state':case['state']})
        # Existing kernel owns the financial transaction. A pending response after a
        # process crash is a review item, never assumed successful or blindly retried.
        result=self.fw.recover_undispatched(auth=auth,cancel_operation_id=request.operation_id)
        with self.fw._db() as db:
            db.execute('BEGIN IMMEDIATE');case=self._case(db,actor,case_id)
            db.execute("UPDATE investigation_responses SET state='COMPLETED',result=? WHERE case_id=? AND request_key=?",(encode(result).decode(),case_id,request.request_key))
            self._version(db,case);self._audit(db,case_id,actor.subject,'RECOVERY_RECORDED','done_'+request.request_key,
                {'response_key':request.request_key}, {'operation_id':request.operation_id,'result':result,'previous_state':case['state'],'resulting_state':case['state']})
        return {'state':'COMPLETED','result':result}

    @staticmethod
    def _workflow(rows):
        actions=sorted((r for r in rows if r['kind']=='investigation_action'),key=lambda r:r['source_order'])
        result={'state':'NOT_YET_CREATED','priority':None,'assigned_to':None,'category':None,'version':0}
        for row in actions:
            body=json.loads(row['document']);detail=body['detail'];result['version']+=1
            result['state']=detail.get('resulting_state',result['state'])
            if body['action']=='CASE_OPENED':
                result['category']=detail['reason_code'];result['priority']=detail['priority']
            if body['action']=='PRIORITY':result['priority']=detail['target']
            if body['action']=='ASSIGN':result['assigned_to']=detail['target']
        return result

    def open_case(self,*,auth,request):
        from .models import OpenCaseRequest
        actor=self._actor(auth,write=True);request=OpenCaseRequest.model_validate(request.model_dump())
        with self.fw._db() as db:
            db.execute('BEGIN IMMEDIATE')
            operation=db.execute('SELECT * FROM local_operations WHERE tenant=? AND principal=? AND operation_id=?',
                (actor.tenant,actor.principal,request.operation_id)).fetchone()
            if operation is None:raise InvestigationError('source_operation_not_found_in_scope')
            data=json.loads(operation['operation_json'])
            if request.case_kind.value=='CUSTOMER_PAYMENT_DISPUTE' and data.get('operation_type')=='SUPPLIER_INVOICE_PAYMENT':
                raise InvestigationError('payout_is_not_a_customer_payment_dispute')
            anchor='manual_operation:'+request.operation_id
            old=db.execute('SELECT * FROM investigation_cases WHERE tenant=? AND principal=? AND kind=? AND anchor=?',
                (actor.tenant,actor.principal,request.case_kind.value,anchor)).fetchone()
            body={'actor':actor.subject,**request.model_dump(mode='json')}
            if old:
                self._retry(db,old['case_id'],request.request_key,body)
                return self._view(old)
            case_id=uuid.uuid4().hex;now=self._now()
            db.execute("INSERT INTO investigation_cases VALUES (?,?,?,?,?,?,'UNVERIFIED_ALLEGATION','OPEN','NORMAL',NULL,1,?,?,NULL)",
                (case_id,actor.tenant,actor.principal,request.case_kind.value,anchor,request.category.value,now,now))
            self._audit(db,case_id,actor.subject,'CASE_OPENED',request.request_key,body,
                {'reason_code':request.category.value,'classification':'UNVERIFIED_ALLEGATION','priority':'NORMAL',
                    'reason':request.reason,'previous_state':None,'resulting_state':'OPEN'})
            sources,_=collect(db,actor.tenant,actor.principal,request.operation_id,now)
            rows=[self._store(db,actor,o) for o in sources]
            case=db.execute('SELECT * FROM investigation_cases WHERE case_id=?',(case_id,)).fetchone()
            self._attach(db,actor,case,rows,'investigator_requested_scoped_operation_review')
            return self._view(db.execute('SELECT * FROM investigation_cases WHERE case_id=?',(case_id,)).fetchone())

    @staticmethod
    def _findings(db,case_id,rows,cutoff):
        selected={r['sequence']:r for r in rows}
        findings=db.execute('SELECT * FROM investigation_findings WHERE case_id=? AND recorded_at<=? ORDER BY observation_id LIMIT 2001',
            (case_id,cutoff)).fetchall()
        if len(findings)>2000:raise InvestigationError('case_findings_limit_requires_review')
        result=[]
        for finding in findings:
            row=selected.get(finding['observation_id'])
            if row is None:continue
            result.append({'category':finding['category'],'classification':finding['classification'],
                'priority':finding['priority'],'policy_digest':finding['policy_digest'],
                'evidence_id':row['sequence'],'source_key':row['source_key'],'evidence_digest':row['digest'],
                'reason_code':'OBSERVED_'+finding['category'],
                'explanation':f'{finding["category"].replace("_"," ").lower()} is recorded by {row["kind"]}; this does not establish malicious intent.'})
        return result

    def verify_stored_package(self,*,auth,case_id,package_id):
        from .packages import verify
        actor=self._actor(auth)
        with self.fw._db() as db:
            self._case(db,actor,case_id)
            package=self._package(db,case_id,package_id)
            stored=db.execute('SELECT content_digest FROM investigation_packages WHERE case_id=? AND package_id=?',
                (case_id,package_id)).fetchone()[0]
        return verify(package['package'],stored)
