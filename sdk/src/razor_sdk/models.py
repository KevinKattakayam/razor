"""Dependency-free exact request validation and typed response views."""
from dataclasses import dataclass, field
import re
from typing import Any, Literal, TypedDict
from .errors import InvalidRequest, MalformedResponse

JSON = dict[str, Any]


def identifier(value):
    if type(value) is not str or not 1<=len(value)<=128 or any(ord(c)<32 for c in value):
        raise InvalidRequest('invalid_identifier')
    return value


def integer(value, minimum=1, maximum=10**12):
    if type(value) is not int or not minimum<=value<=maximum:raise InvalidRequest('invalid_integer')
    return value


@dataclass(frozen=True)
class InvoicePayment:
    operation_id:str
    contract_id:str
    revision:int
    obligation_id:str
    def to_dict(self):
        return {'operation_type':'SUPPLIER_INVOICE_PAYMENT','operation_id':identifier(self.operation_id),
            'contract_id':identifier(self.contract_id),'revision':integer(self.revision),
            'obligation_id':identifier(self.obligation_id)}


@dataclass(frozen=True)
class PurchaseLine:
    sku:str
    quantity:int
    def to_dict(self):return {'sku':identifier(self.sku),'quantity':integer(self.quantity,1,1000)}


@dataclass(frozen=True)
class Purchase:
    operation_id:str
    contract_id:str
    revision:int
    merchant_id:str
    lines:tuple[PurchaseLine,...]
    def to_dict(self):
        if not 1<=len(self.lines)<=100:raise InvalidRequest('invalid_lines')
        totals={}
        for line in self.lines:
            row=line.to_dict();totals[row['sku']]=totals.get(row['sku'],0)+row['quantity']
        if any(q>1000 for q in totals.values()):raise InvalidRequest('invalid_quantity')
        return {'operation_id':identifier(self.operation_id),'contract_id':identifier(self.contract_id),
            'revision':integer(self.revision),'merchant_id':identifier(self.merchant_id),'action':'payment',
            'lines':[{'sku':sku,'quantity':q} for sku,q in sorted(totals.items())]}


@dataclass(frozen=True)
class Credentials:
    tenant:str
    subject:str
    secret:str=field(repr=False)
    def __post_init__(self):
        identifier(self.tenant);identifier(self.subject)
        if '/' in self.tenant or '/' in self.subject or ':' in self.tenant or ':' in self.subject:
            raise InvalidRequest('invalid_identity')
        if type(self.secret) is not str or not self.secret or any(ord(c)<32 for c in self.secret):
            raise InvalidRequest('invalid_secret')


class FinancialExposure(TypedDict):
    schema_version:str
    currencies:dict[str,dict[str,int]]
    financial_records_available:bool
    non_additive_fields:list[str]
    limitations:list[str]

class Timeline(TypedDict):
    entries:list[JSON]
    cutoff_at:str
    watermark:int
    next_offset:int|None
    gaps:list[str]

class InvestigationSummary(TypedDict):
    case_id:str
    state:str
    category:str
    classification:str
    version:int
    severity:Literal['UNASSESSED']

class AdvisoryAssessment(TypedDict):
    schema_version:str
    operation_id:str
    advisory_only:bool
    execution_authorized:bool
    availability:str
    observations:JSON|None

class ApprovalView(TypedDict):
    approval_id:str
    state:str
    operation_digest:str|None
    execution_authorized:bool

class EvidenceReference(TypedDict):
    schema_version:str
    content_digest:str
    case_id:str


@dataclass(frozen=True)
class OperationStatus:
    operation_id:str
    state:str
    operation_digest:str
    raw:JSON=field(repr=False)
    @classmethod
    def from_dict(cls,data):
        if not all(type(data.get(k)) is str and data[k] for k in ('operation_id','state','operation_digest')):
            raise MalformedResponse('invalid_operation_response')
        if re.fullmatch(r'[0-9a-f]{64}',data['operation_digest']) is None:
            raise MalformedResponse('invalid_operation_digest')
        if data['state'] not in {'PROPOSED','PREPARED','DISPATCH_PENDING','OUTCOME_UNKNOWN','COMMITTED','FAILED','DENIED','CANCELLED'}:
            raise MalformedResponse('unknown_operation_state')
        return cls(data['operation_id'],data['state'],data['operation_digest'],data)
    @property
    def uncertain(self):return self.state in ('DISPATCH_PENDING','OUTCOME_UNKNOWN')
    @property
    def locally_committed(self):return self.state=='COMMITTED'
