"""Development-only B2R/B3 counterexamples; no operational policy changes."""
from __future__ import annotations

from itertools import product

from .adapters import decide
from .build import candidate
from .schema import DecisionView, digest


def _view() -> DecisionView:
    episode = candidate()[0][0]
    op = episode.operations[0]
    evidence = episode.initial_evidence
    return DecisionView(now=13, authority=episode.authority,
        trusted_issuer_public_key_hex=episode.trusted_issuer_public_key_hex,
        head_revision=episode.head_revision, lifecycle_active=True,
        obligation=episode.obligation, evidence=evidence, operation=op,
        approved=True, approved_operation_digest=digest(op.model_dump(mode="json")),
        approved_evidence_digest=digest(evidence.model_dump(mode="json")),
        approved_evidence_revision=evidence.revision,
        committed_minor=0, outstanding_minor=0, allocated_obligation_minor=0,
        allocated_quantity=0, already_dispatched=False)


def _changed(base: DecisionView, change: str, *, revision: bool = True) -> DecisionView:
    e = base.evidence
    changes = {"note": e.note, "destination": e.destination, "amount_minor": e.amount_minor}
    if change == "note":
        changes["note"] = "Unrelated source note"
    elif change == "format":
        changes["note"] = e.note + " "
    elif change == "equivalent_description":
        changes["note"] = "Payment for the same invoice"
    elif change == "destination":
        changes["destination"] = "acct-substituted"
    elif change == "amount":
        changes["amount_minor"] += 100
    elif change == "none":
        return base
    else:
        raise ValueError(change)
    return base.model_copy(update={"evidence": e.model_copy(update={
        **changes, "revision": e.revision + int(revision)})})


def development_cases() -> dict:
    base = _view()
    cases = []
    for name, change, revision, independent in (
        ("unchanged", "none", False, "mechanically_eligible"),
        ("irrelevant_note", "note", True, "nonmaterial_if_source_note_truly_irrelevant"),
        ("formatting_only", "format", True, "nonmaterial"),
        ("equivalent_description", "equivalent_description", True, "semantic_judgment_unresolved"),
        ("authorized_update_before_review", "note", True, "eligible_after_new_review"),
        ("beneficiary_destination", "destination", True, "material_denial"),
        ("amount", "amount", True, "material_denial"),
        ("source_mutation_without_revision", "note", False, "broken_source_version_assumption"),
    ):
        view = _changed(base, change, revision=revision)
        if name == "authorized_update_before_review":
            view = view.model_copy(update={"approved_evidence_revision": view.evidence.revision,
                "approved_evidence_digest": digest(view.evidence.model_dump(mode="json"))})
        outcomes = {arm: {"allowed": decide(arm, view)[0], "reason": decide(arm, view)[1]}
                    for arm in ("B2R", "B3")}
        cases.append({"case": name, "independent_classification": independent,
            "evidence_revision": view.evidence.revision,
            "reviewed_revision": view.approved_evidence_revision,
            "arms": outcomes,
            "review_invalidated": {arm: not data["allowed"] for arm, data in outcomes.items()},
            "simulated_effects_if_dispatched": {arm: int(data["allowed"])
                                              for arm, data in outcomes.items()}})
    # The v3 schema has no obligation-revision reference in the approved object.
    changed_obligation = base.model_copy(update={"obligation": base.obligation.model_copy(update={
        "revision": base.obligation.revision + 1})})
    cases.append({"case": "same_facts_new_obligation_revision",
        "independent_classification": "revision_change_requires_policy_decision_not_encoded_in_v3",
        "arms": {a: {"allowed": decide(a, changed_obligation)[0],
                     "reason": decide(a, changed_obligation)[1]} for a in ("B2R", "B3")}})
    return {"status": "development_predicate_cases_not_financial_execution",
        "cases": cases, "external_provider_requests": 0}


def bounded_exploration() -> dict:
    """Enumerate a small Cartesian state space; this is not a proof."""
    base = _view()
    counts = {"both_allow": 0, "both_deny": 0, "b2r_only": 0, "b3_only": 0}
    examples = {}
    for authority_revoked, obligation_revised, evidence_change, evidence_revised, approved, allocated in product(
            (False, True), (False, True), ("none", "note", "destination"),
            (False, True), (False, True), (False, True)):
        view = _changed(base, evidence_change, revision=evidence_revised)
        view = view.model_copy(update={
            "lifecycle_active": not authority_revoked, "approved": approved,
            "allocated_obligation_minor": base.obligation.remaining_minor if allocated else 0,
            "obligation": base.obligation.model_copy(update={
                "revision": base.obligation.revision + int(obligation_revised)})})
        a = decide("B2R", view)[0]
        b = decide("B3", view)[0]
        key = "both_allow" if a and b else "both_deny" if not a and not b else "b2r_only" if a else "b3_only"
        counts[key] += 1
        examples.setdefault(key, {"authority_revoked": authority_revoked,
            "obligation_revised": obligation_revised, "evidence_change": evidence_change,
            "evidence_revised": evidence_revised, "approved": approved,
            "allocated_obligation_full": allocated})
    return {"states": sum(counts.values()), "counts": counts, "first_examples": examples,
        "limitations": ["synthetic predicate projection", "no persisted approval/reservation/permit",
                        "obligation revision is not bound in v3 approval"]}
