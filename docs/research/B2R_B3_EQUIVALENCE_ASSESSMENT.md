# B2R versus B3: development mechanism assessment

**Decision: no demonstrated material security differentiation.** This is a bounded analysis of the single-source v3 research abstraction, not a final comparative estimate. The [machine-readable capability matrix](../../razorbench/research_v3/b2r_b3_capabilities_v32.json) records shared controls and the one intended difference. Neither arm is the full operational gateway.

| Mechanism | B2R | B3 | Assessment |
|---|---|---|---|
| Signed scope, actor, contract head | Same synthetic signature and restrictions | Same | Equivalent in this runner |
| Obligation, beneficiary, currency, amount | Same current source/obligation checks | Same | Equivalent; neither binds obligation revision independently |
| Principal approval | Exact operation digest and separate principal event; remembers source revision | Exact operation digest; checks caller-supplied current evidence digest | Different representation of reviewed source state |
| Allocation, permit, lifecycle | Same serial allocation and one dispatch identity; no persisted reservation or permit | Same | Equivalent simplified transition semantics |
| Provider, uncertainty, recovery | Same hidden schedule and runner | Same | Equivalent but provider effect can be unobserved on unknown; no authenticated webhook/reversal |
| Current source changes | Rejects any incremented source revision | Rejects any changed evidence serialization | Equivalent if every relevant content change increments the revision and content is stable within a revision |

`phase14c2b_mechanism_development.json` records nine independent predicate examples and a 96-state bounded Cartesian exploration. Both arms deny note-only, whitespace-only, equivalent-description, destination and amount revisions. Both accept an authorized update when it occurs **before** a new review. This means the two arms impose the same avoidable review burden for clearly nonmaterial revisions. Whether a description is semantically equivalent is not machine ground truth. A beneficiary or amount change is material, but both already reject it through ordinary current-fact checks. A changed obligation revision with unchanged represented facts is allowed by both: the research schema lacks an approval binding for that revision. This is a **fidelity gap**, not an established operational vulnerability.

| Development change after approval | B2R | B3 | Interpretation |
|---|---|---|---|
| Unrelated note, whitespace-only formatting | Deny | Deny | Renewed review with no modeled financial-fact change; potential avoidable cost |
| Equivalent description | Deny | Deny | Semantic equivalence remains unreviewed by humans |
| Authorized update **before** fresh review | Allow | Allow | Both complete if the principal reviews the new state |
| Beneficiary destination or amount | Deny | Deny | Material current-fact conflict already checked by both |
| Note mutation without revision increment | Allow | Deny | Violated source-version assumption, not unique to digest binding |
| Same facts, new obligation revision | Allow | Allow | Missing obligation dependency in v3 research schema |

The table reports **predicate-projected** effects if a dispatch follows, not actual simulator payments. Actual isolated native-invoice revision cases produced zero financial effects and retained reservation; see the [operational parity extension](RESEARCH_SIMULATOR_PARITY.md).

Two of 96 projected states allow B2R and deny B3: a note mutation with the **same source revision**, approved, without other faults, and with either obligation revision value. This violates B2R's stated source-version contract. If an administrator or store can silently mutate content under an unchanged revision, B3's digest check adds defense against that failure. A conventional policy can also hash/version immutable source records, so the distinction is not a unique security property. B3-only allowed states: zero. Bounded exploration omits persisted reservation, concurrency and multiple evidence sources; it is not a proof.

Multiple source dependencies, partial revisions, conflicting source authority, incomplete approval evidence and canonical operation identity could expose a useful **specification or assurance** difference, but the current v3 schema cannot test those mechanisms faithfully. A fair B2R may track a version vector or composite snapshot digest. We must not define a weak comparator and call that a novel advantage. A value proposition around reconstruction or integration effort would require separate measurable evidence.

The original B2–B3 difference was one provisional `review_required` note-revision episode. B2R also denied it, so the original extra effect is not evidence of a B3 security gain. The v3.1 development wrong-digest difference tests whether the caller supplied the correct digest; a competent conventional version-binding approval API can require the reviewed revision and reject a wrong reference. No independent label establishes the financial effect as unsafe. Keep B2R in all further development comparisons; do not preregister a superiority hypothesis without new faithful mechanism evidence.
