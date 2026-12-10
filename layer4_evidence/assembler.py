"""Assemble diagnostic evidence and apply the authoritative risk decision table."""
from __future__ import annotations

import math
from copy import deepcopy
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Literal

import structlog
from observability.metrics import METRICS

logger = structlog.get_logger(__name__)

Disposition = Literal["approved", "blocked", "pending review", "pending re-authorization"]


@dataclass(frozen=True)
class DiagnosticDecision:
    analytical_disposition: Disposition
    routing_recommendation: str
    reason: str
    mode: Literal["simulation"] = "simulation"
    execution_authorized: Literal[False] = False
    execution_unavailable_reason: str = "Trusted authorization, spending state and payment interception are unavailable."
    operational_action_requested: Literal[False] = False
    operational_action_attempted: Literal[False] = False
    verified_provider_outcome: None = None
    payment_prevention_verified: Literal[False] = False
    financial_facts_independently_verified: Literal[False] = False
    input_trust: Literal["unverified_diagnostic"] = "unverified_diagnostic"


@dataclass
class EvidencePacket:
    packet_version: str
    generated_at: str
    transaction: dict[str, Any]
    mandate_snapshot: dict[str, Any]
    layer1: dict[str, Any]
    layer2: dict[str, Any]
    layer3: dict[str, Any]
    session_timeline: list[dict[str, Any]]
    fulfillment_evidence: list[dict[str, Any]]
    decision: DiagnosticDecision
    auto_responder: dict[str, Any]
    narrative: dict[str, Any] | None = None

    @property
    def liability_determination(self) -> str:
        """Legacy field name for an operational routing recommendation."""
        return self.decision.routing_recommendation

    @property
    def liability_reason(self) -> str:
        return self.decision.reason

    @property
    def transaction_disposition(self) -> Disposition:
        return self.decision.analytical_disposition

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result.update(liability_determination=self.liability_determination,
                      liability_reason=self.liability_reason,
                      transaction_disposition=self.transaction_disposition)
        return result


def _verdict(layer: Any) -> Any:
    return layer.get("verdict") if isinstance(layer, dict) else None


def decide(layer1: dict, layer2: dict, layer3: dict) -> DiagnosticDecision:
    """First matching rule wins. Every result is simulation only."""
    authority, behavior, intent = map(_verdict, (layer1, layer2, layer3))
    failed = layer1.get("failed_checks", []) if isinstance(layer1, dict) else None
    if authority == "fail" or (isinstance(failed, list) and failed):
        if isinstance(failed, list) and "V6" in failed:
            return DiagnosticDecision("blocked", "fraud-contest", "The diagnostic agent identity check failed.")
        return DiagnosticDecision("blocked", "merchant-should-accept", "A mandatory diagnostic authorization check failed.")
    if authority != "pass" or not isinstance(failed, list):
        return DiagnosticDecision("blocked", "review-required", "The mandatory authorization result is invalid.")
    if intent == "flagged":
        return DiagnosticDecision("blocked", "escalate-to-provider", "Layer 3 flagged an intent integrity concern for review.")
    if behavior not in ("pass", "suspicious", "attack") or intent != "clear":
        return DiagnosticDecision("blocked", "review-required", "A mandatory risk result is missing, invalid or unavailable.")
    evidence = layer2.get("evidence", {})
    score = layer2.get("risk_score", 0.0)
    if type(score) not in (float, int) or not 0 <= score <= 1 or not math.isfinite(score):
        return DiagnosticDecision("blocked", "review-required", "The behavioral risk score is invalid.")
    if isinstance(evidence, dict) and evidence.get("error"):
        return DiagnosticDecision("blocked", "review-required", "The behavioral risk result is unavailable.")
    summary = evidence.get("features_summary", {}) if isinstance(evidence, dict) else None
    replay = summary.get("cred_token_reused", False) if isinstance(summary, dict) else None
    if not isinstance(replay, (bool, int, float)) or replay not in (0, 1):
        return DiagnosticDecision("blocked", "review-required", "The behavioral replay indicator is invalid.")
    if behavior == "attack" or replay:
        return DiagnosticDecision("pending review", "review-required", "A behavioral attack or replay signal requires review.")
    if behavior == "suspicious":
        return DiagnosticDecision("pending re-authorization", "step-up-review", "Suspicious behavior requires step-up review.")
    return DiagnosticDecision("approved", "no-escalation", "The supplied diagnostic inputs passed the configured checks.")


def determine_liability(layer1: dict, layer2: dict, layer3: dict) -> tuple[str, str]:
    decision = decide(layer1, layer2, layer3)
    return decision.routing_recommendation, decision.reason


def determine_disposition(layer1: dict, layer2: dict, layer3: dict, liability: str) -> str:
    return decide(layer1, layer2, layer3).analytical_disposition


class EvidenceAssembler:
    def assemble(self, *, transaction: dict, mandate_snapshot: dict, layer1: dict, layer2: dict,
                 layer3: dict, session_timeline: list[dict], fulfillment_evidence: list[dict] | None = None,
                 auto_responder: dict | None = None) -> EvidencePacket:
        decision = decide(layer1, layer2, layer3)
        output = EvidencePacket(
            packet_version="1.1",
            generated_at=datetime.now(timezone.utc).isoformat(),
            transaction=deepcopy(transaction),
            mandate_snapshot=deepcopy(mandate_snapshot),
            layer1=deepcopy(layer1),
            layer2=deepcopy(layer2),
            layer3=deepcopy(layer3),
            session_timeline=deepcopy(sorted(session_timeline, key=lambda event: str(event.get("timestamp", "")))),
            fulfillment_evidence=deepcopy(fulfillment_evidence or []),
            decision=decision,
            auto_responder={"status": "not_dispatched", "attempted": False, "verified_provider_outcome": None},
        )
        logger.info("layer4_decision", transaction_id=transaction.get("transaction_id"),
                    routing=decision.routing_recommendation, disposition=decision.analytical_disposition)
        METRICS.record("layer4", decision.routing_recommendation)
        return output
