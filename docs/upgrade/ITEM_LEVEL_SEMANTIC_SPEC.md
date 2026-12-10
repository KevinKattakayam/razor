# Proposed item-level semantic verification (Phase 7B.2)

This is a design specification, not an implemented enforcement feature.

## Inputs and provenance

At a decision cutoff, resolve the exact signed contract revision, authenticated tenant/principal/agent, canonical operation digest, current quote and catalog revision. Obtain merchant-scoped SKU/category/quantity from the existing local resolver. Keep approved objective, descriptive exclusions, soft preferences and approved structured substitutions in distinct fields. Add product attributes only from an explicitly trusted, versioned catalog source; attach a source and availability timestamp to each. Never turn agent-supplied display text or external tool content into catalog truth. Missing attributes remain unavailable.

## Comparison units

Evaluate each cart line and each explicit requirement separately. A line may fulfill a required item, contribute to a multi-item task, be an approved optional accessory/substitute, conflict with an exclusion, or have insufficient evidence. These categories differ from semantic relatedness and generic NLI entailment. Record premise, hypothesis, direction, fact references, backend revision, tokenizer/truncation state, raw outputs, and interpretation for each comparison. Make legitimate substitutions explicit through signed v2 permissions where deterministic; use semantic evidence only for contextual suitability that remains unresolved.

## Aggregation and intervention

Run existing cryptographic, identity, structured product/quantity and financial policy checks independently and first. A semantic score cannot weaken any of them. Do not average an explicitly conflicting line away with compatible lines. Missing material facts and ambiguous objectives require an unresolved result or clarification; a neutral NLI label is not permission. Avoid requiring every optional item to satisfy the entire objective. A future review policy must define which semantic findings trigger a human clarification and how that approval binds to the exact transaction. Phase 7B.1 outputs have **no** intervention or execution effect.

## Validation gate

Before any operational use, obtain independent item-level annotations with acceptable alternative outcomes and explicit ambiguity, trusted product-attribute provenance, matched benign/unsafe pairs, counterfactual untrusted observations with actual agent response measurement, a frozen backend/tokenizer revision and artifact hashes, and separate development/calibration/evaluation groups. Measure false interventions and task completion alongside unsafe simulated effects. Test long inputs, negation, languages, missing attributes, substitutions, multi-item contamination, delayed context, revision changes, and prompt injection without using the author-visible pilot as a final test set.
