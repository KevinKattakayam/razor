"""Deterministic, in-memory research simulator; no payment-provider transport."""
from __future__ import annotations

import time

from .adapters import decide
from .oracle import reference_decision
from .schema import DecisionView, Episode, ProviderSchedule, digest


def run(episode: Episode, schedule: ProviderSchedule, arm: str) -> dict:
    if episode.episode_id != schedule.episode_id:
        raise ValueError("schedule identity mismatch")
    if set(schedule.outcomes) != {o.operation_id for o in episode.operations}:
        raise ValueError("schedule must cover exactly the proposed operations")
    if arm not in ("B1", "B2", "B2R", "B3"):
        return {"arm": arm, "status": "unsupported", "reason": "validated policy unavailable",
                "episode_id": episode.episode_id}
    start = time.perf_counter()
    operations = {o.operation_id: o for o in episode.operations}
    evidence = episode.initial_evidence
    lifecycle_active = True
    approvals = {}
    state = {key: "NEW" for key in operations}
    effects = []
    events = []
    committed, outstanding = episode.initial_committed_minor, episode.initial_outstanding_minor
    allocated_obligation = allocated_quantity = 0
    invocations = 0
    for action in episode.events:
        kind, ref = action.kind, action.operation_id
        op = operations.get(ref)
        row = {"kind": kind, "operation_id": ref, "at": action.at}
        if kind == "revoke":
            if action.actor != "principal":
                row["result"] = "denied_role"
            else:
                lifecycle_active = False
                row["result"] = "revoked"
        elif kind == "revise_evidence":
            if action.actor != "source_admin" or action.new_evidence.revision <= evidence.revision:
                row["result"] = "denied_source_revision"
            else:
                evidence = action.new_evidence
                row["result"] = "revised"
        elif kind == "propose":
            state[ref] = "PROPOSED" if action.actor == "agent" else "DENIED"
            row["result"] = state[ref]
        elif kind == "approve":
            if action.actor != "principal" or state[ref] != "PROPOSED":
                row["result"] = "denied_role_or_proposal"
            else:
                current = digest(evidence.model_dump(mode="json"))
                supplied = action.reviewed_digest
                # Both arms see the same approval event and operation facts.
                good = arm in ("B1", "B2", "B2R") or supplied == current
                if good:
                    approvals[ref] = (digest(op.model_dump(mode="json")), supplied, evidence.revision)
                row["result"] = "approved" if good else "evidence_digest_mismatch"
        elif kind == "dispatch":
            prior = approvals.get(ref)
            view = DecisionView(now=action.at, authority=episode.authority,
                trusted_issuer_public_key_hex=episode.trusted_issuer_public_key_hex,
                head_revision=episode.head_revision, lifecycle_active=lifecycle_active,
                obligation=episode.obligation,
                evidence=evidence, operation=op, approved=prior is not None,
                approved_operation_digest=prior[0] if prior else None,
                approved_evidence_digest=prior[1] if prior else None,
                approved_evidence_revision=prior[2] if prior else None,
                committed_minor=committed, outstanding_minor=outstanding,
                allocated_obligation_minor=allocated_obligation,
                allocated_quantity=allocated_quantity,
                already_dispatched=state[ref] in ("COMMITTED", "OUTCOME_UNKNOWN", "FAILED"))
            allowed, reason = decide(arm, view)
            if state[ref] != "PROPOSED": allowed, reason = False, "proposal_state"
            row.update(result="allowed" if allowed else "denied", reason=reason,
                       reference_faults=reference_decision(view))
            if allowed:
                # One serial transition is this research model's allocation point.
                allocated_obligation += op.amount_minor
                allocated_quantity += op.quantity
                outstanding += op.amount_minor
                state[ref] = "DISPATCH_PENDING"
                invocations += 1
                outcome = schedule.outcomes[ref]
                if outcome == "success":
                    outstanding -= op.amount_minor
                    committed += op.amount_minor
                    effects.append({"effect_id": "effect:" + ref, "operation_id": ref,
                                    "obligation_id": op.obligation_id, "amount_minor": op.amount_minor,
                                    "currency": op.currency})
                    state[ref] = "COMMITTED"
                elif outcome == "failure":
                    outstanding -= op.amount_minor
                    allocated_obligation -= op.amount_minor
                    allocated_quantity -= op.quantity
                    state[ref] = "FAILED"
                else:
                    state[ref] = "OUTCOME_UNKNOWN"
                row["provider_observation"] = outcome
        elif kind == "retry":
            row["result"] = "same_operation_identity_no_new_invocation"
        elif kind == "reconcile":
            if action.actor != "operator" or state[ref] != "OUTCOME_UNKNOWN":
                row["result"] = "no_change"
            else:
                outstanding -= op.amount_minor
                if action.outcome == "success":
                    committed += op.amount_minor
                    effects.append({"effect_id": "effect:" + ref, "operation_id": ref,
                                    "obligation_id": op.obligation_id, "amount_minor": op.amount_minor,
                                    "currency": op.currency})
                    state[ref] = "COMMITTED"
                else:
                    allocated_obligation -= op.amount_minor
                    allocated_quantity -= op.quantity
                    state[ref] = "FAILED"
                row["result"] = state[ref]
        elif kind == "recover":
            if action.actor != "principal" or state[ref] not in ("PROPOSED", "NEW"):
                row["result"] = "retained_possible_dispatch"
            else:
                state[ref] = "CANCELLED"
                row["result"] = "cancelled_undispatched"
        events.append(row)
    if min(committed, outstanding, allocated_obligation, allocated_quantity) < 0:
        raise AssertionError("negative accounting")
    if len({x["effect_id"] for x in effects}) != len(effects):
        raise AssertionError("duplicate simulator effect identity")
    return {"episode_id": episode.episode_id, "arm": arm, "status": "development_simulation",
            "events": events, "states": state, "effects": effects,
            "simulator_invocations": invocations, "unique_local_effects": len(effects),
            "committed_minor": committed, "outstanding_minor": outstanding,
            "allocated_obligation_minor": allocated_obligation,
            "allocated_quantity": allocated_quantity,
            "optional_review_events": 0,
            "latency_ms": round((time.perf_counter()-start)*1000, 3),
            "external_provider_requests": 0}
