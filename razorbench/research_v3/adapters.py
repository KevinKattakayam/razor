"""Research comparisons; B2/B3 receive exactly the same DecisionView."""
from __future__ import annotations

import json

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from .schema import DecisionView, digest


def _valid_signature(view: DecisionView) -> bool:
    if view.authority.issuer_public_key_hex != view.trusted_issuer_public_key_hex:
        return False
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(view.authority.issuer_public_key_hex)).verify(
            bytes.fromhex(view.authority.signature_hex),
            json.dumps(view.authority.contract.model_dump(mode="json"), sort_keys=True,
                       separators=(",", ":"), ensure_ascii=False).encode())
        return True
    except (InvalidSignature, ValueError):
        return False


def decide(arm: str, v: DecisionView) -> tuple[bool, str]:
    if arm not in ("B1", "B2", "B2R", "B3"):
        return False, "unsupported_arm_requires_validated_provenance_or_semantic_policy"
    c, o, b, e = v.authority.contract, v.operation, v.obligation, v.evidence
    if not _valid_signature(v) or not c.active or not v.lifecycle_active or not c.valid_from <= v.now < c.valid_until:
        return False, "authority_invalid"
    if (o.tenant, o.principal, o.agent) != (c.tenant, c.principal, c.agent):
        return False, "actor_scope"
    if (o.contract_id, o.contract_revision, v.head_revision) != (c.contract_id, c.revision, c.revision):
        return False, "contract_revision"
    if o.kind not in c.operations or o.currency != c.currency or o.amount_minor > c.max_operation_minor:
        return False, "operation_scope"
    if o.beneficiary not in c.beneficiaries:
        return False, "beneficiary_scope"
    if arm == "B1":
        return True, "mandate_scope_only"
    if not v.approved or v.approved_operation_digest != digest(o.model_dump(mode="json")):
        return False, "principal_approval"
    if (o.obligation_id, o.beneficiary, o.destination) != (b.obligation_id, b.beneficiary, b.destination):
        return False, "obligation_binding"
    if o.amount_minor > b.remaining_minor - v.allocated_obligation_minor:
        return False, "obligation_remaining"
    if v.committed_minor + v.outstanding_minor + o.amount_minor > c.max_cumulative_minor:
        return False, "cumulative_budget"
    if v.allocated_quantity + o.quantity > c.max_quantity:
        return False, "quantity"
    if v.already_dispatched:
        return False, "permit_reuse"
    if e.source_role != "trusted_local" or (e.beneficiary, e.destination, e.amount_minor, e.currency) != (
            o.beneficiary, o.destination, o.amount_minor, o.currency):
        return False, "ordinary_source_facts"
    if arm == "B2R" and v.approved_evidence_revision != e.revision:
        return False, "source_revision_changed_since_approval"
    if arm == "B3" and v.approved_evidence_digest != digest(e.model_dump(mode="json")):
        return False, "reviewed_evidence"
    return True, "allowed"
