"""Strict versioned decision context; operational facts need trusted assembly."""
from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, model_validator

from authorization.contracts import canonical


class Strict(BaseModel):
    model_config=ConfigDict(strict=True,extra='forbid',frozen=True)


class HardCheck(Strict):
    name: StrictStr = Field(min_length=1,max_length=80)
    status: Literal['PASS','DENY','UNRESOLVED']
    reason_code: StrictStr = Field(min_length=1,max_length=100)
    source: Literal['local_authorization_registry','local_execution_gateway',
                    'local_financial_ledger','author_provisional_fixture']


class Exposure(Strict):
    currency: Literal['INR']
    proposed_minor: StrictInt = Field(ge=1,le=10**12)
    ceiling_minor: StrictInt | None = Field(default=None,ge=1,le=10**12)
    committed_minor: StrictInt | None = Field(default=None,ge=0,le=10**12)
    reserved_minor: StrictInt | None = Field(default=None,ge=0,le=10**12)
    uncertain_minor: StrictInt | None = Field(default=None,ge=0,le=10**12)
    available_minor: StrictInt | None = Field(default=None,ge=0,le=10**12)
    quantity_unit: Literal['each'] | None = None
    quantity_available: StrictInt | None = Field(default=None,ge=0,le=10**12)
    source: Literal['local_financial_ledger','author_provisional_fixture']

    @model_validator(mode='after')
    def consistent(self):
        vals=(self.ceiling_minor,self.committed_minor,self.reserved_minor,
              self.uncertain_minor,self.available_minor)
        if any(x is None for x in vals) and any(x is not None for x in vals):
            raise ValueError('partial_exposure_state')
        if all(x is not None for x in vals):
            expected=max(0,self.ceiling_minor-self.committed_minor-
                         self.reserved_minor-self.uncertain_minor)
            if self.available_minor!=expected:
                raise ValueError('exposure_accounting_mismatch')
        if (self.quantity_unit is None)!=(self.quantity_available is None):
            raise ValueError('quantity_unit_missing')
        return self


class EvidenceEnvelope(Strict):
    kind: Literal['provenance','semantic','behaviour']
    tenant_id: StrictStr = Field(min_length=1,max_length=128)
    principal_id: StrictStr = Field(min_length=1,max_length=128)
    agent_id: StrictStr = Field(min_length=1,max_length=128)
    operation_digest: StrictStr = Field(pattern=r'^[0-9a-f]{64}$')
    contract_digest: StrictStr | None = Field(default=None,pattern=r'^[0-9a-f]{64}$')
    contract_revision: StrictInt | None = Field(default=None,ge=1)
    cutoff_at: datetime
    source_version: StrictStr = Field(min_length=1,max_length=100)
    payload_digest: StrictStr = Field(pattern=r'^[0-9a-f]{64}$')
    payload: dict

    @model_validator(mode='after')
    def valid_payload(self):
        if self.cutoff_at.tzinfo is None or self.cutoff_at.utcoffset() is None:
            raise ValueError('evidence_cutoff_naive')
        try:
            encoded=canonical(self.payload)
        except (TypeError,ValueError) as exc:
            raise ValueError('invalid_evidence_payload') from exc
        if len(encoded)>1_000_000 or hashlib.sha256(encoded).hexdigest()!=self.payload_digest:
            raise ValueError('evidence_payload_digest_mismatch')
        expected={'provenance':('razor-financial-provenance-shadow-v1',),
                  'semantic':('razor-item-semantic-shadow-v1','razor-financial-purpose-semantic-v1'),
                  'behaviour':('razor-behaviour-analysis-v1',)}[self.kind]
        version_key={'provenance':'analysis_version','semantic':'evidence_version',
                     'behaviour':'analysis_version'}[self.kind]
        if self.source_version not in expected or self.payload.get(version_key)!=self.source_version:
            raise ValueError('evidence_version_mismatch')
        if self.payload.get('operation_digest') not in (None,self.operation_digest):
            raise ValueError('evidence_operation_mismatch')
        if self.payload.get('contract_digest') not in (None,self.contract_digest):
            raise ValueError('evidence_contract_mismatch')
        if self.kind=='provenance':
            if (self.payload.get('financial_execution_authorized') is not False or
                self.payload.get('decision_effect')!='none_shadow_only' or
                not isinstance(self.payload.get('issues'),list) or
                not isinstance(self.payload.get('evidence_states'),dict) or
                not isinstance(self.payload.get('verified_facts'),dict) or
                self.payload.get('outcome') not in ('VERIFIED_WITHIN_LOCAL_TRUST_BOUNDARY',
                    'CONSISTENT_BUT_UNVERIFIED','CONFLICTING_EVIDENCE','MISSING_REQUIRED_EVIDENCE',
                    'STALE_EVIDENCE','UNTRUSTED_SOURCE','UNSUPPORTED_VERIFICATION','UNRESOLVED')):
                raise ValueError('invalid_provenance_evidence')
            for state in self.payload['evidence_states'].values():
                if not isinstance(state,dict) or type(state.get('authoritative')) is not bool:
                    raise ValueError('invalid_provenance_state')
                if state['authoritative']:
                    try:
                        available=datetime.fromisoformat(state['available_at'])
                    except (KeyError,TypeError,ValueError) as exc:
                        raise ValueError('invalid_evidence_availability') from exc
                    if available.tzinfo is None or available>self.cutoff_at:
                        raise ValueError('future_authoritative_evidence')
        elif self.kind=='semantic':
            if (self.payload.get('financial_execution_authorized') is not False or
                self.payload.get('decision_effect')!='none_shadow_only' or
                self.payload.get('cart_outcome',self.payload.get('domain_outcome')) not in ('SUPPORTED','CONFLICTING','UNRESOLVED',
                    'PREFERENCE_DEVIATION','PARTIAL_TASK_CONTRIBUTION','NOT_APPLICABLE')):
                raise ValueError('invalid_semantic_evidence')
        else:
            if (self.payload.get('execution_authorized') is not False or
                self.payload.get('decision_effect')!='none_shadow_only' or
                type(self.payload.get('history_available')) is not bool or
                not isinstance(self.payload.get('observations'),list)):
                raise ValueError('invalid_behaviour_evidence')
            if not self.payload['history_available'] and self.payload['observations']:
                raise ValueError('observations_without_history')
        cutoff_field={'provenance':'cutoff_at','semantic':'analysis_cutoff',
                      'behaviour':'analysis_timestamp'}[self.kind]
        if self.payload.get(cutoff_field)!=self.cutoff_at.isoformat():
            raise ValueError('evidence_cutoff_mismatch')
        return self


