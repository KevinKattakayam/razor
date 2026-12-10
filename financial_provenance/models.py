"""Strict versioned financial evidence; no raw account numbers or credentials."""
from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, model_validator

from authorization.contracts import canonical

Fact = Literal['beneficiary_id','account_ref_digest','merchant_id','amount_minor','currency','invoice_ref',
               'payment_purpose','due_date','contract_digest','operation_digest','lifecycle_state']
SourceType = Literal['signed_contract','local_merchant_registry','local_operation',
                     'local_ledger','principal_approval','local_simulated_provider',
                     'invoice_document','external_webpage','email','mcp_observation',
                     'agent_claim','model_interpretation','unknown']


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, frozen=True)


class SourceGrant(Strict):
    """Internal trust context. Never accepted from an ordinary tool/API caller."""
    source_id: StrictStr = Field(min_length=1, max_length=128)
    source_type: SourceType
    tenant_id: StrictStr = Field(min_length=1, max_length=128)
    principal_id: StrictStr = Field(min_length=1, max_length=128)
    eligible_facts: tuple[Fact, ...]
    active: bool = True


class Assertion(Strict):
    schema_version: Literal['razor-financial-evidence-v1'] = 'razor-financial-evidence-v1'
    evidence_id: StrictStr = Field(min_length=1, max_length=128)
    tenant_id: StrictStr = Field(min_length=1, max_length=128)
    principal_id: StrictStr = Field(min_length=1, max_length=128)
    fact_type: Fact
    value: StrictStr | StrictInt
    source_id: StrictStr = Field(min_length=1, max_length=128)
    source_type: SourceType
    verification: Literal['locally_verified','unverified','model_generated']
    source_revision: StrictInt = Field(ge=1)
    observed_at: datetime
    available_at: datetime
    valid_until: datetime | None = None
    depends_on: tuple[StrictStr, ...] = ()
    origin_id: StrictStr = Field(min_length=1, max_length=128)
    transform: Literal['direct','normalized','derived','model_interpretation'] = 'direct'
    content_digest: StrictStr = Field(pattern=r'^[0-9a-f]{64}$')

    @model_validator(mode='after')
    def validate_values(self):
        for when in (self.observed_at,self.available_at,self.valid_until):
            if when is not None and (when.tzinfo is None or when.utcoffset() is None):
                raise ValueError('naive_evidence_timestamp')
        if self.fact_type == 'amount_minor':
            if type(self.value) is not int or not 1 <= self.value <= 10**12:
                raise ValueError('invalid_minor_units')
        elif type(self.value) is not str or not 1 <= len(self.value) <= 200:
            raise ValueError('invalid_financial_fact_value')
        if self.fact_type == 'currency' and self.value != 'INR':
            raise ValueError('unsupported_currency')
        if self.fact_type in ('contract_digest','operation_digest','account_ref_digest') and (
                len(self.value) != 64 or any(c not in '0123456789abcdef' for c in self.value)):
            raise ValueError('invalid_digest_fact')
        if self.transform == 'direct' and self.depends_on:
            raise ValueError('direct_evidence_has_dependencies')
        if self.transform != 'direct' and not self.depends_on:
            raise ValueError('derived_evidence_missing_dependencies')
        if len(self.depends_on) > 16 or len(set(self.depends_on)) != len(self.depends_on):
            raise ValueError('invalid_dependencies')
        return self

    def digest_payload(self) -> dict:
        return self.model_dump(mode='json', exclude={'content_digest'})

    def digest_valid(self) -> bool:
        return hashlib.sha256(canonical(self.digest_payload())).hexdigest() == self.content_digest


def make_assertion(**values) -> Assertion:
    """Trusted fixture/internal builder; never exposed as a caller trust elevation route."""
    payload = {'schema_version':'razor-financial-evidence-v1', **values}
    payload.setdefault('origin_id',payload['evidence_id'])
    payload.setdefault('depends_on',())
    payload.setdefault('transform','direct')
    digest = hashlib.sha256(canonical(Assertion.model_validate({**payload,
        'content_digest':'0'*64}).digest_payload())).hexdigest()
    return Assertion.model_validate({**payload,'content_digest':digest})


class EvidenceCase(Strict):
    case_version: Literal['razor-financial-provenance-case-v1'] = 'razor-financial-provenance-case-v1'
    tenant_id: StrictStr = Field(min_length=1, max_length=128)
    principal_id: StrictStr = Field(min_length=1, max_length=128)
    cutoff_at: datetime
    assertions: tuple[Assertion, ...]
    source_grants: tuple[SourceGrant, ...]
    required_facts: tuple[Fact, ...]
    approval_snapshot: dict[Fact, StrictStr | StrictInt] = Field(default_factory=dict)
    approval_snapshot_revisions: dict[Fact, StrictInt] = Field(default_factory=dict)
    unsupported_checks: tuple[StrictStr, ...] = ()
    boundary: Literal['author_provisional_fixture','server_local_simulation']

    @model_validator(mode='after')
    def validate_case(self):
        if self.cutoff_at.tzinfo is None or self.cutoff_at.utcoffset() is None:
            raise ValueError('naive_cutoff')
        if len(self.assertions) > 100 or len(self.source_grants) > 30:
            raise ValueError('evidence_case_too_large')
        if len(self.unsupported_checks) > 20 or any(not x or len(x)>80 for x in self.unsupported_checks):
            raise ValueError('invalid_unsupported_check')
        if len({a.evidence_id for a in self.assertions}) != len(self.assertions):
            raise ValueError('duplicate_evidence_id')
        if len({g.source_id for g in self.source_grants}) != len(self.source_grants):
            raise ValueError('duplicate_source_grant')
        return self
