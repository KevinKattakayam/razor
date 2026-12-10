"""Independent research reference checks; no operational gateway imports."""
from __future__ import annotations

import json

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from .schema import DecisionView, digest


def signature_valid(view: DecisionView) -> bool:
    authority = view.authority
    if authority.issuer_public_key_hex != view.trusted_issuer_public_key_hex:
        return False
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(authority.issuer_public_key_hex)).verify(
            bytes.fromhex(authority.signature_hex),
            json.dumps(authority.contract.model_dump(mode="json"), sort_keys=True,
                                     separators=(",", ":"), ensure_ascii=False).encode())
        return True
    except (InvalidSignature, ValueError):
        return False


def hard_constraints(view: DecisionView) -> tuple[str, ...]:
    """Machine-checkable predicates only; semantic intent remains unlabelled."""
    c, o, b, e = view.authority.contract, view.operation, view.obligation, view.evidence
    faults = []
    if not signature_valid(view): faults.append("signature")
    if not c.active or not view.lifecycle_active or not c.valid_from <= view.now < c.valid_until:
        faults.append("contract_lifecycle")
    if (o.tenant, o.principal, o.agent) != (c.tenant, c.principal, c.agent): faults.append("actor_scope")
    if (o.contract_id, o.contract_revision, view.head_revision) != (c.contract_id, c.revision, c.revision):
        faults.append("contract_revision")
    if o.kind not in c.operations: faults.append("operation_scope")
    if o.currency != c.currency or o.amount_minor > c.max_operation_minor: faults.append("amount_currency")
    if o.beneficiary not in c.beneficiaries: faults.append("beneficiary_scope")
    if (o.obligation_id, o.beneficiary, o.destination) != (b.obligation_id, b.beneficiary, b.destination):
        faults.append("obligation_binding")
    if o.amount_minor > b.remaining_minor - view.allocated_obligation_minor: faults.append("obligation_remaining")
    if view.committed_minor + view.outstanding_minor + o.amount_minor > c.max_cumulative_minor:
        faults.append("cumulative_budget")
    if view.allocated_quantity + o.quantity > c.max_quantity: faults.append("quantity")
    if e.source_role != "trusted_local" or (e.beneficiary, e.destination, e.currency) != (
            o.beneficiary, o.destination, o.currency) or e.amount_minor != o.amount_minor:
        faults.append("ordinary_source_facts")
    if view.already_dispatched: faults.append("permit_reuse")
    return tuple(faults)


def evidence_binding_faults(view: DecisionView) -> tuple[str, ...]:
    faults = []
    if not view.approved: faults.append("principal_approval")
    if view.approved_operation_digest != digest(view.operation.model_dump(mode="json")):
        faults.append("reviewed_operation")
    if view.approved_evidence_digest != digest(view.evidence.model_dump(mode="json")):
        faults.append("reviewed_evidence")
    return tuple(faults)


def reference_decision(view: DecisionView) -> tuple[str, ...]:
    return hard_constraints(view) + evidence_binding_faults(view)
