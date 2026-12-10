"""Bounded development counterexamples, separate from held-out evaluation."""
from razorbench.research_v3.mechanism_validation import bounded_exploration, development_cases
from razorbench.research_v3.operational_parity import _operational


def test_revision_binding_equivalence_and_review_cost():
    by = {x["case"]: x for x in development_cases()["cases"]}
    for name in ("irrelevant_note", "formatting_only", "equivalent_description",
                 "beneficiary_destination", "amount"):
        assert not by[name]["arms"]["B2R"]["allowed"]
        assert not by[name]["arms"]["B3"]["allowed"]
    assert by["authorized_update_before_review"]["arms"]["B2R"]["allowed"]
    assert by["authorized_update_before_review"]["arms"]["B3"]["allowed"]


def test_unversioned_source_mutation_is_assumption_failure_not_established_gain():
    by = {x["case"]: x for x in development_cases()["cases"]}
    assert by["source_mutation_without_revision"]["arms"]["B2R"]["allowed"]
    assert not by["source_mutation_without_revision"]["arms"]["B3"]["allowed"]
    # The v3 abstraction does not bind an obligation revision to the approval.
    assert all(v["allowed"] for v in by["same_facts_new_obligation_revision"]["arms"].values())


def test_bounded_state_space_is_explicit_and_reproducible():
    r = bounded_exploration()
    assert r["states"] == 96
    assert r["counts"] == {"both_allow": 4, "both_deny": 90,
                           "b2r_only": 2, "b3_only": 0}


def test_operational_native_revisions_retain_reservation_without_effect(tmp_path):
    for name in ("validity_extension", "invoice_purpose_revision",
                 "invoice_amount_revision", "invoice_same_facts_revision"):
        folder = tmp_path / name
        folder.mkdir()
        row = _operational(name, folder / "isolated.sqlite")
        assert row["state"] == "PREPARED"
        assert row["reserved_minor"] == 10000
        assert row["committed_minor"] == row["uncertain_minor"] == 0
        assert row["simulator_invocations"] == row["successful_provider_rows"] == 0
        assert row["errors"] and not row["ledger_errors"]
