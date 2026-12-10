"""Record diagnostic recommendations without dispatching provider writes."""
from __future__ import annotations

from typing import Any

from layer4_evidence.assembler import decide
from layer4_evidence.store import EvidenceStore


def apply_auto_response(packet: dict[str, Any], razorpay_client: Any | None,
                        pause_payload: dict | None = None, store: EvidenceStore | None = None) -> dict:
    """Keep the legacy signature. Phase 1 has no trusted dispatcher."""
    decision = decide(packet.get("layer1"), packet.get("layer2"), packet.get("layer3"))
    result = {"status": "no_action", "action": "none", "requested": False,
              "attempted": False, "verified_provider_outcome": None,
              "reason": decision.execution_unavailable_reason}
    if decision.analytical_disposition == "pending re-authorization":
        result.update(status="pending_reauthorization", action="recommend_step_up")
    elif decision.routing_recommendation in ("fraud-contest", "escalate-to-provider") and (
        packet.get("mandate_snapshot", {}).get("lifecycle_state") == "active"
    ):
        result.update(status="not_attempted", action="pause_mandate")
    if store:
        store.save_action(packet["transaction"].get("transaction_id", "unknown"), result["action"], result)
    return result
