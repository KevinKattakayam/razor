"""Explicit signed local banking authority; never inferred from purchase authority."""
import hashlib
from datetime import datetime, timedelta
from typing import Literal
from pydantic import Field, StrictInt, StrictStr, field_validator, model_validator
from .contracts import StrictModel, canonical, utc, MAX_MINOR_UNITS


class DestinationAuthority(StrictModel):
    beneficiary_id: StrictStr = Field(min_length=1,max_length=128)
    destination_ref: StrictStr = Field(pattern=r'^synthetic:[a-zA-Z0-9_-]{1,80}$')
    destination_revision: StrictInt = Field(ge=1)


class BankingContract(StrictModel):
    schema_version: Literal['razor-banking-authority-v3']
    contract_id: StrictStr = Field(min_length=1,max_length=128)
    revision: StrictInt = Field(ge=1)
    issuer_id: StrictStr = Field(min_length=1,max_length=128)
    key_id: StrictStr = Field(min_length=1,max_length=128)
    tenant_id: StrictStr = Field(min_length=1,max_length=128)
    principal_id: StrictStr = Field(min_length=1,max_length=128)
    agent_id: StrictStr = Field(min_length=1,max_length=128)
    audience: StrictStr = Field(min_length=1,max_length=128)
    issued_at: datetime
    not_before: datetime
    expires_at: datetime
    currency: Literal['INR']
    max_amount_minor: StrictInt = Field(ge=1,le=MAX_MINOR_UNITS)
    max_cumulative_minor: StrictInt = Field(ge=1,le=MAX_MINOR_UNITS)
    allowed_operation_types: tuple[Literal['SUPPLIER_INVOICE_PAYMENT'], ...] = Field(min_length=1,max_length=1)
    allowed_suppliers: tuple[StrictStr, ...] = Field(min_length=1,max_length=100)
    allowed_obligations: tuple[StrictStr, ...] = Field(min_length=1,max_length=100)
    allowed_destinations: tuple[DestinationAuthority, ...] = Field(min_length=1,max_length=100)
    approved_purposes: tuple[StrictStr, ...] = Field(min_length=1,max_length=100)
    objective: StrictStr = Field(min_length=1,max_length=1000)
    required_evidence: Literal[True] = True
    required_principal_approval: Literal[True] = True

    @field_validator('issued_at','not_before','expires_at')
    @classmethod
    def aware(cls,value): return utc(value)

    @model_validator(mode='after')
    def valid(self):
        if not self.issued_at<=self.not_before<self.expires_at or self.expires_at-self.issued_at>timedelta(days=366):
            raise ValueError('invalid_banking_authority_time')
        if self.max_cumulative_minor<self.max_amount_minor: raise ValueError('invalid_banking_limits')
        for values in (self.allowed_suppliers,self.allowed_obligations,self.approved_purposes):
            if len(set(values))!=len(values) or any(not v or '*' in v or len(v)>200 for v in values):
                raise ValueError('invalid_banking_scope')
        keys=[(v.beneficiary_id,v.destination_ref,v.destination_revision) for v in self.allowed_destinations]
        if len(set(keys))!=len(keys): raise ValueError('duplicate_destination_authority')
        return self

    def signed_bytes(self): return canonical(self.model_dump(mode='json'))
    def digest(self): return hashlib.sha256(self.signed_bytes()).hexdigest()


class BankingAction(StrictModel):
    contract_id: StrictStr
    revision: StrictInt = Field(ge=1)
    tenant_id: StrictStr
    principal_id: StrictStr
    agent_id: StrictStr
    audience: StrictStr
    action: Literal['supplier_invoice_payment'] = 'supplier_invoice_payment'
    operation_type: Literal['SUPPLIER_INVOICE_PAYMENT'] = 'SUPPLIER_INVOICE_PAYMENT'
    currency: Literal['INR']
    amount_minor: StrictInt = Field(ge=1,le=MAX_MINOR_UNITS)
    supplier_id: StrictStr
    obligation_id: StrictStr
    beneficiary_id: StrictStr
    destination_ref: StrictStr
    destination_revision: StrictInt = Field(ge=1)
    purpose: StrictStr


def verify_banking(registry, proposed, signed, state, now):
    c=signed.contract
    if isinstance(proposed,BankingAction):
        try: proposed=BankingAction.model_validate(proposed.model_dump())
        except ValueError: proposed=None
    failed=[]
    signature=False
    try:
        registry.verify_signature(signed,at=now); signature=True
    except ValueError: failed.append('signature_or_key_invalid')
    lifecycle=state=='active' and c.not_before<=now<c.expires_at
    if not lifecycle: failed.append('contract_lifecycle_or_time_invalid')
    identity=isinstance(proposed,BankingAction) and all(getattr(proposed,k)==getattr(c,k)
        for k in ('tenant_id','principal_id','agent_id','audience'))
    if not identity: failed.append('banking_identity_or_operation_type')
    if isinstance(proposed,BankingAction):
        checks={'operation_type':proposed.operation_type in c.allowed_operation_types,
            'currency':proposed.currency==c.currency,'amount':proposed.amount_minor<=c.max_amount_minor,
            'supplier':proposed.supplier_id in c.allowed_suppliers,
            'obligation':proposed.obligation_id in c.allowed_obligations,
            'destination':any((v.beneficiary_id,v.destination_ref,v.destination_revision)==
                (proposed.beneficiary_id,proposed.destination_ref,proposed.destination_revision) for v in c.allowed_destinations),
            'purpose':proposed.purpose in c.approved_purposes}
        failed.extend(k for k,v in checks.items() if not v)
    ok=not failed
    return {'authorization_verified':ok,'signature_verified':signature,'lifecycle_verified':lifecycle,
        'identity_verified':identity,'scope_verified':ok,'contract_digest':c.digest(),
        'failed_constraints':failed,'execution_authorized':False,'schema_version':c.schema_version,
        'verdict':'compatible_local_banking_scope' if ok else 'restrictive'}
