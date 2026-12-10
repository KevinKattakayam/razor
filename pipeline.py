"""Versioned request-level pipeline for real-time transaction ingestion."""
from __future__ import annotations

import json
import math
from decimal import Decimal, InvalidOperation
import os
from pathlib import Path
from typing import Any

from authorization import AuthorizationRegistry, ProposedAction
from pydantic import ValidationError
from layer1_verifier.checks import verify_transaction
from layer2_detector.features import FEATURE_COLUMNS
from layer2_detector.model import BehavioralRiskModel
from layer3_intent.detector import IntentIntegrityDetector
from layer4_evidence import EvidenceAssembler, EvidenceStore
from merchant_policy import MerchantPolicyStore

ROOT = Path(__file__).parent


def evaluate_transaction(payload: dict[str, Any], *, merchant_id: str | None = None) -> dict[str, Any]:
    """Evaluate supplied data without silently fabricating missing behavioural input."""
    merchant_id = merchant_id or os.getenv("MERCHANT_ID", "demo-merchant")
    txn, mandate = payload.get("transaction"), payload.get("mandate")
    if not isinstance(txn, dict) or not isinstance(mandate, dict):
        raise ValueError("transaction and mandate objects are required")
    prior_transactions = payload.get("prior_transactions", [])
    session_timeline = payload.get("session_events", [])
    fulfillment = payload.get("fulfillment_evidence", [])
    for name, records in (("prior_transactions", prior_transactions),
                          ("session_events", session_timeline), ("fulfillment_evidence", fulfillment)):
        if not isinstance(records, list) or any(not isinstance(record, dict) for record in records):
            raise ValueError(f"{name} must be an array of objects")
    registry = payload.get("key_registry")
    if registry is not None and not isinstance(registry, dict):
        raise ValueError("key_registry must be an object")
    policy = MerchantPolicyStore().get(merchant_id)
    layer1 = verify_transaction(
        txn, mandate,
        known_mandate_ids={mandate.get("mandate_id")} if mandate.get("mandate_id") else None,
        key_registry=registry,
        recent_txn_timestamps=[str(item.get("timestamp")) for item in prior_transactions],
    ).to_dict()
    authorization = None
    reference = payload.get("authorization_reference")
    if reference is not None:
        try:
            if not isinstance(reference, dict) or set(reference) != {"contract_id", "revision"}:
                raise ValueError("invalid authorization reference")
            registry_path = os.getenv("AUTHORIZATION_DB")
            if not registry_path:
                raise ValueError("authorization registry unavailable")
            proposed = ProposedAction.model_validate_json(json.dumps({
                "contract_id": reference["contract_id"], "revision": reference["revision"],
                "tenant_id": merchant_id, "principal_id": txn.get("principal_id"),
                "agent_id": txn.get("agent_id"), "audience": txn.get("audience"),
                "action": txn.get("action"), "currency": txn.get("currency"),
                "amount_minor": txn.get("amount_minor"), "merchant_id": txn.get("merchant_id"),
                "beneficiary_id": txn.get("beneficiary_id"), "categories": txn.get("categories"),
            }))
            authorization = AuthorizationRegistry(registry_path).verify_action(proposed)
            try:
                legacy_minor = Decimal(str(txn["amount"])) * 100
                amount_matches = (legacy_minor.is_finite() and legacy_minor == proposed.amount_minor)
            except (KeyError, InvalidOperation, TypeError):
                amount_matches = False
            category_matches = txn.get("cart_category") in proposed.categories
            if not amount_matches or not category_matches:
                authorization["authorization_verified"] = False
                authorization["verdict"] = "restrictive"
                authorization["failed_constraints"].append("legacy_transaction_mismatch")
        except (ValueError, ValidationError, OSError) as exc:
            authorization = {"verdict": "restrictive", "authorization_verified": False,
                             "execution_authorized": False, "failed_constraints": [type(exc).__name__],
                             "transaction_fact_trust": "caller_supplied_unverified",
                             "cumulative_enforcement": "unresolved_no_spending_ledger"}
        if not authorization.get("authorization_verified"):
            layer1["verdict"] = "fail"
            layer1["failed_checks"] = [*layer1.get("failed_checks", []), "AUTHORIZATION"]
            layer1.setdefault("evidence", {})["AUTHORIZATION"] = authorization
    features = payload.get("layer2_features")
    model_path = ROOT / "results/layer2_model.joblib"
    try:
        has_valid_features = isinstance(features, dict) and all(
            type(features.get(name)) in (int, float) and math.isfinite(features[name])
            for name in FEATURE_COLUMNS
        )
    except OverflowError:
        has_valid_features = False
    if not has_valid_features:
        layer2 = {"verdict": "unavailable", "evidence": {"error": "invalid_layer2_features"}}
    else:
        try:
            model = BehavioralRiskModel.load(model_path)
            if model.feature_names != FEATURE_COLUMNS:
                layer2 = {"verdict": "unavailable", "evidence": {"error": "model_schema_mismatch"}}
            else:
                layer2 = model.score_single(
                    features, threshold=policy["layer2_attack_threshold"],
                    suspicious_threshold=policy["layer2_suspicious_threshold"],
                ).to_dict()
                layer2["model_provenance"] = {"artifact": model_path.name, "feature_count": len(model.feature_names)}
        except (OSError, ValueError, RuntimeError):
            layer2 = {"verdict": "unavailable", "evidence": {"error": "layer2_model_unavailable"}}
    detector = IntentIntegrityDetector(i1_threshold=policy["i1_threshold"]).fit([mandate], [*prior_transactions, txn])
    layer3 = detector.score_transaction(txn, mandate, prior_transactions).to_dict()
    layer3["embedding_provenance"] = detector.embedder.provenance()
    packet = EvidenceAssembler().assemble(
        transaction=txn, mandate_snapshot=layer1["mandate_snapshot"], layer1=layer1,
        layer2=layer2, layer3=layer3, session_timeline=session_timeline, fulfillment_evidence=fulfillment,
    )
    result = packet.to_dict()
    result["merchant_id"] = merchant_id
    result["authorization"] = authorization
    result["financial"] = {"status": "not_invoked_diagnostic", "simulation_classification": "diagnostic",
                           "budget_account_id": None, "reservation_id": None,
                           "execution_authorized": False,
                           "reason": "ordinary_evaluation_does_not_access_financial_ledger"}
    result["policy"] = policy
    EvidenceStore(ROOT / "results/evidence_audit.sqlite", merchant_id=merchant_id).save_packet(result)
    return result
