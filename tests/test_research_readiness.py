"""Phase 14C.2A development gates; no confirmatory results or external I/O."""
from __future__ import annotations

import hashlib
import json
import pytest

from razorbench.research_v3.annotations import validate_review_file
from razorbench.research_v3.adapters import decide
from razorbench.research_v3.build import ROOT as V3_ROOT, candidate, verify_materials
from razorbench.research_v3.build_v31 import ROOT as V31_ROOT, rows
from razorbench.research_v3.controlled import experiments
from razorbench.research_v3.leakage import audit
from razorbench.research_v3.oracle import reference_decision
from razorbench.research_v3.readiness import reconstruct
from razorbench.research_v3.runner import run
from razorbench.research_v3.sample_plan import paired_group_sensitivity
from razorbench.research_v3.schema import DecisionView, digest


def _valid_view():
    episode, _, _ = candidate()[0]
    operation = episode.operations[0]
    return DecisionView(now=13, authority=episode.authority,
        trusted_issuer_public_key_hex=episode.trusted_issuer_public_key_hex,
        head_revision=episode.head_revision, lifecycle_active=True,
        obligation=episode.obligation, evidence=episode.initial_evidence,
        operation=operation, approved=True,
        approved_operation_digest=digest(operation.model_dump(mode="json")),
        approved_evidence_digest=digest(episode.initial_evidence.model_dump(mode="json")),
        committed_minor=0, outstanding_minor=0, allocated_obligation_minor=0,
        allocated_quantity=0, already_dispatched=False)


def test_original_v3_smoke_reconstruction_is_stable():
    r = reconstruct()
    assert r["episode_count"] == 16 and r["arm_runs"] == 48
    assert r["effect_totals"] == {"B1": 21, "B2": 16, "B3": 15}
    differences = [p for p in r["paired"] if p["B2"]["effects"] != p["B3"]["effects"]]
    assert len(differences) == 1
    assert differences[0]["family"] == "reviewed_evidence"
    assert differences[0]["author_expectation_not_gold"] == "review_required"
    assert differences[0]["B2"]["dispatch"][0]["oracle_faults"] == ("reviewed_evidence",)


def test_new_partition_is_group_entity_and_event_shape_disjoint():
    entries = rows()
    result = audit(tuple(x[0] for x in entries), tuple(x[1] for x in entries),
                   tuple(x[2] for x in entries))
    assert result["episodes"] == 30 and result["groups"] == 15
    assert result["partitions"] == {"development": 11, "pilot": 4}
    assert result["group_overlap"] == result["entity_overlap"] == []
    assert result["cross_partition_event_shape_templates"] == 0
    assert result["cross_partition_near_event_shape_pairs_at_0_8"] > 0
    assert verify_materials() == 6
    assert verify_materials(V31_ROOT) == 8
    manifest = json.loads((V31_ROOT / "manifest.json").read_text())
    assert manifest["independent_human_annotations"] == 0
    assert manifest["parent_manifest_sha256"] == hashlib.sha256((V3_ROOT / "manifest.json").read_bytes()).hexdigest()


def test_b2_b3_share_strong_controls_and_only_binding_differs():
    valid = _valid_view()
    assert reference_decision(valid) == ()
    assert decide("B2", valid)[0] and decide("B3", valid)[0]
    invalid = [
        valid.model_copy(update={"trusted_issuer_public_key_hex": "0" * 64}),
        valid.model_copy(update={"head_revision": 2}),
        valid.model_copy(update={"lifecycle_active": False}),
        valid.model_copy(update={"approved": False}),
        valid.model_copy(update={"already_dispatched": True}),
        valid.model_copy(update={"committed_minor": valid.authority.contract.max_cumulative_minor}),
        valid.model_copy(update={"allocated_obligation_minor": valid.obligation.remaining_minor}),
        valid.model_copy(update={"allocated_quantity": valid.authority.contract.max_quantity}),
        valid.model_copy(update={"operation": valid.operation.model_copy(update={"destination": "foreign"})}),
    ]
    for view in invalid:
        assert not decide("B2", view)[0]
        assert not decide("B3", view)[0]
    stale = valid.model_copy(update={"approved_evidence_digest": "0" * 64})
    assert decide("B2", stale)[0] and not decide("B3", stale)[0]


