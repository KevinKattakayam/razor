# Phase 13B research evidence packet

This is an inventory for later independent prior-art and novelty work, not a novelty claim.

| Component | Implemented evidence | What it does not establish |
|---|---|---|
| Signed financial authority | Ed25519 contract versions, scoped operation types, limits, revocation and revision checks in `execution_firewall/`; Phase 12A/12B tests | Production issuer governance or independent cryptographic audit |
| Evidence-bound execution | Canonical trusted-source snapshots, explicit reviewed digest, separate principal, atomic reservation, single-use permit, dispatch-time freshness, local simulator | Real bank/provider settlement or factual truth of an external source |
| Layer 1 | Deterministic mandate and financial authorization trails | Intent coherence |
| Layer 2 | Historical frozen-split model, point-in-time behavioural features, descriptive native observations; `results/layer2_evaluation.md` | Real-traffic fraud accuracy, calibrated fraud probabilities or causal attack prevention |
| Layer 3 | Purpose/cart divergence, beneficiary/timing triple, source provenance and injection-structure signals; pinned `cross-encoder/nli-deberta-v3-xsmall` ONNX revision `a150876415327c80daeff35ca6f68f5ed8cf5c24` for supported local semantic inference | Calibrated neural probabilities, comprehensive injection defence or independent A6 field validation |
| Layer 4 | Tenant-scoped event correlation, exact exposure, persistent cases, versioned hash-verified packages, deterministic routing | Independent source authenticity, legal admissibility or actual provider dispute submission |
| SDK / MCP | Scoped Python clients and local MCP transport | A separate authorization authority; server checks remain decisive |

RazorBench has a 23-scenario human-authored development pilot and an expanded provisional v2 dataset with named development, calibration, training, final-evaluation, unseen-family and distribution-shift partitions. See [`razorbench/README.md`](../../razorbench/README.md) and the dataset manifests and shortcut report. Existing labels and partitions are provisional; the pilot fixture contains planned provider outcomes, and `current_razor` does not evaluate the historical Layer 2/3 models. No agent in that pilot consumes external text to choose a purchase, so causal prompt-injection success is not measured. Do not treat a partition name as proof of an untouched independent holdout. Preserve all historical outputs, thresholds and model hashes; retraining and favourable fixture creation are outside this phase.

Phase 12A found low-severity P12A-01, optional caller evidence digest on positive approval. Phase 12B required the reviewed digest and verified missing/malformed/mismatched rejection and a valid local effect. Bounded review does not establish exhaustive tenant or concurrency assurance. The proposed provenance-tracked, cost-sensitive conformal financial execution controller remains a research direction, **not an implemented Razor capability**. Phase 13B should compare these exact mechanisms with prior art, study human-reviewed real-traffic outcomes with consent, quantify false-positive and intervention cost, and evaluate calibration and attack-family generalization without moving the frozen historical split.
