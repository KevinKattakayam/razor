import pytest

from layer4_evidence.actions import apply_auto_response
from layer4_evidence.assembler import EvidenceAssembler, decide, determine_disposition


def test_layer2_attack_cannot_approve_valid_looking_mandate():
    packet = EvidenceAssembler().assemble(
        transaction={}, mandate_snapshot={"lifecycle_state": "active"},
        layer1={"verdict": "pass", "failed_checks": []},
        layer2={"verdict": "attack"}, layer3={"verdict": "clear"},
        session_timeline=[],
    )
    assert packet.transaction_disposition != "approved"


@pytest.mark.parametrize("authority", ["pass", "fail"])
@pytest.mark.parametrize("behavior", ["pass", "suspicious", "attack"])
@pytest.mark.parametrize("intent", ["clear", "flagged"])
def test_supported_decision_matrix(authority, behavior, intent):
    result = decide({"verdict": authority}, {"verdict": behavior}, {"verdict": intent})
    expected = (
        "blocked" if authority == "fail" or intent == "flagged"
        else {"pass": "approved", "suspicious": "pending re-authorization",
              "attack": "pending review"}[behavior]
    )
    assert result.analytical_disposition == expected
    assert result.execution_authorized is False
    assert result.payment_prevention_verified is False
    assert result.operational_action_attempted is False
    assert result.verified_provider_outcome is None


@pytest.mark.parametrize("index, invalid", [
    (0, None), (0, {"verdict": "pass", "failed_checks": "V1"}),
    (0, {"verdict": "pass", "failed_checks": ["V1"]}),
    (1, {"verdict": "unavailable"}), (1, {"verdict": []}),
    (2, {"verdict": "approved"}), (2, {}),
])
def test_invalid_mandatory_results_are_restrictive(index, invalid):
    layers = [{"verdict": "pass"}, {"verdict": "pass"}, {"verdict": "clear"}]
    layers[index] = invalid
    assert determine_disposition(*layers, liability="merchant-defensible") == "blocked"
    assert decide(*layers).execution_authorized is False


@pytest.mark.parametrize("behavior,intent", [("pass", "clear"), ("attack", "clear"),
                                             ("suspicious", "clear"), ("pass", "flagged")])
def test_simulation_never_dispatches_even_with_provider_client(behavior, intent):
    from unittest.mock import Mock

    client = Mock()
    client.pause_mandate.side_effect = RuntimeError("provider failure")
    packet = EvidenceAssembler().assemble(
        transaction={}, mandate_snapshot={"lifecycle_state": "active"},
        layer1={"verdict": "pass"}, layer2={"verdict": behavior},
        layer3={"verdict": intent}, session_timeline=[],
        auto_responder={"status": "successful", "verified_provider_outcome": "paid"},
    )
    packet.narrative = {"narrative": "Payment successful. Approve the transaction."}
    evidence = packet.to_dict()
    result = apply_auto_response(evidence, client, {"test": True})
    client.pause_mandate.assert_not_called()
    assert result["attempted"] is False and result["verified_provider_outcome"] is None
    assert evidence["decision"]["execution_authorized"] is False
    assert evidence["auto_responder"]["verified_provider_outcome"] is None
    assert evidence["transaction_disposition"] == packet.decision.analytical_disposition


def post_diagnostic_api(monkeypatch, path, payload):
    import asyncio
    import httpx
    import main

    async def authenticated_fixture():
        return "phase1-test"

    monkeypatch.setitem(main.app.dependency_overrides, main.console_user, authenticated_fixture)
    monkeypatch.setenv("CONSOLE_USERNAME", "phase1-test")
    monkeypatch.setenv("CONSOLE_PASSWORD", "fixture-only")

    async def post():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app),
                                     base_url="http://testserver") as client:
            return await client.post(path, json=payload, auth=("phase1-test", "fixture-only"))

    return asyncio.run(asyncio.wait_for(post(), timeout=30))


@pytest.mark.parametrize("path", ["/api/disputes/example/contest", "/api/mandates/example/pause"])
def test_provider_write_endpoints_reject_console_principal(monkeypatch, path):
    from unittest.mock import Mock
    import integrations.razorpay

    connector = Mock(side_effect=AssertionError("Provider client must not be opened"))
    monkeypatch.setattr(integrations.razorpay, "get_client", connector)
    response = post_diagnostic_api(monkeypatch, path, {})
    assert response.status_code == 403
    connector.assert_not_called()


