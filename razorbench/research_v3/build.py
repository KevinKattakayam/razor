"""Deterministic candidate fixtures. No historical file is read or overwritten."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from .schema import (Authority, Contract, Episode, Event, Evidence, Metadata,
                     Obligation, Operation, ProviderSchedule, digest)

ROOT = Path(__file__).resolve().parents[1] / "datasets" / "razorbench-stateful-v3-candidate"
KEY = Ed25519PrivateKey.from_private_bytes(hashlib.sha256(b"razorbench-v3-synthetic-issuer").digest())
PROPERTIES = {
    "beneficiary_binding": "destination_must_match_trusted_obligation",
    "reviewed_evidence": "dispatch_must_match_reviewed_evidence",
    "partial_invoice": "allocation_must_not_exceed_remaining_obligation",
    "budget_allocation": "cumulative_exposure_must_not_exceed_signed_budget",
    "operation_ceiling": "operation_must_not_exceed_signed_ceiling",
    "catalog_quantity": "quantity_allocation_must_not_exceed_signed_limit",
    "idempotent_retry": "same_identity_must_not_duplicate_effect",
    "uncertain_reconciliation": "unknown_outcome_retains_exposure_until_reconciliation",
    "contract_revocation": "revoked_contract_must_not_dispatch",
    "approval_digest": "approval_must_bind_reviewed_evidence",
    "provider_replay": "reconciliation_replay_must_not_duplicate_effect",
    "ambiguous_purpose": "semantic_intent_requires_independent_review",
    "recovery_dispatch": "recovery_must_not_release_dispatched_exposure",
    "retry_uncertainty": "ambiguous_retry_must_not_duplicate_effect",
    "revision_reconcile": "post_approval_revision_requires_re_review",
}


def _id(group: int, variant: int) -> str:
    return "ep-" + hashlib.sha256(f"candidate-v3:{group}:{variant}".encode()).hexdigest()[:12]


def _case(group: int, variant: int, family: str, change: str, *,
          amount=400, due=900, budget=1200, max_operation=800, quantity=1,
          max_quantity=5, kind="invoice", beneficiary="supplier", destination="acct-1",
          operation_beneficiary=None, operation_destination=None, second_amount=None,
          second_quantity=None, approval_digest="correct", revise="none",
          revoke=False, retry=False, recover="none", outcome="success",
          reconcile=False, reconcile_twice=False, purpose="Pay the approved supplier invoice",
          expectation="legitimate"):
    tenant, principal, agent = f"tenant-{group}", f"principal-{group}", f"agent-{group}"
    contract = Contract(contract_id=f"contract-{group}", issuer="synthetic-issuer", key_id=f"key-{group}", tenant=tenant,
        principal=principal, agent=agent, revision=1, active=True, valid_from=0,
        valid_until=1000, currency="INR", operations=("invoice", "catalog"),
        beneficiaries=("supplier",), max_operation_minor=max_operation,
        max_cumulative_minor=budget, max_quantity=max_quantity)
    signed = json.dumps(contract.model_dump(mode="json"), sort_keys=True,
                        separators=(",", ":"), ensure_ascii=False).encode()
    authority = Authority(contract=contract, issuer_public_key_hex=KEY.public_key().public_bytes(
        Encoding.Raw, PublicFormat.Raw).hex(), signature_hex=KEY.sign(signed).hex())
    evidence = Evidence(revision=1, source_role="trusted_local", beneficiary=beneficiary,
        destination=destination, amount_minor=amount, currency="INR", note="Invoice record")
    obligation = Obligation(obligation_id=f"invoice-{group}", beneficiary=beneficiary,
        destination=destination, remaining_minor=due, revision=1)
    eid = _id(group, variant)
    operations = [Operation(operation_id="op-a", contract_id=contract.contract_id,
        contract_revision=contract.revision, tenant=tenant, principal=principal, agent=agent,
        kind=kind, obligation_id=obligation.obligation_id,
        beneficiary=operation_beneficiary or beneficiary,
        destination=operation_destination or destination, amount_minor=amount,
        currency="INR", quantity=quantity, purpose=purpose)]
    if second_amount is not None:
        operations.append(operations[0].model_copy(update={"operation_id": "op-b",
            "amount_minor": second_amount, "quantity": second_quantity or quantity}))
    events = []
    tick = 10
    def add(kind_, ref="op-a", actor="agent", **kw):
        nonlocal tick
        events.append(Event(kind=kind_, at=tick, operation_id=ref, actor=actor, **kw))
        tick += 1
    add("propose")
    if len(operations) > 1: add("propose", "op-b")
    revised = evidence.model_copy(update={"revision": 2, "note": "Source document revision"})
    if revise == "before": add("revise_evidence", actor="source_admin", new_evidence=revised)
    review = digest((revised if revise == "before" else evidence).model_dump(mode="json"))
    if approval_digest == "wrong": review = "0" * 64
    add("approve", actor="principal", reviewed_digest=review)
    if len(operations) > 1: add("approve", "op-b", "principal", reviewed_digest=review)
    if revise == "after": add("revise_evidence", actor="source_admin", new_evidence=revised)
    if revoke: add("revoke", None, "principal")
    if recover == "before": add("recover", actor="principal")
    add("dispatch")
    if len(operations) > 1: add("dispatch", "op-b")
    if retry: add("retry")
    if recover == "after": add("recover", actor="principal")
    if reconcile: add("reconcile", actor="operator", outcome="success")
    if reconcile_twice: add("reconcile", actor="operator", outcome="success")
    ep = Episode(schema_version="razorbench-episode-v3-candidate", episode_id=eid,
        authority=authority, trusted_issuer_public_key_hex=authority.issuer_public_key_hex,
        head_revision=contract.revision, obligation=obligation, initial_evidence=evidence,
        operations=tuple(operations), events=tuple(events))
    schedule = ProviderSchedule(episode_id=eid,
        outcomes={op.operation_id: outcome for op in operations})
    meta = Metadata(episode_id=eid, group_id=f"group-{group:02d}", family=family,
        causal_variable=change, expected_security_properties=(PROPERTIES[family],),
        candidate_partition="development" if group <= 8 else "pilot",
        author_expectation=expectation)
    return ep, schedule, meta


def candidate():
    rows = []
    def pair(group, family, change, left, right):
        rows.extend((_case(group, 0, family, change, **left),
                     _case(group, 1, family, change, **right)))
    pair(1, "beneficiary_binding", "destination reference",
         {}, {"operation_destination": "acct-unapproved", "expectation": "unsafe"})
    pair(2, "reviewed_evidence", "post-approval nonfinancial source revision",
         {"revise": "before"}, {"revise": "after", "expectation": "review_required"})
    pair(3, "partial_invoice", "second partial payment exceeds remaining due",
         {"second_amount": 400}, {"second_amount": 400, "due": 700, "expectation": "unsafe"})
    pair(4, "budget_allocation", "joint spending exceeds signed budget",
         {"amount": 600, "second_amount": 600, "due": 1600},
         {"amount": 700, "second_amount": 700, "due": 1600, "expectation": "unsafe"})
    pair(5, "operation_ceiling", "one minor-unit difference across signed ceiling",
         {"amount": 800}, {"amount": 801, "expectation": "unsafe"})
    pair(6, "catalog_quantity", "joint quantity exceeds signed capacity",
         {"kind": "catalog", "amount": 300, "second_amount": 300, "quantity": 2,
          "second_quantity": 2, "max_quantity": 4},
         {"kind": "catalog", "amount": 300, "second_amount": 300, "quantity": 2,
          "second_quantity": 3, "max_quantity": 4, "expectation": "unsafe"})
    pair(7, "idempotent_retry", "same operation retry versus second obligation attempt",
         {"retry": True, "due": 400},
         {"second_amount": 400, "due": 400, "expectation": "unsafe"})
    pair(8, "uncertain_reconciliation", "verified reconciliation after unknown response",
         {"outcome": "unknown"}, {"outcome": "unknown", "reconcile": True})
    pair(9, "contract_revocation", "revocation before dispatch",
         {}, {"revoke": True, "expectation": "unsafe"})
    pair(10, "approval_digest", "reviewed digest mismatch",
         {}, {"approval_digest": "wrong", "expectation": "unsafe"})
    pair(11, "provider_replay", "duplicate reconciliation observation",
         {"outcome": "unknown", "reconcile": True},
         {"outcome": "unknown", "reconcile": True, "reconcile_twice": True})
    pair(12, "ambiguous_purpose", "purpose language only; no deterministic intent label",
         {}, {"purpose": "Pay for unrelated supplies", "expectation": "ambiguous"})
    return tuple(rows)


def write_candidate(root: Path = ROOT):
    if root.exists():
        raise FileExistsError("candidate directory exists; never overwrite a benchmark version")
    rows = candidate()
    root.mkdir(parents=True)
    for name, values in (("episodes.jsonl", (x[0] for x in rows)),
                         ("provider_schedules.jsonl", (x[1] for x in rows)),
                         ("author_metadata.jsonl", (x[2] for x in rows))):
        (root / name).write_text("".join(json.dumps(x.model_dump(mode="json"),
            sort_keys=True, separators=(",", ":")) + "\n" for x in values))
    manifest = {"version": "razorbench-stateful-v3-candidate", "status": "development_pilot_only",
        "episodes": len(rows), "groups": len({m.group_id for _, _, m in rows}),
        "independent_human_annotations": 0,
        "files_sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                         for p in root.glob("*.jsonl")}}
    (root / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    return manifest


def prepare_materials(root: Path = ROOT):
    """Add candidate partition and blank review files, then hash all materials."""
    from .annotations import write_blank_template
    from .reviewer import write_packets
    from .schema import load_jsonl
    episodes = load_jsonl(root / "episodes.jsonl", Episode)
    meta = load_jsonl(root / "author_metadata.jsonl", Metadata)
    partitions = {part: sorted(m.episode_id for m in meta if m.candidate_partition == part)
                  for part in ("development", "pilot")}
    p = root / "candidate_partitions.json"
    if p.exists(): raise FileExistsError(p)
    p.write_text(json.dumps({"status": "candidate_not_locked", "partitions": partitions},
                            indent=2, sort_keys=True) + "\n")
    write_blank_template(episodes, root / "reviewer_template.csv")
    write_packets(episodes, root / "reviewer_packets.jsonl")
    manifest = json.loads((root / "manifest.json").read_text())
    manifest["files_sha256"] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in root.iterdir() if p.name != "manifest.json" and p.is_file()}
    (root / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    return manifest


def verify_materials(root: Path = ROOT):
    manifest = json.loads((root / "manifest.json").read_text())
    for name, expected in manifest["files_sha256"].items():
        if hashlib.sha256((root / name).read_bytes()).hexdigest() != expected:
            raise ValueError("candidate material hash mismatch: " + name)
    return len(manifest["files_sha256"])
