"""Deterministic evidence binding for server-enrolled local catalog purchases."""
from datetime import datetime
from typing import Literal
import hashlib
import json

from pydantic import Field, StrictInt, StrictStr, model_validator
from authorization.contracts import StrictModel, canonical, utc
from .local import FirewallError


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


class FinancialRecord(StrictModel):
    schema_version: Literal['razor-financial-record-v1'] = 'razor-financial-record-v1'
    record_id: StrictStr = Field(min_length=1, max_length=128)
    kind: Literal['beneficiary', 'purchase_obligation']
    beneficiary_id: StrictStr = Field(min_length=1, max_length=128)
    destination_ref: StrictStr | None = Field(default=None, pattern=r'^synthetic:[a-zA-Z0-9_-]{1,80}$')
    operation_id: StrictStr | None = None
    amount_minor: StrictInt | None = Field(default=None, ge=1, le=10**12)
    currency: Literal['INR'] = 'INR'
    purpose: StrictStr | None = Field(default=None, min_length=1, max_length=200)
    status: Literal['eligible', 'revoked', 'settled'] = 'eligible'
    valid_until: datetime

    @model_validator(mode='after')
    def consistent(self):
        utc(self.valid_until)
        if self.kind == 'beneficiary':
            if self.destination_ref is None or any(x is not None for x in
                    (self.operation_id, self.amount_minor, self.purpose)):
                raise FirewallError('invalid_beneficiary_record')
        elif (not self.operation_id or self.amount_minor is None or not self.purpose
              or self.destination_ref is not None):
            raise FirewallError('invalid_obligation_record')
        return self


class SourceRevision(StrictModel):
    tenant: StrictStr
    principal: StrictStr
    kind: Literal['beneficiary', 'purchase_obligation']
    record_id: StrictStr
    revision: StrictInt = Field(ge=1)
    document: StrictStr
    digest: StrictStr = Field(pattern=r'^[0-9a-f]{64}$')
    source: StrictStr
    available_at: StrictStr

    @model_validator(mode='after')
    def valid(self):
        utc(datetime.fromisoformat(self.available_at))
        record = FinancialRecord.model_validate_json(self.document)
        if digest(record.model_dump(mode='json')) != self.digest:
            raise ValueError('financial_source_digest_mismatch')
        if (record.kind, record.record_id) != (self.kind, self.record_id):
            raise ValueError('financial_source_identity_mismatch')
        return self


class EvidenceSnapshot(StrictModel):
    schema_version: Literal['razor-financial-snapshot-v1'] = 'razor-financial-snapshot-v1'
    policy_version: Literal['local-purchase-evidence-v1'] = 'local-purchase-evidence-v1'
    created_at: datetime
    operation_digest: StrictStr = Field(pattern=r'^[0-9a-f]{64}$')
    operation: dict
    sources: tuple[SourceRevision, ...] = Field(min_length=2, max_length=2)

    @model_validator(mode='after')
    def valid(self):
        from .models import CanonicalOperation
        utc(self.created_at)
        op = CanonicalOperation.model_validate_json(json.dumps(self.operation))
        if op.digest() != self.operation_digest:
            raise ValueError('financial_snapshot_operation_mismatch')
        if tuple(s.kind for s in self.sources) != ('beneficiary','purchase_obligation'):
            raise ValueError('financial_snapshot_source_kinds')
        for source in self.sources:
            if (source.tenant,source.principal)!=(op.tenant_id,op.principal_id):
                raise ValueError('financial_snapshot_source_scope')
            if datetime.fromisoformat(source.available_at)>self.created_at:
                raise ValueError('financial_snapshot_future_source')
        return self


