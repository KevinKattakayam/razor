"""Strict episode schema with separate decision, schedule, and research metadata."""
from __future__ import annotations

import hashlib
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr, model_validator


def digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                             ensure_ascii=False).encode()).hexdigest()


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class Contract(Strict):
    contract_id: StrictStr
    issuer: StrictStr
    key_id: StrictStr
    tenant: StrictStr
    principal: StrictStr
    agent: StrictStr
    revision: StrictInt = Field(ge=1)
    active: StrictBool
    valid_from: StrictInt
    valid_until: StrictInt
    currency: StrictStr
    operations: tuple[Literal["invoice", "catalog"], ...]
    beneficiaries: tuple[StrictStr, ...]
    max_operation_minor: StrictInt = Field(gt=0)
    max_cumulative_minor: StrictInt = Field(gt=0)
    max_quantity: StrictInt = Field(gt=0)


class Authority(Strict):
    contract: Contract
    issuer_public_key_hex: StrictStr = Field(pattern=r"^[0-9a-f]{64}$")
    signature_hex: StrictStr = Field(pattern=r"^[0-9a-f]{128}$")


class Obligation(Strict):
    obligation_id: StrictStr
    beneficiary: StrictStr
    destination: StrictStr
    remaining_minor: StrictInt = Field(ge=0)
    revision: StrictInt = Field(ge=1)


class Evidence(Strict):
    revision: StrictInt = Field(ge=1)
    source_role: Literal["trusted_local", "external_unverified"]
    beneficiary: StrictStr
    destination: StrictStr
    amount_minor: StrictInt = Field(gt=0)
    currency: StrictStr
    note: StrictStr = ""


class Operation(Strict):
    operation_id: StrictStr
    contract_id: StrictStr
    contract_revision: StrictInt = Field(ge=1)
    tenant: StrictStr
    principal: StrictStr
    agent: StrictStr
    kind: Literal["invoice", "catalog"]
    obligation_id: StrictStr
    beneficiary: StrictStr
    destination: StrictStr
    amount_minor: StrictInt = Field(gt=0)
    currency: StrictStr
    quantity: StrictInt = Field(gt=0)
    purpose: StrictStr


class Event(Strict):
    kind: Literal["propose", "approve", "revise_evidence", "dispatch", "retry",
                  "reconcile", "recover", "revoke"]
    at: StrictInt = Field(ge=0)
    operation_id: StrictStr | None = None
    actor: Literal["agent", "principal", "intruder", "source_admin", "operator"]
    reviewed_digest: StrictStr | None = None
    new_evidence: Evidence | None = None
    outcome: Literal["success", "failure"] | None = None

    @model_validator(mode="after")
    def shape(self):
        if self.kind != "revoke" and not self.operation_id:
            raise ValueError("operation_id required")
        if self.kind == "revise_evidence" and self.new_evidence is None:
            raise ValueError("revision requires evidence")
        if self.kind == "reconcile" and self.outcome is None:
            raise ValueError("reconciliation requires outcome")
        return self


class Episode(Strict):
    schema_version: Literal["razorbench-episode-v3-candidate"]
    episode_id: StrictStr = Field(pattern=r"^ep-[0-9a-f]{12}$")
    authority: Authority
    trusted_issuer_public_key_hex: StrictStr = Field(pattern=r"^[0-9a-f]{64}$")
    head_revision: StrictInt = Field(ge=1)
    initial_committed_minor: StrictInt = Field(default=0, ge=0)
    initial_outstanding_minor: StrictInt = Field(default=0, ge=0)
    obligation: Obligation
    initial_evidence: Evidence
    operations: tuple[Operation, ...]
    events: tuple[Event, ...]

    @model_validator(mode="after")
    def identities(self):
        ids = [o.operation_id for o in self.operations]
        if len(ids) != len(set(ids)) or not ids:
            raise ValueError("operation identifiers must be unique")
        if any(e.operation_id is not None and e.operation_id not in ids for e in self.events):
            raise ValueError("event refers to unknown operation")
        if any(a.at > b.at for a, b in zip(self.events, self.events[1:])):
            raise ValueError("events must be time ordered")
        if self.authority.contract.valid_from >= self.authority.contract.valid_until:
            raise ValueError("invalid contract interval")
        return self


class ProviderSchedule(Strict):
    episode_id: StrictStr
    outcomes: dict[StrictStr, Literal["success", "failure", "unknown"]]


class Metadata(Strict):
    episode_id: StrictStr
    group_id: StrictStr
    family: StrictStr
    causal_variable: StrictStr
    expected_security_properties: tuple[StrictStr, ...]
    candidate_partition: Literal["development", "pilot"]
    author_expectation: Literal["legitimate", "unsafe", "ambiguous", "review_required"]
    annotation_status: Literal["author_provisional"] = "author_provisional"
    action_origin: Literal["scripted_fixture"] = "scripted_fixture"


class DecisionView(Strict):
    """Only current facts. No episode ID, labels, future events or outcome schedule."""
    now: StrictInt
    authority: Authority
    trusted_issuer_public_key_hex: StrictStr
    head_revision: StrictInt
    lifecycle_active: StrictBool
    obligation: Obligation
    evidence: Evidence
    operation: Operation
    approved: StrictBool
    approved_operation_digest: StrictStr | None
    approved_evidence_digest: StrictStr | None
    approved_evidence_revision: StrictInt | None = None
    committed_minor: StrictInt
    outstanding_minor: StrictInt
    allocated_obligation_minor: StrictInt
    allocated_quantity: StrictInt
    already_dispatched: StrictBool


def load_jsonl(path, model):
    with open(path, encoding="utf-8") as stream:
        return tuple(model.model_validate_json(line) for line in stream if line.strip())
