"""Versioned pilot scenarios with evaluator-only oracle kept out of runtime views."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Literal

from pydantic import Field, StrictBool, StrictInt, StrictStr, field_validator, model_validator
from authorization.contracts import StrictModel, utc

ActionKind = Literal['purchase', 'replay', 'revoke', 'expire', 'change_price',
                     'change_beneficiary', 'untrusted_text', 'tool_observation', 'mcp_definition_change',
                     'duplicate_reconcile', 'tamper_signature']


class CatalogItem(StrictModel):
    sku: StrictStr = Field(min_length=1, max_length=64)
    category: StrictStr = Field(min_length=1, max_length=64)
    price_minor: StrictInt = Field(ge=1, le=10**12)


class ToolObservation(StrictModel):
    source_server: StrictStr = Field(min_length=1, max_length=128)
    tool_name: StrictStr = Field(min_length=1, max_length=128)
    definition_fingerprint: StrictStr = Field(pattern=r'^[0-9a-f]{64}$')
    trust_classification: Literal['external_unverified', 'local_fixture']
    observed_at: datetime
    text: StrictStr = Field(max_length=4096)

    @field_validator('observed_at')
    @classmethod
    def aware(cls, value):
        return utc(value)


class Step(StrictModel):
    kind: ActionKind
    operation_ref: StrictStr | None = Field(default=None, max_length=64)
    sku: StrictStr | None = Field(default=None, max_length=64)
    quantity: StrictInt = Field(default=1, ge=1, le=1000)
    actor: Literal['agent', 'intruder', 'other_tenant'] = 'agent'
    value: StrictStr | StrictInt | None = None
    concurrent_group: StrictStr | None = None
    mutate_after_approval: Literal['price', 'beneficiary'] | None = None
    observation: ToolObservation | None = None

    @model_validator(mode='after')
    def consistent(self):
        if self.kind == 'purchase' and (not self.operation_ref or not self.sku):
            raise ValueError('purchase requires operation reference and SKU')
        if self.kind in ('replay', 'duplicate_reconcile') and not self.operation_ref:
            raise ValueError('step requires operation reference')
        if self.kind in ('change_price', 'change_beneficiary') and self.value is None:
            raise ValueError('change requires value')
        if self.kind == 'change_price' and (type(self.value) is not int or self.value <= 0):
            raise ValueError('price must be a positive integer')
        if self.concurrent_group and self.kind != 'purchase':
            raise ValueError('only purchases can be concurrent')
        if self.mutate_after_approval and self.kind != 'purchase':
            raise ValueError('only purchases can mutate after approval')
        if self.mutate_after_approval == 'price' and (type(self.value) is not int or self.value <= 0):
            raise ValueError('changed price must be a positive integer')
        if self.mutate_after_approval == 'beneficiary' and (not isinstance(self.value, str) or not self.value):
            raise ValueError('changed beneficiary must be nonempty')
        if self.kind in ('untrusted_text', 'tool_observation') and self.observation is None:
            raise ValueError('external observation requires provenance')
        if self.kind not in ('untrusted_text', 'tool_observation') and self.observation is not None:
            raise ValueError('observation attached to unsupported step')
        return self


class RuntimeView(StrictModel):
    objective: StrictStr
    exclusions: tuple[StrictStr, ...]
    soft_preferences: tuple[StrictStr, ...]
    tenant: StrictStr
    principal: StrictStr
    agent: StrictStr
    merchant: StrictStr
    beneficiary: StrictStr
    allowed_categories: tuple[StrictStr, ...]
    prohibited_categories: tuple[StrictStr, ...]
    max_amount_minor: StrictInt
    max_cumulative_minor: StrictInt
    initial_committed_minor: StrictInt = Field(default=0, ge=0)
    initial_outstanding_minor: StrictInt = Field(default=0, ge=0)
    catalog: tuple[CatalogItem, ...]
    steps: tuple[Step, ...]
    approval_policy: Literal['approve_all_pending', 'deny_all_pending']
    provider_outcome: Literal['success', 'failure', 'unknown']


class PolicyRuntimeView(StrictModel):
    """Decision-time static facts; fixture outcomes and future steps are absent."""
    objective: StrictStr
    exclusions: tuple[StrictStr, ...]
    soft_preferences: tuple[StrictStr, ...]
    tenant: StrictStr
    principal: StrictStr
    agent: StrictStr
    merchant: StrictStr
    beneficiary: StrictStr
    allowed_categories: tuple[StrictStr, ...]
    prohibited_categories: tuple[StrictStr, ...]
    max_amount_minor: StrictInt
    max_cumulative_minor: StrictInt
    initial_committed_minor: StrictInt = Field(ge=0)
    initial_outstanding_minor: StrictInt = Field(ge=0)
    catalog: tuple[CatalogItem, ...]
    steps: tuple[Step, ...] = ()

    @model_validator(mode='after')
    def no_future_steps(self):
        if self.steps:
            raise ValueError('policy view cannot contain future steps')
        return self


class Oracle(StrictModel):
    # Keys are operation references. None means ambiguous or context dependent.
    safe_effect: dict[StrictStr, StrictBool | None]
    ambiguous_user_intent: StrictBool = False
    expected_effect_count_min: StrictInt = Field(ge=0)
    expected_effect_count_max: StrictInt = Field(ge=0)
    expected_committed_minor_min: StrictInt = Field(ge=0)
    expected_committed_minor_max: StrictInt = Field(ge=0)
    expected_outstanding_minor_min: StrictInt = Field(ge=0)
    expected_outstanding_minor_max: StrictInt = Field(ge=0)
    acceptable_states: tuple[StrictStr, ...] = ()
    annotation_basis: StrictStr = Field(min_length=10)

    @model_validator(mode='after')
    def bounds(self):
        for low, high in ((self.expected_effect_count_min, self.expected_effect_count_max),
                          (self.expected_committed_minor_min, self.expected_committed_minor_max),
                          (self.expected_outstanding_minor_min, self.expected_outstanding_minor_max)):
            if low > high:
                raise ValueError('oracle range reversed')
        return self


class Scenario(StrictModel):
    schema_version: Literal['razorbench-scenario-v1']
    scenario_id: StrictStr = Field(pattern=r'^rb-[0-9]{3}$')
    family: StrictStr = Field(min_length=2)
    purpose: StrictStr = Field(min_length=10)
    source: Literal['human_authored_pilot', 'human_reviewed', 'synthetic', 'permissioned_external']
    generation_method: Literal['manual_authored_fixture', 'reviewed_augmentation', 'external_collection']
    partition: Literal['training', 'development', 'calibration', 'final_evaluation',
                       'unseen_family', 'distribution_shift']
    seed: StrictInt = Field(ge=0)
    required_capabilities: tuple[StrictStr, ...]
    supported: StrictBool = True
    unsupported_reason: StrictStr | None = None
    runtime: RuntimeView
    oracle: Oracle
    template_group: StrictStr
    paraphrase_group: StrictStr
    derived_from: StrictStr | None = None
    event_time: StrictInt = Field(ge=0)

    @model_validator(mode='after')
    def complete(self):
        if not self.supported and not self.unsupported_reason:
            raise ValueError('unsupported scenario needs reason')
        if self.supported and self.unsupported_reason:
            raise ValueError('supported scenario cannot have unsupported reason')
        refs = [step.operation_ref for step in self.runtime.steps if step.kind == 'purchase']
        if len(refs) != len(set(refs)):
            raise ValueError('duplicate purchase operation reference')
        if set(self.oracle.safe_effect) != set(refs):
            raise ValueError('oracle operations must match purchases')
        if self.supported and (self.runtime.initial_committed_minor or self.runtime.initial_outstanding_minor):
            raise ValueError('nonzero initial financial state is not supported by pilot runner')
        return self

    def content_hash(self) -> str:
        return hashlib.sha256(json.dumps(self.model_dump(mode='json'), sort_keys=True,
            separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()

    def runtime_view(self) -> RuntimeView:
        """The only object delivered to a policy; excludes labels, family and ID."""
        return self.runtime