class EvidenceBindings:
    def __init__(self, firewall):
        self.fw = firewall
        with firewall._db() as db:
            db.executescript('''
            CREATE TABLE IF NOT EXISTS evidence_grants (
              tenant TEXT, principal TEXT, subject TEXT, kind TEXT,
              PRIMARY KEY(tenant,principal,subject,kind));
            CREATE TABLE IF NOT EXISTS evidence_policy (
              tenant TEXT, merchant TEXT, PRIMARY KEY(tenant,merchant));
            CREATE TABLE IF NOT EXISTS financial_records (
              tenant TEXT, principal TEXT, kind TEXT, record_id TEXT, revision INTEGER,
              document TEXT, digest TEXT, source TEXT, available_at TEXT,
              PRIMARY KEY(tenant,principal,kind,record_id,revision));
            CREATE TABLE IF NOT EXISTS evidence_snapshots (
              tenant TEXT, operation_id TEXT, document TEXT, digest TEXT,
              PRIMARY KEY(tenant,operation_id));
            CREATE TABLE IF NOT EXISTS evidence_bindings (
              tenant TEXT, operation_id TEXT, stage TEXT, reference TEXT, digest TEXT,
              PRIMARY KEY(tenant,operation_id,stage));
            ''')
            for table in ('financial_records','evidence_snapshots','evidence_bindings','evidence_policy'):
                for action in ('UPDATE','DELETE'):
                    db.execute(f'''CREATE TRIGGER IF NOT EXISTS immutable_{table}_{action}
                        BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT,'immutable_evidence'); END''')

    def provision(self, *, tenant, principal, subject, kind):
        """Host-operator provisioning only, deliberately not an API/MCP operation."""
        if kind not in ('beneficiary','purchase_obligation','financial_beneficiary','supplier_invoice'):
            raise FirewallError('unsupported_financial_source_kind')
        with self.fw._db() as db:
            db.execute('INSERT INTO evidence_grants VALUES (?,?,?,?)', (tenant,principal,subject,kind))

    def enroll(self, *, tenant, merchant):
        """Irreversible by ordinary callers; old unbound operations become restrictive."""
        with self.fw._db() as db:
            db.execute('INSERT INTO evidence_policy VALUES (?,?)',(tenant,merchant))

    def ingest(self, *, auth, record):
        actor = self.fw._actor(auth,'financial_source')
        from .banking_models import BeneficiaryRecord, InvoiceRecord
        model = type(record) if type(record) in (BeneficiaryRecord, InvoiceRecord) else FinancialRecord
        record = model.model_validate(record.model_dump())
        now = utc(self.fw.clock())
        if record.valid_until <= now:
            raise FirewallError('financial_record_expired')
        with self.fw._db() as db:
            db.execute('BEGIN IMMEDIATE')
            if not db.execute('SELECT 1 FROM evidence_grants WHERE tenant=? AND principal=? AND subject=? AND kind=?',
                    (actor.tenant,actor.principal,actor.subject,record.kind)).fetchone():
                raise FirewallError('financial_source_authority_denied')
            prior = db.execute('SELECT max(revision) FROM financial_records WHERE tenant=? AND principal=? AND kind=? AND record_id=?',
                (actor.tenant,actor.principal,record.kind,record.record_id)).fetchone()[0] or 0
            self.fw.banking.ingest_identity(db, actor, record)
            doc = record.model_dump(mode='json')
            db.execute('INSERT INTO financial_records VALUES (?,?,?,?,?,?,?,?,?)',
                (actor.tenant,actor.principal,record.kind,record.record_id,prior+1,
                 canonical(doc).decode(),digest(doc),actor.subject,now.isoformat()))
            return prior+1

    def required(self, db, operation):
        from .banking_models import NativeOperation
        if isinstance(operation, NativeOperation): return True
        return bool(db.execute('SELECT 1 FROM evidence_policy WHERE tenant=? AND merchant=?',
            (operation.tenant_id,operation.merchant_id)).fetchone())

    def _sources(self, db, operation):
        result=[]
        for kind,record_id in (('beneficiary',operation.beneficiary_id),
                               ('purchase_obligation',operation.operation_id)):
            row=db.execute('''SELECT * FROM financial_records WHERE tenant=? AND principal=?
                AND kind=? AND record_id=? ORDER BY revision DESC LIMIT 1''',
                (operation.tenant_id,operation.principal_id,kind,record_id)).fetchone()
            if row is None: raise FirewallError('financial_evidence_missing')
            doc=json.loads(row['document'])
            record=FinancialRecord.model_validate_json(row['document'])
            now=utc(self.fw.clock())
            if (digest(doc)!=row['digest'] or datetime.fromisoformat(row['available_at'])>now
                or record.valid_until<=now or record.status!='eligible'):
                raise FirewallError('financial_evidence_ineligible')
            if record.beneficiary_id!=operation.beneficiary_id:
                raise FirewallError('financial_beneficiary_mismatch')
            if kind=='purchase_obligation' and (record.operation_id!=operation.operation_id
                or record.amount_minor!=operation.total_minor or record.currency!=operation.currency
                or record.purpose!=operation.purpose):
                raise FirewallError('financial_obligation_mismatch')
            result.append(dict(row))
        return tuple(result)

    def capture(self, db, operation):
        from .banking_models import NativeOperation
        if isinstance(operation, NativeOperation): return self.fw.banking.capture(db, operation)
        if not self.required(db,operation): return
        snapshot=EvidenceSnapshot(created_at=utc(self.fw.clock()),operation_digest=operation.digest(),
            operation=operation.model_dump(mode='json'),sources=self._sources(db,operation))
        doc=snapshot.model_dump(mode='json')
        db.execute('INSERT INTO evidence_snapshots VALUES (?,?,?,?)',
            (operation.tenant_id,operation.operation_id,canonical(doc).decode(),digest(doc)))

    def verify(self, db, operation, stage=None, reference=None):
        if not self.required(db,operation): return None
        row=db.execute('SELECT * FROM evidence_snapshots WHERE tenant=? AND operation_id=?',
            (operation.tenant_id,operation.operation_id)).fetchone()
        if row is None: raise FirewallError('financial_snapshot_missing')
        from .banking_models import NativeOperation
        if isinstance(operation, NativeOperation):
            self.fw.banking.verify(db, operation)
        else:
            snapshot=EvidenceSnapshot.model_validate_json(row['document'])
            doc=snapshot.model_dump(mode='json')
            if (digest(doc)!=row['digest'] or snapshot.operation_digest!=operation.digest()
                or snapshot.operation!=operation.model_dump(mode='json')):
                raise FirewallError('financial_snapshot_mismatch')
            if tuple(s.model_dump() for s in snapshot.sources)!=self._sources(db,operation):
                raise FirewallError('financial_source_revision_changed')
        if stage:
            bound=db.execute('SELECT * FROM evidence_bindings WHERE tenant=? AND operation_id=? AND stage=?',
                (operation.tenant_id,operation.operation_id,stage)).fetchone()
            if bound is None or (bound['reference'],bound['digest'])!=(reference,row['digest']):
                raise FirewallError('financial_binding_mismatch')
        return row['digest']

    def bind(self, db, operation, stage, reference):
        value=self.verify(db,operation)
        if value:
            db.execute('INSERT OR IGNORE INTO evidence_bindings VALUES (?,?,?,?,?)',
                (operation.tenant_id,operation.operation_id,stage,reference,value))
            self.verify(db,operation,stage,reference)

    def export(self, *, auth, operation_id):
        actor=self.fw.identities.authenticate(tenant=auth[0],subject=auth[1],secret=auth[2])
        if actor.role not in ('principal','agent'): raise FirewallError('evidence_access_denied')
        with self.fw._db() as db:
            row=db.execute('SELECT * FROM local_operations WHERE tenant=? AND operation_id=? AND principal=?',
                (actor.tenant,operation_id,actor.principal)).fetchone()
            if row is None or (actor.role=='agent' and row['agent']!=actor.subject):
                raise FirewallError('evidence_access_denied')
            snapshot=db.execute('SELECT * FROM evidence_snapshots WHERE tenant=? AND operation_id=?',
                (actor.tenant,operation_id)).fetchone()
            bindings=db.execute('SELECT stage,reference,digest FROM evidence_bindings WHERE tenant=? AND operation_id=?',
                (actor.tenant,operation_id)).fetchall()
            current=[]
            if snapshot:
                for source in json.loads(snapshot['document'])['sources']:
                    head=db.execute('''SELECT revision,digest FROM financial_records WHERE tenant=? AND principal=?
                        AND kind=? AND record_id=? ORDER BY revision DESC LIMIT 1''',
                        (actor.tenant,actor.principal,source['kind'],source['record_id'])).fetchone()
                    current.append({'kind':source['kind'],'record_id':source['record_id'],
                        'approved_revision':source['revision'],'current_revision':head['revision'] if head else None,
                        'current_digest':head['digest'] if head else None})
            provider=db.execute('SELECT outcome,invocation_count FROM simulated_provider_ops WHERE tenant=? AND provider_ref=?',
                (actor.tenant,self.fw._provider_ref(actor.tenant,operation_id))).fetchone()
            permit=db.execute('SELECT created_at,consumed_at FROM local_permits WHERE tenant=? AND operation_id=?',
                (actor.tenant,operation_id)).fetchone()
            from .models import parse_operation
            from .banking_models import NativeOperation
            operation=parse_operation(row['operation_json'])
            obligation=self.fw.banking.obligation_view(db,operation) if isinstance(operation,NativeOperation) else None
            native_effect=db.execute('SELECT effect_id,evidence_digest FROM simulated_financial_payloads WHERE tenant=? AND provider_ref=?',
                (actor.tenant,self.fw._provider_ref(actor.tenant,operation_id))).fetchone()
            recoveries=db.execute('SELECT reason,recorded_at FROM local_recovery_events WHERE tenant=? AND operation_id=?',
                (actor.tenant,operation_id)).fetchall()
            attempts=db.execute('SELECT phase,reason,recorded_at FROM local_operation_attempts WHERE tenant=? AND operation_id=?',
                (actor.tenant,operation_id)).fetchall()
        if snapshot and digest(json.loads(snapshot['document'])) != snapshot['digest']:
            raise FirewallError('financial_snapshot_mismatch')
        return {'provider_integration':self.fw.integration.export(actor.tenant,operation_id) if self.fw.integration else None,
                'snapshot':dict(snapshot) if snapshot else None,'bindings':[dict(x) for x in bindings],
                'obligation_lifecycle':obligation,'native_simulator_reference':dict(native_effect) if native_effect else None,
                'recovery_events':[dict(x) for x in recoveries],
                'operation_type':json.loads(row['operation_json']).get('operation_type','PURCHASE'),
                'rejections':[dict(x) for x in attempts], 'state':row['state'],
                'source_changes':current,'provider':dict(provider) if provider else None,
                'approval_id':row['approval_id'],'reservation_id':row['reservation_id'],
                'permit_id':row['permit_id'],
                'dispatch_verification':{'status':'verified_at_authorization_commit' if permit else 'not_authorized',
                    'verified_at':permit['consumed_at'] if permit else None,
                    'policy_version':json.loads(snapshot['document'])['policy_version'] if snapshot else 'legacy-purchase'},
                'actual_external_execution_authorized':False}
