"""Versioned investigation types. Notes and case state confer no financial authority."""
from datetime import datetime
from enum import Enum
from typing import Literal
from pydantic import Field,StrictInt,StrictStr,field_validator
from authorization.contracts import StrictModel,utc


class Category(str,Enum):
    UNAUTHORIZED_OPERATION='UNAUTHORIZED_OPERATION'
    INVALID_AUTHORITY='INVALID_AUTHORITY'
    CUMULATIVE_OVERSPEND='CUMULATIVE_OVERSPEND'
    BENEFICIARY_SUBSTITUTION='BENEFICIARY_SUBSTITUTION'
    INVOICE_MANIPULATION='INVOICE_MANIPULATION'
    DUPLICATE_INVOICE='DUPLICATE_INVOICE'
    INTENT_INCONSISTENCY='INTENT_INCONSISTENCY'
    BEHAVIOURAL_OBSERVATION='BEHAVIOURAL_OBSERVATION'
    UNTRUSTED_SOURCE='UNTRUSTED_SOURCE'
    STALE_EVIDENCE='STALE_EVIDENCE'
    APPROVAL_PERMIT_MISMATCH='APPROVAL_PERMIT_MISMATCH'
    UNCERTAIN_OUTCOME='UNCERTAIN_OUTCOME'
    PAYMENT_FAILURE='PAYMENT_FAILURE'
    PROVIDER_REVERSAL='PROVIDER_REVERSAL'
    WEBHOOK_INTEGRITY='WEBHOOK_INTEGRITY'
    RECONCILIATION_CONFLICT='RECONCILIATION_CONFLICT'
    REPLAY='REPLAY'
    SUSPECTED_PROMPT_MANIPULATION='SUSPECTED_PROMPT_MANIPULATION'
    RESERVATION_RECOVERY='RESERVATION_RECOVERY'
    INSUFFICIENT_EVIDENCE='INSUFFICIENT_EVIDENCE'


class CaseKind(str,Enum):
    SUPPLIER_PAYOUT='SUPPLIER_PAYOUT'
    CUSTOMER_PAYMENT_DISPUTE='CUSTOMER_PAYMENT_DISPUTE'
    MANDATE='MANDATE'
    AI_AGENT_SECURITY='AI_AGENT_SECURITY'


class CaseState(str,Enum):
    OPEN='OPEN'
    TRIAGED='TRIAGED'
    UNDER_INVESTIGATION='UNDER_INVESTIGATION'
    AWAITING_VERIFICATION='AWAITING_VERIFICATION'
    RESOLVED='RESOLVED'
    CLOSED='CLOSED'
    REOPENED='REOPENED'


TRANSITIONS={
    'OPEN':{'TRIAGED','AWAITING_VERIFICATION'},
    'TRIAGED':{'UNDER_INVESTIGATION','AWAITING_VERIFICATION'},
    'UNDER_INVESTIGATION':{'AWAITING_VERIFICATION','RESOLVED'},
    'AWAITING_VERIFICATION':{'UNDER_INVESTIGATION','RESOLVED'},
    'RESOLVED':{'CLOSED','REOPENED'},'CLOSED':{'REOPENED'},
    'REOPENED':{'TRIAGED','UNDER_INVESTIGATION','AWAITING_VERIFICATION'},
}
Priority=Literal['LOW','NORMAL','HIGH','URGENT']


class CaseRecord(StrictModel):
    schema_version:Literal['razor-financial-case-v1']='razor-financial-case-v1'
    case_id:StrictStr
    tenant_id:StrictStr
    principal_id:StrictStr
    case_kind:CaseKind
    anchor:StrictStr
    category:Category
    classification:Literal['DETERMINISTIC_RESTRICTION','OPERATIONAL_UNCERTAINTY','OPERATIONAL_FAILURE',
        'ADVISORY_FINDING','UNVERIFIED_ALLEGATION','OFFLINE_PROVIDER_OBSERVATION']
    state:CaseState
    priority:Priority
    severity:Literal['UNASSESSED']='UNASSESSED'
    assigned_to:StrictStr|None=None
    version:StrictInt=Field(ge=1)
    created_at:datetime
    updated_at:datetime
    resolution:StrictStr|None=None
    financial_authority_granted:Literal[False]=False


