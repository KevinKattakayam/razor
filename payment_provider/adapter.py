"""Offline-validated RazorpayX mapping, with no HTTP credential or URL fields."""
import hashlib
from typing import Literal,Protocol
from pydantic import Field,StrictStr,StrictInt,model_validator
from authorization.contracts import StrictModel,canonical
from execution_firewall.banking_models import NativeOperation


def digest(value): return hashlib.sha256(canonical(value)).hexdigest()


class FundMapping(StrictModel):
    beneficiary_id: StrictStr
    destination_ref: StrictStr = Field(pattern=r'^synthetic:[a-zA-Z0-9_-]{1,80}$')
    destination_revision: StrictInt = Field(ge=1)
    fund_account_id: StrictStr = Field(pattern=r'^fa_fixture[A-Za-z0-9]+$')


class AdapterConfig(StrictModel):
    config_version: Literal['razor-offline-payout-config-v1']='razor-offline-payout-config-v1'
    provider: Literal['RAZORPAYX']='RAZORPAYX'
    environment: Literal['OFFLINE_PROVIDER_FIXTURES']='OFFLINE_PROVIDER_FIXTURES'
    tenant_id: StrictStr
    principal_id: StrictStr
    provider_account_id: StrictStr = Field(pattern=r'^acc_fixture[A-Za-z0-9]+$')
    source_account_number: Literal['0000000000000000']='0000000000000000'
    mode: Literal['IMPS','NEFT']='IMPS'
    purpose: Literal['vendor bill']='vendor bill'
    fees_policy: Literal['offline_zero_only_external_unknown_ineligible']='offline_zero_only_external_unknown_ineligible'
    mappings: tuple[FundMapping,...] = Field(min_length=1,max_length=100)

    @model_validator(mode='after')
    def unique(self):
        keys=[(m.beneficiary_id,m.destination_ref,m.destination_revision) for m in self.mappings]
        if len(set(keys))!=len(keys):raise ValueError('duplicate_provider_mapping')
        return self


class FinancialAdapter(Protocol):
    def capabilities(self)->dict: ...
    def validate_operation(self,operation): ...
    def build_request(self,operation,evidence_digest)->dict: ...
    def validate_request(self,operation,evidence_digest,request): ...
    def interpret_webhook(self,body): ...
    def normalize(self,entity,request)->str: ...


class RazorpayXAdapter:
    def __init__(self,config): self.config=AdapterConfig.model_validate(config.model_dump())
    def capabilities(self):
        return {'provider':'RAZORPAYX','environment':self.config.environment,
            'operation_types':['SUPPLIER_INVOICE_PAYMENT'],'external_execution_eligible':False,
            'fees':'zero_offline_fixture_only','authentication':'not_externally_verified',
            'idempotency_header':'X-Payout-Idempotency','status':'offline_validated_only'}
    def validate_operation(self,operation):
        return NativeOperation.model_validate(operation.model_dump())
    def interpret_webhook(self,body):
        try:entity=body['payload']['payout']['entity']
        except (KeyError,TypeError):raise ValueError('webhook_payout_structure_invalid')
        if not isinstance(entity,dict):raise ValueError('webhook_payout_structure_invalid')
        return entity
    def build_request(self,operation,evidence_digest):
        op=self.validate_operation(operation)
        if (op.tenant_id,op.principal_id)!=(self.config.tenant_id,self.config.principal_id):raise ValueError('provider_scope_mismatch')
        if len(evidence_digest)!=64 or any(c not in '0123456789abcdef' for c in evidence_digest):raise ValueError('invalid_evidence_digest')
        if op.total_minor<100:raise ValueError('payout_below_documented_minimum')
        matches=[m for m in self.config.mappings if (m.beneficiary_id,m.destination_ref,m.destination_revision)==
            (op.beneficiary_id,op.destination_ref,op.destination_revision)]
        if len(matches)!=1:raise ValueError('authoritative_fund_mapping_missing')
        return {'account_number':self.config.source_account_number,'fund_account_id':matches[0].fund_account_id,
            'amount':op.total_minor,'currency':op.currency,'mode':self.config.mode,'purpose':self.config.purpose,
            'queue_if_low_balance':False,'reference_id':op.digest()[:40],
            'notes':{'razor_operation_digest':op.digest(),'razor_evidence_digest':evidence_digest,
                'razor_obligation_digest':digest({'obligation_id':op.obligation_id,'invoice_ref':op.invoice_ref}),
                'razor_approved_purpose_digest':hashlib.sha256(op.purpose.encode()).hexdigest()}}
    def validate_request(self,op,evidence_digest,request):
        if canonical(request)!=canonical(self.build_request(op,evidence_digest)):raise ValueError('provider_request_binding_mismatch')
    def normalize(self,entity,request):
        if (not isinstance(entity,dict) or entity.get('entity')!='payout' or
            type(entity.get('amount')) is not int or entity.get('amount')!=request['amount'] or
            any(entity.get(k)!=request[k] for k in ('currency','fund_account_id','reference_id','purpose','mode','notes')) or
            type(entity.get('fees')) is not int or type(entity.get('tax')) is not int or
            entity['fees']!=0 or entity['tax']!=0):
            raise ValueError('provider_financial_identity_or_charges_mismatch')
        if not isinstance(entity.get('id'),str) or not entity['id'].startswith('pout_'):raise ValueError('provider_id_missing')
        status=entity.get('status')
        if status not in {'pending','queued','scheduled','processing','processed','failed','reversed','cancelled','rejected'}:
            raise ValueError('provider_status_unknown')
        return status


class ProviderRuntime(Protocol):
    def prepare_dispatch(self,db,operation,*,approval_id,reservation_id,permit_id): ...
    def invoke(self,*,capability,tenant,operation_id): ...
    def status(self,tenant,operation_id): ...
    def receive(self,*,raw,signature,event_id): ...
    def reconcile(self,tenant,operation_id): ...
    def export(self,tenant,operation_id): ...
