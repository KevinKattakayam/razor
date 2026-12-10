"""Native supplier payments have no SKU, cart, merchant quote or product category."""
from datetime import datetime
from typing import Literal
import hashlib
from pydantic import Field, StrictInt, StrictStr, field_validator, model_validator
from authorization.contracts import StrictModel, canonical, utc

ID=StrictStr


class InvoicePaymentRequest(StrictModel):
    operation_type: Literal['SUPPLIER_INVOICE_PAYMENT'] = 'SUPPLIER_INVOICE_PAYMENT'
    operation_id: ID = Field(min_length=1,max_length=128)
    contract_id: ID = Field(min_length=1,max_length=128)
    revision: StrictInt = Field(ge=1)
    obligation_id: ID = Field(min_length=1,max_length=128)


class NativeOperation(StrictModel):
    schema_version: Literal['razor-financial-operation-v3'] = 'razor-financial-operation-v3'
    operation_type: Literal['SUPPLIER_INVOICE_PAYMENT'] = 'SUPPLIER_INVOICE_PAYMENT'
    operation_id: ID
    tenant_id: ID
    principal_id: ID
    agent_id: ID
    audience: ID
    contract_id: ID
    contract_revision: StrictInt = Field(ge=1)
    contract_digest: ID = Field(pattern=r'^[0-9a-f]{64}$')
    contract_schema_version: Literal['razor-banking-authority-v3'] = 'razor-banking-authority-v3'
    action: Literal['supplier_invoice_payment'] = 'supplier_invoice_payment'
    supplier_id: ID
    beneficiary_id: ID
    destination_ref: ID = Field(pattern=r'^synthetic:[a-zA-Z0-9_-]{1,80}$')
    destination_revision: StrictInt = Field(ge=1)
    obligation_id: ID
    obligation_revision: StrictInt = Field(ge=1)
    invoice_ref: ID
    currency: Literal['INR']
    total_minor: StrictInt = Field(ge=1,le=10**12)
    purpose: ID
    created_at: datetime
    expires_at: datetime

    @field_validator('created_at','expires_at')
    @classmethod
    def aware(cls,v): return utc(v)

    @model_validator(mode='after')
    def valid(self):
        if self.expires_at<=self.created_at: raise ValueError('invalid_operation_window')
        for name in ('operation_id','tenant_id','principal_id','agent_id','audience','contract_id',
                     'supplier_id','beneficiary_id','obligation_id','invoice_ref','purpose'):
            if not 1<=len(getattr(self,name))<=200: raise ValueError('invalid_financial_identifier')
        return self

    def encoded(self): return canonical(self.model_dump(mode='json',exclude_none=True))
    def digest(self): return hashlib.sha256(self.encoded()).hexdigest()


class BeneficiaryRecord(StrictModel):
    schema_version: Literal['razor-native-beneficiary-v1'] = 'razor-native-beneficiary-v1'
    kind: Literal['financial_beneficiary'] = 'financial_beneficiary'
    record_id: ID = Field(min_length=1,max_length=128)
    supplier_id: ID = Field(min_length=1,max_length=128)
    destination_ref: ID = Field(pattern=r'^synthetic:[a-zA-Z0-9_-]{1,80}$')
    status: Literal['eligible','revoked'] = 'eligible'
    valid_until: datetime

    @field_validator('valid_until')
    @classmethod
    def aware(cls,v): return utc(v)


class InvoiceRecord(StrictModel):
    schema_version: Literal['razor-supplier-invoice-v1'] = 'razor-supplier-invoice-v1'
    kind: Literal['supplier_invoice'] = 'supplier_invoice'
    record_id: ID = Field(min_length=1,max_length=128)
    supplier_id: ID = Field(min_length=1,max_length=128)
    beneficiary_id: ID = Field(min_length=1,max_length=128)
    invoice_ref: ID = Field(min_length=1,max_length=128)
    amount_minor: StrictInt = Field(ge=1,le=10**12)
    currency: Literal['INR'] = 'INR'
    purpose: ID = Field(min_length=1,max_length=200)
    status: Literal['eligible','cancelled','disputed'] = 'eligible'
    valid_until: datetime

    @field_validator('valid_until')
    @classmethod
    def aware(cls,v): return utc(v)


class NativeSnapshot(StrictModel):
    schema_version: Literal['razor-native-financial-snapshot-v1'] = 'razor-native-financial-snapshot-v1'
    policy_version: Literal['supplier-invoice-full-settlement-v1'] = 'supplier-invoice-full-settlement-v1'
    created_at: datetime
    operation_digest: ID = Field(pattern=r'^[0-9a-f]{64}$')
    operation: NativeOperation
    sources: tuple[dict,...] = Field(min_length=2,max_length=2)

    @model_validator(mode='after')
    def valid(self):
        utc(self.created_at)
        if self.operation.digest()!=self.operation_digest: raise ValueError('native_snapshot_digest_mismatch')
        for row,kind,model in zip(self.sources,('financial_beneficiary','supplier_invoice'),(BeneficiaryRecord,InvoiceRecord)):
            if set(row)!={'tenant','principal','kind','record_id','revision','document','digest','source','available_at'}:
                raise ValueError('native_snapshot_source_fields')
            record=model.model_validate_json(row['document'])
            if (row['tenant'],row['principal'],row['kind'])!=(self.operation.tenant_id,self.operation.principal_id,kind):
                raise ValueError('native_snapshot_source_scope')
            if record.record_id!=row['record_id'] or type(row['revision']) is not int or row['revision']<1:
                raise ValueError('native_snapshot_source_identity')
            if hashlib.sha256(canonical(record.model_dump(mode='json'))).hexdigest()!=row['digest']:
                raise ValueError('native_snapshot_source_digest')
            if utc(datetime.fromisoformat(row['available_at']))>self.created_at:
                raise ValueError('native_snapshot_future_source')
        return self