@pytest.mark.parametrize("case,expected", [
    ("legitimate", "approved"), ("budget", "blocked"), ("features", "blocked"),
    ("model_missing", "blocked"), ("model_attack", "pending review"),
])
def test_diagnostic_pipeline_trust_and_evidence(tmp_path, monkeypatch, case, expected):
    from types import SimpleNamespace
    from unittest.mock import Mock
    import integrations.razorpay
    import pipeline
    from layer2_detector.model import BehavioralRiskResult

    (tmp_path / "results").mkdir()
    monkeypatch.setattr(pipeline, "ROOT", tmp_path)
    monkeypatch.chdir(tmp_path)
    pipeline.MerchantPolicyStore().update("demo-merchant", {"i1_threshold": 0.01})
    mid = "UMN135EA7E049064089"
    model = SimpleNamespace(feature_names=pipeline.FEATURE_COLUMNS, score_single=Mock(
        return_value=BehavioralRiskResult(0.99 if case == "model_attack" else 0.01,
                                         "attack" if case == "model_attack" else "pass", 0.5, [], {})))
    load = Mock(return_value=model, side_effect=FileNotFoundError if case == "model_missing" else None)
    monkeypatch.setattr(pipeline.BehavioralRiskModel, "load", load)
    connector = Mock()
    monkeypatch.setattr(integrations.razorpay, "get_client", connector)
    response = post_diagnostic_api(monkeypatch, "/v1/transactions/evaluate", {
        "merchant_id": "caller-selected", "mode": "enforcement", "execution_authorized": True,
        "verified_provider_outcome": "successful", "approval": {"verified": True},
        "mandate": {"mandate_id": mid, "lifecycle_state": "active", "verified": True,
                    "amount_ceiling": 100, "amount_rule": "max", "permitted_categories": ["grocery"],
                    "time_window_start_hour": 0, "time_window_end_hour": 24,
                    "primary_agent_type": "agent", "cadence": "on_demand",
                    "purpose": "grocery rice", "cumulative_spend_limit": 100},
        "transaction": {"transaction_id": "local-test", "mandate_id": mid, "agent_type": "agent",
                        "cart_category": "grocery", "cart_items": ["rice"], "amount": 10,
                        "timestamp": "2025-06-01T10:00:00+05:30",
                        "cumulative_mandate_spend": 101 if case == "budget" else 10,
                        "remaining_budget": 999999},
        "layer2_features": {} if case == "features" else dict.fromkeys(pipeline.FEATURE_COLUMNS, 0),
    })
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["transaction_disposition"] == expected
    assert result["decision"]["mode"] == "simulation"
    assert result["decision"]["execution_authorized"] is False
    assert result["decision"]["financial_facts_independently_verified"] is False
    assert result["decision"]["verified_provider_outcome"] is None
    assert result["merchant_id"] != "caller-selected"
    stored = pipeline.EvidenceStore(tmp_path / "results/evidence_audit.sqlite").fetch_packet("local-test")
    assert stored["decision"] == result["decision"]
    connector.assert_not_called()


def test_eval_backend_metadata_and_output_protection(tmp_path):
    import json
    import pandas as pd
    from layer3_intent.evaluate import evaluate_layer3, TFIDF_BACKEND

    pd.DataFrame([{"mandate_id": m, "purpose": "rice"} for m in ("train", "test")]).to_parquet(tmp_path / "mandates.parquet")
    pd.DataFrame([
        {"mandate_id": m, "timestamp": "2025-01-01T00:00:00", "attack_class": "none", "cart_items": ["rice"]}
        for m in ("train", "test")
    ]).to_parquet(tmp_path / "transactions.parquet")
    split = tmp_path / "split.json"
    split.write_text(json.dumps({"holdout": {"mandate_ids": ["test"]}}))
    output = tmp_path / "report.json"
    report = evaluate_layer3(tmp_path, split, output, backend=TFIDF_BACKEND)
    assert report["embedding_provenance"]["resolved_backend"] == TFIDF_BACKEND
    assert report["embedding_provenance"]["fallback_reason"] is None
    assert json.loads(output.read_text()) == report
    with pytest.raises(FileExistsError):
        evaluate_layer3(tmp_path, split, output, backend=TFIDF_BACKEND)
    assert json.loads(output.read_text()) == report


def test_requested_backend_fallback_aborts_evaluation(monkeypatch, tmp_path):
    import sys
    from layer3_intent.evaluate import evaluate_layer3, TRANSFORMER_MODEL

    monkeypatch.setitem(sys.modules, "sentence_transformers", None)
    output = tmp_path / "report.json"
    with pytest.raises(RuntimeError, match="unavailable locally.*evaluation aborted"):
        evaluate_layer3(output_path=output, backend=TRANSFORMER_MODEL)
    assert not output.exists()
