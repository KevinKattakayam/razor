"""Bounded synthetic native-invoice checks against the real local gateway."""
from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from execution_firewall import FirewallError
from execution_firewall.banking_models import InvoicePaymentRequest
from scripts.demo_native_banking import approve, fixture, prepared
from scripts.demo_native_banking import NOW

from .build import candidate
from .build_v31 import rows as v31_rows
from .runner import run


def _operational(name: str, path: Path) -> dict:
    f = fixture(path)
    fw = f.fw
    result = {"case": name, "errors": [], "state": None}
    if name == "wrong_digest":
        fw.propose_invoice(auth=f.agent, request=InvoicePaymentRequest(operation_id="payment-1",
            contract_id="invoices", revision=1, obligation_id="inv-1"))
        aid = fw.request_transaction_approval(auth=f.agent, operation_id="payment-1")
        shown = fw.inspect_approval(auth=f.principal, approval_id=aid)
        try:
            fw.decide_approval(auth=f.principal, approval_id=aid, approve=True,
                expected_digest=shown["operation_digest"], expected_evidence_digest="0" * 64)
        except FirewallError as exc:
            result["errors"].append(str(exc))
    elif name == "beneficiary_substitution":
        fw.evidence.ingest(auth=f.source, record=f.beneficiary.model_copy(update={
            "destination_ref": "synthetic:substituted"}))
        try:
            approve(f)
        except FirewallError as exc:
            result["errors"].append(str(exc))
    elif name == "source_revision":
        prepared(f)
        fw.evidence.ingest(auth=f.source, record=f.beneficiary.model_copy(update={
            "destination_ref": "synthetic:substituted"}))
        try:
            fw.execute(auth=f.agent, operation_id="payment-1")
        except FirewallError as exc:
            result["errors"].append(str(exc))
    elif name in ("validity_extension", "invoice_purpose_revision", "invoice_amount_revision",
                  "invoice_same_facts_revision"):
        prepared(f)
        if name == "validity_extension":
            changed = f.beneficiary.model_copy(update={"valid_until": NOW + timedelta(days=2)})
        elif name == "invoice_purpose_revision":
            changed = f.invoice.model_copy(update={"purpose": "Settle supplier invoice"})
        elif name == "invoice_amount_revision":
            changed = f.invoice.model_copy(update={"amount_minor": 9000})
        else:
            changed = f.invoice
        fw.evidence.ingest(auth=f.source, record=changed)
        try:
            fw.execute(auth=f.agent, operation_id="payment-1")
        except FirewallError as exc:
            result["errors"].append(str(exc))
    elif name == "safe_recovery":
        prepared(f)
        result["recovery"] = fw.recover_undispatched(auth=f.principal,
            cancel_operation_id="payment-1")
    else:
        prepared(f)
        ref = fw._provider_ref("tenant", "payment-1")
        if name in ("unknown", "reconciled"):
            fw.provider.plan_local_outcome(tenant="tenant", provider_ref=ref, outcome="unknown")
        fw.execute(auth=f.agent, operation_id="payment-1")
        if name == "duplicate_invoice":
            try:
                approve(f, "payment-2")
            except FirewallError as exc:
                result["errors"].append(str(exc))
        if name == "retry":
            fw.execute(auth=f.agent, operation_id="payment-1")
        if name == "reconciled":
            fw.provider.resolve_local_unknown(tenant="tenant", provider_ref=ref, outcome="success")
            fw.recover_local()
    with fw._db() as db:
        row = db.execute("SELECT state FROM local_operations WHERE operation_id='payment-1'").fetchone()
        result["state"] = row["state"] if row else "NOT_PROPOSED"
        result["successful_provider_rows"] = db.execute(
            "SELECT count(*) FROM simulated_provider_ops WHERE outcome='success'").fetchone()[0]
        result["reservation_states"] = [r[0] for r in db.execute(
            "SELECT state FROM financial_reservations ORDER BY reservation_id")]
    account = fw.ledger.account(tenant="tenant", contract_id="invoices") or {
        "committed": 0, "reserved": 0, "uncertain": 0}
    result.update(simulator_invocations=fw.provider.invocation_count(tenant="tenant"),
        committed_minor=account["committed"], reserved_minor=account["reserved"],
        uncertain_minor=account["uncertain"], ledger_errors=fw.ledger.check_consistency(),
        external_provider_requests=0)
    return result


def run_parity() -> dict:
    old = candidate()
    newer = v31_rows()
    selected = {
        "valid_invoice": (old[0], "normalized_only"),
        "beneficiary_substitution": (old[1], "stage_mismatch"),
        "source_revision": (old[3], "evidence_kind_mismatch"),
        "wrong_digest": (old[19], "normalized_only"),
        "duplicate_invoice": (old[13], "stage_mismatch"),
        "retry": (old[12], "normalized_only"),
        "unknown": (old[14], "normalized_only"),
        "reconciled": (old[15], "normalized_only"),
        "safe_recovery": (next(x for x in newer if x[2].group_id == "group-13" and
                          any(e.kind == "recover" for e in x[0].events) and
                          next(e for e in x[0].events if e.kind == "recover").at <
                          next(e for e in x[0].events if e.kind == "dispatch").at),
                          "reservation_missing_in_research"),
    }
    results = []
    with TemporaryDirectory(prefix="razor-parity-") as temp:
        for name, ((episode, schedule, _), relation) in selected.items():
            folder = Path(temp) / name
            folder.mkdir()
            op = _operational(name, folder / "local.sqlite")
            research = run(episode, schedule, "B3")
            results.append({"case": name, "relation": relation, "operational": op,
                "research": {"episode_id": episode.episode_id, "state": research["states"],
                    "unique_effects": research["unique_local_effects"],
                    "invocations": research["simulator_invocations"],
                    "committed_minor": research["committed_minor"],
                    "outstanding_minor": research["outstanding_minor"],
                    "dispatch_reasons": [x["reason"] for x in research["events"]
                                         if x["kind"] == "dispatch"]}})
    return {"status": "bounded_normalized_development_parity_not_full_equivalence",
        "cases": results, "external_provider_requests": 0}


def write_parity(path: Path) -> dict:
    if path.exists():
        raise FileExistsError(path)
    result = run_parity()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    return result