class TimelineEntry(StrictModel):
    schema_version:Literal['razor-financial-timeline-entry-v1']='razor-financial-timeline-entry-v1'
    evidence_id:StrictInt
    operation_id:StrictStr
    source_key:StrictStr
    kind:StrictStr
    source_order:StrictInt
    occurred_at:datetime|None=None
    available_at:datetime
    captured_at:datetime
    trust:StrictStr
    content_digest:StrictStr
    payload:dict

    @field_validator('occurred_at','available_at','captured_at')
    @classmethod
    def aware(cls,value):return utc(value) if value is not None else None


class ActionRequest(StrictModel):
    expected_version:StrictInt=Field(ge=1)
    request_key:StrictStr=Field(min_length=1,max_length=128,pattern=r'^[A-Za-z0-9_-]+$')
    action:Literal['TRANSITION','NOTE','FINDING','REQUEST_VERIFICATION','ASSIGN','PRIORITY']
    reason:StrictStr=Field(min_length=1,max_length=2000)
    target:StrictStr|None=Field(default=None,max_length=128)


class PackageAction(StrictModel):
    expected_version:StrictInt=Field(ge=1)
    request_key:StrictStr=Field(min_length=1,max_length=128,pattern=r'^[A-Za-z0-9_-]+$')
    action:Literal['REVIEW','RETURN_FOR_REVISION','SIMULATE_SUBMISSION']
    expected_digest:StrictStr=Field(pattern=r'^[0-9a-f]{64}$')
    confirmed:Literal[True]

    @field_validator('confirmed',mode='before')
    @classmethod
    def explicit_true(cls,value):
        if type(value) is not bool or value is not True:raise ValueError('explicit_boolean_confirmation_required')
        return value

    reason:StrictStr=Field(min_length=1,max_length=2000)


class RecoveryRequest(StrictModel):
    expected_version:StrictInt=Field(ge=1)
    request_key:StrictStr=Field(min_length=1,max_length=128,pattern=r'^[A-Za-z0-9_-]+$')
    operation_id:StrictStr=Field(min_length=1,max_length=128)
    confirmed:Literal[True]

    @field_validator('confirmed',mode='before')
    @classmethod
    def explicit_true(cls,value):
        if type(value) is not bool or value is not True:raise ValueError('explicit_boolean_confirmation_required')
        return value

    reason:StrictStr=Field(min_length=1,max_length=2000)


class OpenCaseRequest(StrictModel):
    @field_validator('case_kind',mode='before')
    @classmethod
    def kind_value(cls,value):return CaseKind(value)

    @field_validator('category',mode='before')
    @classmethod
    def category_value(cls,value):return Category(value)

    case_kind:CaseKind
    category:Category
    operation_id:StrictStr=Field(min_length=1,max_length=128)
    request_key:StrictStr=Field(min_length=1,max_length=128,pattern=r'^[A-Za-z0-9_-]+$')
    reason:StrictStr=Field(min_length=1,max_length=2000)


class CaseListResponse(StrictModel):
    schema_version:Literal['razor-case-list-v1']='razor-case-list-v1'
    cases:tuple[CaseRecord,...]
    next_case_id:StrictStr|None=None


class TimelineResponse(StrictModel):
    schema_version:Literal['razor-case-timeline-v1']='razor-case-timeline-v1'
    entries:tuple[TimelineEntry,...]
    cutoff_at:datetime
    watermark:StrictInt=Field(ge=0)
    next_offset:StrictInt|None=None
    gaps:tuple[StrictStr,...]


class CaseDetailResponse(StrictModel):
    schema_version:Literal['razor-case-detail-v1']='razor-case-detail-v1'
    case:CaseRecord|None
    case_reference:dict
    case_workflow_at_cutoff:dict
    cutoff_at:datetime
    cutoff_sequence:StrictInt=Field(ge=0)
    operation_ids:tuple[StrictStr,...]
    findings:tuple[dict,...]
    exposure:dict
    explanation:dict


class IncidentRule(StrictModel):
    matches:tuple[StrictStr,...]=Field(min_length=1,max_length=100)
    category:Category
    priority:Priority
    classification:Literal['DETERMINISTIC_RESTRICTION']

    @field_validator('matches')
    @classmethod
    def nonempty(cls,values):
        if any(not value or len(value)>128 for value in values):raise ValueError('invalid_rule_match')
        return values


class IncidentPolicy(StrictModel):
    policy_version:Literal['razor-financial-incident-policy-v1']
    routine_recovery_opens_case:bool
    ordinary_validation_opens_case:bool
    advisory_proceed_opens_case:bool
    rules:tuple[IncidentRule,...]=Field(max_length=100)