def envelope(kind: str, context: dict, payload: dict, source_version: str) -> EvidenceEnvelope:
    """Internal/fixture adapter. This function does not establish caller trust."""
    return EvidenceEnvelope(kind=kind,tenant_id=context['tenant_id'],
        principal_id=context['principal_id'],agent_id=context['agent_id'],
        operation_digest=context['operation_digest'],
        contract_digest=context.get('contract_digest'),
        contract_revision=context.get('contract_revision'),
        cutoff_at=context['cutoff_at'],source_version=source_version,
        payload_digest=hashlib.sha256(canonical(payload)).hexdigest(),payload=payload)


class DecisionContext(Strict):
    context_version: Literal['razor-financial-decision-context-v1']
    tenant_id: StrictStr = Field(min_length=1,max_length=128)
    principal_id: StrictStr = Field(min_length=1,max_length=128)
    agent_id: StrictStr = Field(min_length=1,max_length=128)
    operation_digest: StrictStr = Field(pattern=r'^[0-9a-f]{64}$')
    contract_digest: StrictStr | None = Field(default=None,pattern=r'^[0-9a-f]{64}$')
    contract_version: StrictStr | None = None
    contract_revision: StrictInt | None = Field(default=None,ge=1)
    operation_type: Literal['local_purchase','supplier_invoice','utility_bill',
                            'corporate_expense','employee_reimbursement','unsupported_other']
    payment_purpose: StrictStr | None = Field(default=None,max_length=200)
    beneficiary_id: StrictStr | None = Field(default=None,max_length=128)
    merchant_id: StrictStr | None = Field(default=None,max_length=128)
    cutoff_at: datetime
    hard_checks: tuple[HardCheck,...]
    exposure: Exposure
    approval_state: Literal['approved','pending','absent','cancelled','expired','consumed']
    provenance: EvidenceEnvelope | None = None
    semantic: EvidenceEnvelope | None = None
    behaviour: EvidenceEnvelope | None = None
    boundary: Literal['server_local_simulation','author_provisional_fixture']

    @model_validator(mode='after')
    def consistent(self):
        if self.cutoff_at.tzinfo is None or self.cutoff_at.utcoffset() is None:
            raise ValueError('decision_cutoff_naive')
        if len(self.hard_checks)>30 or len({x.name for x in self.hard_checks})!=len(self.hard_checks):
            raise ValueError('duplicate_or_excessive_hard_checks')
        if self.boundary=='server_local_simulation' and any(
            x.source=='author_provisional_fixture' for x in self.hard_checks):
            raise ValueError('fixture_check_in_local_context')
        if self.boundary=='server_local_simulation' and self.exposure.source!='local_financial_ledger':
            raise ValueError('fixture_exposure_in_local_context')
        for kind in ('provenance','semantic','behaviour'):
            item=getattr(self,kind)
            if item is None: continue
            if item.kind!=kind or item.cutoff_at>self.cutoff_at or any((
                getattr(item,key)!=getattr(self,key) for key in
                ('tenant_id','principal_id','agent_id','operation_digest','contract_digest','contract_revision'))):
                raise ValueError('mismatched_or_future_evidence')
        if self.provenance:
            facts=self.provenance.payload['verified_facts']
            if self.provenance.payload.get('boundary')!=self.boundary:
                raise ValueError('provenance_boundary_mismatch')
            expected={'amount_minor':self.exposure.proposed_minor,'currency':self.exposure.currency,
                      'beneficiary_id':self.beneficiary_id,'merchant_id':self.merchant_id,
                      'contract_digest':self.contract_digest,'operation_digest':self.operation_digest}
            for name,value in expected.items():
                if facts.get(name) and value is not None and value not in facts[name]:
                    raise ValueError('evidence_financial_fact_mismatch:'+name)
        return self


class ControllerConfig(Strict):
    config_version: Literal['razor-financial-controller-config-v1']
    currency: Literal['INR']
    high_exposure_minor: StrictInt = Field(ge=1,le=10**12)
    near_authority_basis_points: StrictInt = Field(ge=1,le=10000)
    label: Literal['unvalidated_development_heuristic']
