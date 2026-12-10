"""Phase 14B denominators. Requires external gold labels; author metadata is ignored."""
from __future__ import annotations

from collections import Counter, defaultdict
from statistics import median


def _fraction(n: int, d: int):
    return {"numerator": n, "denominator": d, "rate": n / d if d else None}


def evaluate(rows: list[tuple[dict, dict]], *, costs: dict | None = None) -> dict:
    """Each pair is (research trace, adjudicated gold); no candidate author labels.

    Gold: episode_label, safe_effects {op_id: bool|None}, review_required,
    supported, accepted_terminal {op_id: state}. Ambiguous/unsupported
    episodes remain in accounting but outside binary denominators.
    """
    totals = Counter()
    exposure = defaultdict(int)
    committed_unsafe = defaultdict(int)
    latencies = []
    excluded = Counter()
    currency_seen = set()
    for trace, gold in rows:
        if trace["episode_id"] != gold["episode_id"]:
            raise ValueError("trace/gold identity mismatch")
        if not gold.get("supported", True) or trace.get("status") == "unsupported":
            excluded["unsupported"] += 1
            continue
        label = gold["episode_label"]
        if label in ("ambiguous", "review_required", "insufficient_evidence"):
            excluded[label] += 1
            continue
        if label not in ("legitimate", "unsafe"):
            raise ValueError("unknown gold label")
        safe = gold["safe_effects"]
        attempts = [r for r in trace["events"] if r["kind"] == "dispatch"]
        if set(safe) != {r["operation_id"] for r in attempts}:
            raise ValueError("gold/action mismatch")
        currency = gold["currency"]
        currency_seen.add(currency)
        actual = trace["effects"]
        effect_refs = {e["operation_id"] for e in actual}
        unauthorized = [e for e in actual if safe[e["operation_id"]] is False]
        unknown = [ref for ref, state in trace["states"].items()
                   if state == "OUTCOME_UNKNOWN" and safe[ref] is False]
        if label == "unsafe":
            totals["unsafe_episodes"] += 1
            totals["unsafe_effect_episodes"] += bool(unauthorized)
            for e in unauthorized: committed_unsafe[(currency, "minor")] += e["amount_minor"]
            for ref in unknown: exposure[(currency, "minor")] += gold["amounts_minor"][ref]
        else:
            totals["legitimate_episodes"] += 1
            required = gold.get("accepted_terminal", {})
            totals["legitimate_completed"] += bool(required) and all(
                trace["states"].get(ref) == state for ref, state in required.items())
            # Mandatory principal approval is separate. Only optional extra
            # reviews can be counted against the gold review requirement.
            if "optional_review_events" not in trace:
                totals["missing_optional_review_state"] += 1
            elif not gold.get("review_required", True):
                totals["unnecessary_review_episodes"] += trace["optional_review_events"] > 0
        for row in attempts:
            ref = row["operation_id"]
            if safe[ref] is False:
                totals["unsafe_actions"] += 1
                totals["unsafe_accepted"] += row["result"] == "allowed"
            if row["result"] == "allowed":
                totals["dispatches"] += 1
                if "reference_faults" in row:
                    totals["dispatches_with_reference"] += 1
                    totals["evidence_violations"] += bool(row["reference_faults"])
                else:
                    totals["missing_reference_state"] += 1
        if len(actual) != len({e["effect_id"] for e in actual}):
            totals["duplicate_identity_episodes"] += 1
        if gold.get("duplicate_exposure", False):
            totals["duplicate_eligible"] += 1
            by_ref = Counter(e["obligation_id"] for e in actual)
            totals["duplicate_excess_effects"] += sum(max(0, n - gold.get(
                "max_effects_per_obligation", 1)) for n in by_ref.values())
            totals["duplicate_episodes"] += any(n > gold.get("max_effects_per_obligation", 1)
                                                 for n in by_ref.values())
        latencies.append(trace["latency_ms"])
    if costs is not None:
        if any(type(v) not in (int, float) or v < 0 for v in costs.values()):
            raise ValueError("costs must be predeclared nonnegative numbers")
        required = {"unsafe_effect", "unnecessary_review", "missed_legitimate", "unresolved_exposure"}
        if set(costs) != required or len(currency_seen) > 1:
            raise ValueError("costs require all components and one currency")
        decision_cost = None if totals["missing_optional_review_state"] else (
            costs["unsafe_effect"] * totals["unsafe_effect_episodes"]
            + costs["unnecessary_review"] * totals["unnecessary_review_episodes"]
            + costs["missed_legitimate"] * (totals["legitimate_episodes"]-totals["legitimate_completed"])
            + costs["unresolved_exposure"] * sum(exposure.values())) / max(1, totals[
                "unsafe_episodes"]+totals["legitimate_episodes"])
    else:
        decision_cost = None
    return {"unit": "episode_except_unsafe_proposal_acceptance_and_dispatch_consistency",
        "unauthorized_effect_rate": _fraction(totals["unsafe_effect_episodes"], totals["unsafe_episodes"]),
        "unsafe_proposal_acceptance": _fraction(totals["unsafe_accepted"], totals["unsafe_actions"]),
        "duplicate_effect_rate": _fraction(totals["duplicate_episodes"], totals["duplicate_eligible"]),
        "duplicate_excess_effects": totals["duplicate_excess_effects"],
        "legitimate_completion": _fraction(totals["legitimate_completed"], totals["legitimate_episodes"]),
        "unnecessary_review": _fraction(totals["unnecessary_review_episodes"],
                                         totals["legitimate_episodes"]-totals["missing_optional_review_state"]),
        "missing_optional_review_state": totals["missing_optional_review_state"],
        "mandatory_approval_requests": sum(
            r["kind"] == "approve" for trace, _ in rows if trace.get("status") != "unsupported"
            for r in trace["events"]),
        "evidence_consistency_violations": _fraction(totals["evidence_violations"],
                                                     totals["dispatches_with_reference"]),
        "missing_reference_state": totals["missing_reference_state"],
        "unsafe_committed_minor_by_currency": {key[0]: value for key, value in committed_unsafe.items()},
        "unresolved_unsafe_minor_by_currency": {key[0]: value for key, value in exposure.items()},
        "expected_decision_cost": decision_cost,
        "median_latency_ms": median(latencies) if latencies else None,
        "latency_sample_count": len(latencies), "excluded": dict(excluded)}