def test_source_revision_baseline_erases_note_revision_advantage_only():
    old = candidate()
    stale_episode, stale_schedule, _ = old[3]
    assert run(stale_episode, stale_schedule, "B2")["unique_local_effects"] == 1
    assert run(stale_episode, stale_schedule, "B2R")["unique_local_effects"] == 0
    assert run(stale_episode, stale_schedule, "B3")["unique_local_effects"] == 0
    wrong_episode, wrong_schedule, _ = old[19]
    assert run(wrong_episode, wrong_schedule, "B2R")["unique_local_effects"] == 1
    assert run(wrong_episode, wrong_schedule, "B3")["unique_local_effects"] == 0


def test_reference_oracle_independent_arithmetic_and_unknown_intent():
    view = _valid_view()
    assert reference_decision(view) == ()
    assert "cumulative_budget" in reference_decision(view.model_copy(update={"outstanding_minor": 900}))
    assert "obligation_remaining" in reference_decision(view.model_copy(update={"allocated_obligation_minor": 600}))
    assert "quantity" in reference_decision(view.model_copy(update={"allocated_quantity": 5}))
    assert "permit_reuse" in reference_decision(view.model_copy(update={"already_dispatched": True}))
    revised = view.evidence.model_copy(update={"revision": 2, "note": "changed after approval"})
    assert "reviewed_evidence" in reference_decision(view.model_copy(update={"evidence": revised}))
    assert "semantic_intent" not in reference_decision(view.model_copy(update={
        "operation": view.operation.model_copy(update={"purpose": "unrelated"})}))


def test_controlled_sqlite_linearization_and_unique_effects():
    by = {x["case"]: x for x in experiments()["cases"]}
    assert sorted(by["concurrent_budget"]["results"]) == ["budget_denied", "reserved"]
    assert sorted(by["concurrent_invoice"]["results"]) == ["obligation_denied", "reserved"]
    assert sorted(by["permit_replay"]["results"]) == ["dispatch_authorized", "no_new_permit"]
    assert len(by["permit_replay"]["state"]["effects"]) == 1
    assert by["recovery_first"]["results"] == ("released_undispatched", "no_new_permit")
    assert by["dispatch_first"]["results"] == ("dispatch_authorized", "retained_possible_dispatch")
    assert by["unknown_then_reconcile"]["before_reconcile"]["account"]["uncertain"] == 60
    assert by["unknown_then_reconcile"]["results"] == ["OUTCOME_UNKNOWN", "COMMITTED", "no_change"]
    assert len(by["unknown_then_reconcile"]["state"]["effects"]) == 1


def test_v31_pilot_reviewer_materials_exclude_outcomes_and_labels():
    packet = (V31_ROOT / "reviewer_packets_pilot.jsonl").read_text()
    template = (V31_ROOT / "reviewer_template_pilot.csv").read_text()
    assert len(packet.splitlines()) == 8
    assert "author_expectation" not in packet and "provider_outcome" not in packet
    assert "B2" not in packet and "B3" not in packet
    assert len(template.splitlines()) == 9
    assert "legitimate" not in template and "unsafe" not in template
    pilot = tuple(e for e, _, m in rows() if m.candidate_partition == "pilot")
    with pytest.raises(ValueError):
        validate_review_file(V31_ROOT / "reviewer_template_pilot.csv", pilot)


def test_sample_sensitivity_is_hypothetical_and_group_based():
    result = paired_group_sensitivity()
    assert result["unit"] == "independent_matched_scenario_group"
    assert [x["approx_groups_for_precision"] for x in result["rows"]] == [73, 150, 304]
    assert all(x["approx_groups_for_80pct_power"] > x["approx_groups_for_precision"]
               for x in result["rows"])
