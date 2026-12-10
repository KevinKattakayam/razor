"""Invoice policy and allocation helpers inside the existing local execution kernel."""
import json
from datetime import datetime, timedelta
from authorization.banking import BankingContract, BankingAction
from authorization.contracts import canonical, utc
from .banking_models import NativeOperation, InvoicePaymentRequest, BeneficiaryRecord, InvoiceRecord, NativeSnapshot
from .local import FirewallError
from .evidence import digest


class BankingWorkflow:
    def __init__(self,fw):
        self.fw=fw
        with fw._db() as db:
            db.executescript('''
            CREATE TABLE IF NOT EXISTS native_rejections (
              sequence INTEGER PRIMARY KEY AUTOINCREMENT, tenant TEXT, principal TEXT, agent TEXT,
              operation_id TEXT, contract_id TEXT, obligation_id TEXT, reason TEXT, recorded_at TEXT);
            CREATE TABLE IF NOT EXISTS invoice_identities (
              tenant TEXT, principal TEXT, supplier TEXT, invoice_ref TEXT, obligation_id TEXT,
              PRIMARY KEY(tenant,principal,obligation_id), UNIQUE(tenant,principal,supplier,invoice_ref));
            CREATE TABLE IF NOT EXISTS invoice_allocations (
              tenant TEXT, principal TEXT, obligation_id TEXT, reservation_id TEXT UNIQUE
              REFERENCES financial_reservations(reservation_id),
              PRIMARY KEY(tenant,principal,obligation_id,reservation_id));
            CREATE TABLE IF NOT EXISTS local_recovery_events (
              tenant TEXT, operation_id TEXT, reason TEXT, recorded_at TEXT,
              PRIMARY KEY(tenant,operation_id));
            ''')
            for table in ('invoice_identities','invoice_allocations','local_recovery_events','native_rejections'):
                for action in ('UPDATE','DELETE'):
                    db.execute(f"CREATE TRIGGER IF NOT EXISTS immutable_{table}_{action} BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT,'immutable_financial_history'); END")

    def ingest_identity(self,db,actor,record):
        if not isinstance(record,InvoiceRecord): return
        prior=db.execute('SELECT * FROM invoice_identities WHERE tenant=? AND principal=? AND obligation_id=?',
            (actor.tenant,actor.principal,record.record_id)).fetchone()
        if prior and (prior['supplier'],prior['invoice_ref'])!=(record.supplier_id,record.invoice_ref):
            raise FirewallError('invoice_identity_immutable')
        db.execute('INSERT OR IGNORE INTO invoice_identities VALUES (?,?,?,?,?)',
            (actor.tenant,actor.principal,record.supplier_id,record.invoice_ref,record.record_id))
        exact=db.execute('SELECT obligation_id FROM invoice_identities WHERE tenant=? AND principal=? AND supplier=? AND invoice_ref=?',
            (actor.tenant,actor.principal,record.supplier_id,record.invoice_ref)).fetchone()
        if exact is None or exact[0]!=record.record_id: raise FirewallError('duplicate_invoice_identity')

    def source(self,db,tenant,principal,kind,record_id):
        row=db.execute('SELECT * FROM financial_records WHERE tenant=? AND principal=? AND kind=? AND record_id=? ORDER BY revision DESC LIMIT 1',
            (tenant,principal,kind,record_id)).fetchone()
        if not row: raise FirewallError('native_financial_record_missing')
        model=BeneficiaryRecord if kind=='financial_beneficiary' else InvoiceRecord
        record=model.model_validate_json(row['document'])
        if digest(record.model_dump(mode='json'))!=row['digest']: raise FirewallError('native_source_digest_mismatch')
        if datetime.fromisoformat(row['available_at'])>utc(self.fw.clock()) or record.valid_until<=utc(self.fw.clock()) or record.status!='eligible':
            raise FirewallError('native_financial_record_ineligible')
        return dict(row),record

    def allocations(self,db,tenant,principal,obligation_id):
        return db.execute('''SELECT r.* FROM invoice_allocations a JOIN financial_reservations r
            ON r.reservation_id=a.reservation_id WHERE a.tenant=? AND a.principal=? AND a.obligation_id=?''',
            (tenant,principal,obligation_id)).fetchall()

    def eligible(self,db,op,allow_own=False):
        rows=self.allocations(db,op.tenant_id,op.principal_id,op.obligation_id)
        for row in rows:
            if self.fw.ledger.OBLIGATION.get(row['state']) and not (allow_own and row['operation_id']==op.operation_id and row['state']=='RESERVED'):
                raise FirewallError('invoice_already_allocated_or_settled')

    def sources(self,db,op):
        b,beneficiary=self.source(db,op.tenant_id,op.principal_id,'financial_beneficiary',op.beneficiary_id)
        i,invoice=self.source(db,op.tenant_id,op.principal_id,'supplier_invoice',op.obligation_id)
        if (beneficiary.supplier_id,beneficiary.destination_ref,b['revision'])!=(op.supplier_id,op.destination_ref,op.destination_revision):
            raise FirewallError('beneficiary_destination_changed')
        if (invoice.supplier_id,invoice.beneficiary_id,invoice.invoice_ref,invoice.amount_minor,invoice.currency,invoice.purpose,i['revision'])!=(
            op.supplier_id,op.beneficiary_id,op.invoice_ref,op.total_minor,op.currency,op.purpose,op.obligation_revision):
            raise FirewallError('invoice_revision_or_facts_changed')
        return (b,i)

    def capture(self,db,op):
        snapshot=NativeSnapshot(created_at=utc(self.fw.clock()),operation_digest=op.digest(),operation=op,sources=self.sources(db,op))
        doc=snapshot.model_dump(mode='json')
        db.execute('INSERT INTO evidence_snapshots VALUES (?,?,?,?)',
            (op.tenant_id,op.operation_id,canonical(doc).decode(),digest(doc)))

    def verify(self,db,op):
        row=db.execute('SELECT * FROM evidence_snapshots WHERE tenant=? AND operation_id=?',(op.tenant_id,op.operation_id)).fetchone()
        if not row: raise FirewallError('native_snapshot_missing')
        snapshot=NativeSnapshot.model_validate_json(row['document'])
        if digest(snapshot.model_dump(mode='json'))!=row['digest'] or snapshot.operation!=op:
            raise FirewallError('native_snapshot_mismatch')
        if snapshot.sources!=self.sources(db,op): raise FirewallError('native_source_revision_changed')
        self.eligible(db,op,allow_own=True)
        return row['digest']

    @staticmethod
    def action(op):
        return BankingAction(contract_id=op.contract_id,revision=op.contract_revision,tenant_id=op.tenant_id,
            principal_id=op.principal_id,agent_id=op.agent_id,audience=op.audience,currency=op.currency,
            amount_minor=op.total_minor,supplier_id=op.supplier_id,obligation_id=op.obligation_id,
            beneficiary_id=op.beneficiary_id,destination_ref=op.destination_ref,
            destination_revision=op.destination_revision,purpose=op.purpose)

    def propose(self,auth,request):
        actor=self.fw._actor(auth,'agent')
        request=InvoicePaymentRequest.model_validate(request.model_dump())
        with self.fw._db() as db:
            db.execute('BEGIN IMMEDIATE')
            old=db.execute('SELECT * FROM local_operations WHERE tenant=? AND operation_id=?',(actor.tenant,request.operation_id)).fetchone()
            encoded=canonical(request.model_dump(mode='json')).decode()
            if old:
                if old['request_json']!=encoded or (old['principal'],old['agent'])!=(actor.principal,actor.subject):
                    raise FirewallError('operation_id_content_conflict')
                return self.fw._operation_view(old)
            c=self.fw._contract(db,tenant=actor.tenant,contract_id=request.contract_id,revision=request.revision)
            if not isinstance(c,BankingContract): raise FirewallError('banking_authority_required')
            if (c.principal_id,c.agent_id)!=(actor.principal,actor.subject): raise FirewallError('contract_identity_mismatch')
            self.fw._approval(db,kind='contract',tenant=actor.tenant,principal=actor.principal,agent=actor.subject,
                contract_id=c.contract_id,revision=c.revision,contract_digest=c.digest())
            i,invoice=self.source(db,actor.tenant,actor.principal,'supplier_invoice',request.obligation_id)
            b,beneficiary=self.source(db,actor.tenant,actor.principal,'financial_beneficiary',invoice.beneficiary_id)
            now=utc(self.fw.clock())
            op=NativeOperation(operation_id=request.operation_id,tenant_id=actor.tenant,principal_id=actor.principal,
                agent_id=actor.subject,audience=c.audience,contract_id=c.contract_id,contract_revision=c.revision,
                contract_digest=c.digest(),supplier_id=invoice.supplier_id,beneficiary_id=invoice.beneficiary_id,
                destination_ref=beneficiary.destination_ref,destination_revision=b['revision'],obligation_id=invoice.record_id,
                obligation_revision=i['revision'],invoice_ref=invoice.invoice_ref,currency=invoice.currency,
                total_minor=invoice.amount_minor,purpose=invoice.purpose,created_at=now,
                expires_at=min(now+timedelta(minutes=15),c.expires_at,invoice.valid_until,beneficiary.valid_until))
            self.fw._require_scope(op); self.sources(db,op); self.eligible(db,op)
            self.capture(db,op)
            db.execute('INSERT INTO local_operations VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                (actor.tenant,op.operation_id,actor.principal,actor.subject,op.digest(),op.encoded().decode(),encoded,
                 'PROPOSED',None,None,None,None,None,now.isoformat()))
            self.fw.events.append(db,event_type='operation_proposed',tenant=actor.tenant,principal=actor.principal,
                agent=actor.subject,contract_id=c.contract_id,revision=c.revision,operation_id=op.operation_id,
                payload={'operation_type':op.operation_type,'amount_minor':op.total_minor,'currency':op.currency,
                    'obligation_id':op.obligation_id,'transaction_fact_source':'trusted_local_financial_records',
                    'purchase_features':'not_applicable'})
            return self.fw._operation_view(db.execute('SELECT * FROM local_operations WHERE tenant=? AND operation_id=?',
                (actor.tenant,op.operation_id)).fetchone())

    def allocate(self,db,op,reservation):
        self.eligible(db,op,allow_own=True)
        db.execute('INSERT OR IGNORE INTO invoice_allocations VALUES (?,?,?,?)',
            (op.tenant_id,op.principal_id,op.obligation_id,reservation['reservation_id']))

    def obligation_view(self,db,op):
        row=db.execute("SELECT * FROM financial_records WHERE tenant=? AND principal=? AND kind='supplier_invoice' AND record_id=? ORDER BY revision DESC LIMIT 1",
            (op.tenant_id,op.principal_id,op.obligation_id)).fetchone()
        invoice=InvoiceRecord.model_validate_json(row['document'])
        allocations=self.allocations(db,op.tenant_id,op.principal_id,op.obligation_id)
        totals={bucket:sum(r['amount'] for r in allocations if self.fw.ledger.OBLIGATION.get(r['state'])==bucket)
            for bucket in ('committed','reserved','uncertain')}
        state=('OUTCOME_UNCERTAIN' if totals['uncertain'] else 'RESERVED' if totals['reserved'] else
            'SETTLED' if totals['committed'] else 'CANCELLED' if invoice.status=='cancelled' else
            'DISPUTED' if invoice.status=='disputed' else 'OPEN')
        return {'obligation_id':op.obligation_id,'supplier_id':invoice.supplier_id,'invoice_ref':invoice.invoice_ref,
            'revision':row['revision'],'amount_minor':invoice.amount_minor,'currency':invoice.currency,
            'settled_minor':totals['committed'],'reserved_minor':totals['reserved'],'uncertain_minor':totals['uncertain'],
            'outstanding_minor':max(0,invoice.amount_minor-totals['committed']),
            'available_minor':max(0,invoice.amount_minor-sum(totals.values())), 'state':state,
            'record_status':invoice.status,'valid_until':invoice.valid_until.isoformat(),
            'partial_payments_supported':False,'authority':'locally_provisioned_simulation'}

    def inspect(self,db,row,op,auth):
        provider=self.fw.provider.snapshot(tenant=op.tenant_id,provider_ref=self.fw._provider_ref(op.tenant_id,op.operation_id))
        if self.fw.integration is not None:
            provider=self.fw.integration.status(op.tenant_id,op.operation_id) or provider
        approval=db.execute('SELECT state FROM local_approvals WHERE approval_id=?',(row['approval_id'],)).fetchone()
        return {**self.fw._operation_view(row),'operation':op.model_dump(mode='json'),
            'operation_type':op.operation_type,'approval_state':approval[0] if approval else None,
            'financial_account':self.fw.ledger.account(tenant=op.tenant_id,contract_id=op.contract_id),
            'obligation':self.obligation_view(db,op),'provider':provider,
            'intelligence':self.intelligence(db,op),
            'financial_evidence':self.fw.evidence.export(auth=auth,operation_id=op.operation_id)}

    def intelligence(self,db,op):
        proposal=db.execute("SELECT sequence,recorded_at FROM behaviour_events WHERE tenant=? AND operation_id=? AND event_type='operation_proposed' ORDER BY sequence LIMIT 1",
            (op.tenant_id,op.operation_id)).fetchone()
        rows=db.execute("SELECT event_type,payload_json FROM behaviour_events WHERE tenant=? AND principal=? AND agent=? AND operation_id IS NOT ? AND sequence<? AND recorded_at<=?",
            (op.tenant_id,op.principal_id,op.agent_id,op.operation_id,proposal['sequence'],proposal['recorded_at'])).fetchall()
        native=[json.loads(r['payload_json']) for r in rows if r['event_type']=='operation_proposed'
            and json.loads(r['payload_json']).get('operation_type')=='SUPPLIER_INVOICE_PAYMENT']
        return {'schema_version':'razor-native-financial-observations-v1','decision_effect':'none_shadow_only',
            'execution_authorized':False,'source':'server_observed_local_journal',
            'cutoff_at':proposal['recorded_at'],'cutoff_sequence':proposal['sequence'],
            'prior_native_proposals':len(native),'prior_denied_attempts':sum(r['event_type']=='policy_denied' for r in rows),
            'prior_proposed_minor_same_currency':sum(r['amount_minor'] for r in native if r['currency']==op.currency),
            'history_available':bool(native),'merchant_product_quantity_features':'not_applicable',
            'historical_model':'incompatible_not_invoked','trusted_34_purchase_features':'incompatible_not_invoked',
            'semantic_method':'exact_signed_purpose_comparison_no_neural_inference',
            'provenance_method':'versioned_source_scope_integrity_and_freshness',
            'limitation':'Local proposal observations are not settled outcomes or calibrated fraud probabilities.'}

    def incident(self, *, auth, operation_id):
        actor=self.fw.identities.authenticate(tenant=auth[0],subject=auth[1],secret=auth[2])
        if actor.role not in ('principal','agent'): raise FirewallError('incident_access_denied')
        with self.fw._db() as db:
            attempts=db.execute('SELECT operation_id,contract_id,obligation_id,reason,recorded_at,agent FROM native_rejections WHERE tenant=? AND principal=? AND operation_id=? ORDER BY sequence',
                (actor.tenant,actor.principal,operation_id)).fetchall()
            if actor.role=='agent': attempts=[r for r in attempts if r['agent']==actor.subject]
            row=db.execute('SELECT * FROM local_operations WHERE tenant=? AND principal=? AND operation_id=?',
                (actor.tenant,actor.principal,operation_id)).fetchone()
            if row and actor.role=='agent' and row['agent']!=actor.subject: raise FirewallError('incident_access_denied')
        if not attempts and row is None: raise FirewallError('incident_not_found')
        return {'incident_version':'razor-native-financial-incident-v1',
            'rejected_requests':[dict(r) for r in attempts],
            'request_fact_trust':'agent_claims_with_server_observed_rejection',
            'financial_evidence':self.fw.evidence.export(auth=auth,operation_id=operation_id) if row else None,
            'actual_external_execution_authorized':False}
