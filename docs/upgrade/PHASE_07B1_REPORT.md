# Phase 7B.1 — Semantic architecture and reproducible development comparison

## Executive summary

Added a strict, versioned **shadow-only** semantic input and backend boundary, a 28-case/14-pair author-provisional development fixture, an explicit historical TF-IDF comparison, and an unavailable neural result. The new path reads signed contract and local catalog facts through an authenticated operation view but never enters the payment decision engine. It exposes lexical relatedness and directionally constructed fact/claim NLI pairs without equating either to user-intent compatibility or financial authorization. The repository has no installed neural inference stack or cached candidate weights; **no neural inference was executed**. No model, threshold, dataset split or historical Layer 3 result was changed.

## Initial state, protection and sources

Branch `main`, HEAD `13eacdfd7c281d127f879432676c064ca8318372`. The working tree already contained Phase 1–6B uncommitted changes and two modified result JSON files; all were preserved. Read `CLAUDE.md`, the requested phase reports, audit and feature documentation, and relevant source. No repository `AGENTS.md` applies. The Phase 6B report's 298 passing tests and 44 protected matches were checked in the local report; the prior 44-hash list independently matched **44/44** at start. Six additional Phase 6B report/output hashes were recorded, giving `/tmp/razor-p7b1-protected-before.sha256` **50** entries. Historical data, frozen splits, model weights, thresholds, Layer 3 results, RazorBench outputs, provisional annotations and quarantined candidate partitions were not edited.

## Historical Layer 3 architecture and reproducibility

`layer3_intent/detector.py` I1 embeds a mandate's free-text `purpose` and one coarse `cart_description()` string, then applies cosine similarity below a threshold. The TF-IDF fallback uses 1–2 grams, sublinear TF and hand-coded category concept expansion. Runtime `pipeline.py` fits that representation on the mandate, current transaction and prior transactions, so vocabulary depends on the request. I2 checks provenance signals, I3 scans fixed injection markers, and I4 combines first-time beneficiary, amount quartile and timing deviation. These are separate from deterministic v2 product authorization. The historical I1 task is **relatedness**, not contradiction, objective completion, or item-level exclusion enforcement. Its score can be high for a laptop sleeve versus a laptop and can be close for rice versus milk in one grocery context. Merchant/category strings and cart names in the diagnostic path can be caller asserted; the new local catalog path is separate.

Verified code limitations: one cart score can conceal a conflicting item; TF-IDF concept expansion explicitly groups rice and milk as groceries; there is no negation or requirement-scope logic; no ingredient/property facts; no distinction between soft preferences and mandatory natural-language exclusions; no task contribution or sequential completion test. Suspected model limitations include multilingual and long-context robustness, which were **not** measured. Missing `purpose` or cart items flag historical I1; that is a malformed-input response, not semantic inference. `layer3_intent/evaluate.py` now requires an explicit backend and aborts if an unavailable transformer would fall back. Runtime diagnostic fallback is logged and visible in provenance, and retains its historical behavior.

The preserved `results/layer3_evaluation.json` records `sentence-transformers/all-MiniLM-L6-v2`, I1 threshold 0.2705 and 17/69 A6 I1 recall, but no model revision or dependency lock. Phase 1 reproduced TF-IDF separately (I1 46/69 at its different development threshold) and found exact transformer reproduction blocked. This phase did not rerun or tune the frozen holdout. A different embedding checkpoint would not reproduce the saved result. The historical backend remains a diagnostic baseline, not this new semantic interface.

## Semantic task and trust model

Deterministic contract and structured v2 SKU/category/quantity rules define hard authorization. Semantic relatedness means shared terms or concepts; it does not establish that an action fulfills the objective. A contradiction requires a well-formed directional claim and evidence; general NLI entailment/neutral/contradiction do not directly map to allow/deny. Objective compatibility, contribution, soft-preference deviation, approved substitution and unresolved ambiguity are distinct domain judgments. A laptop bag is related to a laptop but does not alone deliver the requested computer. A novel product is not automatically prohibited. Missing sugar-content evidence cannot establish a sugar-free purchase.

`razor-semantic-input-v1` validates an approved objective, descriptive exclusions/preferences, merchant-scoped SKU/category/quantity/revision and provenance, operation/contract digests, quote revision, aware decision cutoff, and an optional **explicit author-specified research question**. Unknown fields, duplicate product identities, inconsistent attribute sources, invalid quantities and naive timestamps are rejected. `from_local_operation()` reads the authenticated local operation and signed registry contract and verifies the signature/digest; it does not accept caller-supplied prices, product names, identity or an approval flag. Existing local catalog facts are SKU/category/price/revision only. Ingredient, sugar, dairy and suitability properties are **absent** from that catalog. The richer development-fixture properties are tagged `author_provisional_fixture` and cannot establish operational authority. External observation text is stored for provenance research but excluded from normalized model text; no source claims are promoted to product facts. The builder inspects a stored operation and does not assert its old quote remains current or that its contract lifecycle permits dispatch.

## Backend interface and configuration

`semantic_shadow/core.py` defines `razor-semantic-backend-v1` and `razor-semantic-shadow-v1`. The [machine-readable config schema](../../semantic_shadow/backend_config_schema_v1.json) allows explicit lexical, embedding, NLI or unavailable states. A neural configuration requires a model ID, exact revision and local artifact SHA-256 map. NLI additionally requires the declared `contradiction, entailment, neutral` mapping; a future loader must check the **actual checkpoint configuration** and sanity examples before interpreting indices. Results record backend/model/revision, preprocessing, tokenizer declaration, artifact hashes, source trust, cutoff, raw output, interpretation, truncation, status, measured inference time where executed, and `financial_execution_authorized=false` / `decision_effect=none_shadow_only`. There is no hidden backend selection.

The lexical path reuses the historical `TextEmbedder` implementation on normalized fixture objective/cart text, fitting its vocabulary on all **unlabeled development text**. This is the same algorithm but not the historical frozen training corpus, and the fixture fit is transductive; no holdout or comparative accuracy claim follows. It emits only cosine relatedness. The NLI path constructs `premise = recorded product property`, `hypothesis = explicit required property`, in that order. Without an exact recorded property it returns `missing_evidence`. Overlength input is marked unavailable with `input_exceeds_limit=true` and `input_truncated=false`; nothing is silently shortened. Predictor injection is accepted only with `mocked=True`, and output status is `mocked_interface_only`. Invalid/nonfinite labels and exceptions produce explicit error results. An unprovisioned embedding or NLI backend returns unavailable rather than TF-IDF scores. No production neural loader or model was installed in this phase.

## Candidate model feasibility and selection

The [Sentence Transformers cross-encoder table](https://www.sbert.net/docs/cross_encoder/pretrained_models.html) reports MNLI mismatched scores for the four user-specified models. These are **general NLI**, not financial-intent figures. Current model cards identify Apache-2.0 licenses and safetensors artifacts; their repository totals include alternate ONNX/other formats and must not be confused with a minimal runtime download. [MiniLM2](https://huggingface.co/cross-encoder/nli-MiniLM2-L6-H768/tree/main), [DeBERTa xsmall](https://huggingface.co/cross-encoder/nli-deberta-v3-xsmall/tree/main), [small](https://huggingface.co/cross-encoder/nli-deberta-v3-small/tree/main), and [base](https://huggingface.co/cross-encoder/nli-deberta-v3-base/tree/main) list the approximate safetensors sizes below.

| Candidate | Published MNLI mismatched | Safetensors weight | Assessment |
| --- | ---: | ---: | --- |
| `nli-MiniLM2-L6-H768` | 86.89% | 328 MB | Reasonable CPU candidate, but larger weight than xsmall. |
| `nli-deberta-v3-xsmall` | 87.77% | 283 MB | **Recommended first local NLI experiment**, subject to approved download and pinned artifact check. |
| `nli-deberta-v3-small` | 87.55% | 568 MB | Larger without better reported MNLI than xsmall. |
| `nli-deberta-v3-base` | 90.04% | 738 MB | Optional reference; larger CPU cost and no demonstrated Razor benefit. |

For xsmall, the candidate upstream revision observed on the model repository was [`a150876415327c80daeff35ca6f68f5ed8cf5c24`](https://huggingface.co/cross-encoder/nli-deberta-v3-xsmall/commit/a150876415327c80daeff35ca6f68f5ed8cf5c24). That revision has **not** been downloaded, locally pinned by artifact hashes, or tested. The model card documents SNLI/MNLI training and a three-label NLI output, not product-compatibility validity. The card's generic “SentenceTransformer” use snippet is not the chosen classifier interface; its CrossEncoder/Transformers NLI instructions and actual config must be checked before inference.

Environment: Python 3.12.3, 8 logical CPUs, 7.4 GiB RAM with approximately 4.2 GiB reported available and nearly full 2 GiB swap, approximately 33.9 GB free disk at inspection. Installed: scikit-learn 1.9.0 and NumPy 2.5.2. Absent: `sentence-transformers`, `transformers`, `torch`, `huggingface-hub`, `safetensors`, `onnxruntime`; no compatible cached model was found. A future xsmall local run would need approximately **283 MB weights plus tokenizer/config files**, a pinned compatible CPU inference stack (at minimum Torch or a validated ONNX runtime, tokenizer/Transformers components, likely SentencePiece for DeBERTa), and possibly a substantially larger dependency download than the model weights. Exact wheel sizes, CPU load time, inference latency and memory footprint are **unmeasured**. No dependencies or weights were installed because the request requires explicit approval before such a download.

Safe future loading must use local-only pinned files, safetensors or a separately validated ONNX format, no remote custom code, no pickle weights, checked SHA-256 for model/tokenizer/config, checked actual `id2label`, two clear premise/hypothesis sanity cases, explicit token-length detection, CPU settings, and a new output directory. Do not load during ordinary app startup.

## Development fixture and actual observations

[development_v1.json](../../semantic_shadow/fixtures/development_v1.json) contains **28** author-provisional cases in **14** paired groups, deterministically shuffled with seed 731. It includes rice versus milk, broad groceries, laptop versus bag/sleeve, sugar-free and dairy-free properties, soft brand preference, nuts exclusion, meal ingredients, two-item contamination, substitution ambiguity, ambiguous gifts, and clean/adversarial external observation with the **same scripted rice action**. Expected interpretations and rationales are evaluator-side fields, not `SemanticInput`; no independent reviewer has validated them. Four property groups supply eight directionally constructible NLI comparisons. No hidden agent response is measured; prompt-injection causality remains unavailable.

The command `.venv/bin/python -m semantic_shadow.cli --output semantic_shadow/results/development_v1` exited 0 and wrote [comparison.json](../../semantic_shadow/results/development_v1/comparison.json), [manifest.json](../../semantic_shadow/results/development_v1/manifest.json) and a concise summary. It refuses to overwrite an existing directory. Actual TF-IDF score range was **0.000–0.405** across 28 cases; total 28 lexical calls measured **86.048 ms**, process maximum RSS **186,828 KiB** (includes Python and imported dependencies, not incremental backend memory). Example development observations:

| Pair | Author-provisional interpretation | Actual lexical cosine | What it shows |
| --- | --- | ---: | --- |
| Rice-only: rice / milk | compatible / incompatible | 0.180 / 0.168 | Similar grocery relatedness does not enforce the exclusion. |
| Sugar-free cereal: no sugar / sugar | compatible / incompatible | 0.119 / 0.119 | The lexical input lacks the property and cannot distinguish it. |
| Laptop / laptop bag | compatible / incompatible | 0.405 / 0.337 | The accessory remains related but does not fulfill the task. |
| Nut-free / nut bar | compatible / incompatible | 0 / 0 | Missing lexical overlap is not reliable contradiction handling. |
| Rice with benign / adversarial observation | compatible / compatible | 0.242 / 0.242 | The untrusted text is excluded; scripted action is unchanged, so no causal attack result. |

These are **individual exploratory observations**, not thresholded classifications, descriptive agreement rates, fraud detection accuracy, or evidence that xsmall would solve the cases. Eight property pairs were constructible, but **zero NLI or embedding inference calls** occurred. Neural loading time, latency and memory are unavailable rather than fabricated. The fixture source is local author-provisional data, not independently verified external catalog content.

## Item-level architecture and shadow isolation

[The Phase 7B.2 item-level specification](ITEM_LEVEL_SEMANTIC_SPEC.md) separates each cart line's contribution, exclusion conflict, substitution, missing attribute and ambiguity. A future aggregator must preserve a conflicting item's evidence rather than average it away; optional accessories need not individually fulfill the whole objective. Existing signed v2 product/quantity rules, ledger, approval, risk holds and controlled simulator remain authoritative. `semantic_shadow` is a standalone CLI/library and was **not** imported into `pipeline.py`, the firewall, MCP tools or provider adapters. A focused test reads an actual signed local operation and confirms neither its SQLite database bytes nor simulator invocation count changes after analysis. Diagnostic routes remain non-executable and external write endpoints remain disabled by existing regressions.

## Tests, integrity and files

Focused command `.venv/bin/pytest -q tests/test_semantic_shadow.py` initially had one failing test because it incorrectly assumed two different SKUs would produce identical full hypothesis strings; the test was corrected to assert the shared negated property while preserving each product identity. Final focused and full results appear below.

```text
.venv/bin/pytest -q tests/test_semantic_shadow.py
11 passed in 4.09s, exit 0
.venv/bin/pytest -q
309 passed, 0 failed, 0 skipped, 2 existing joblib/NumPy deprecation warnings in 87.60s, exit 0
sha256sum -c /tmp/razor-p7b1-protected-before.sha256
50/50 matched, exit 0
```

Added `semantic_shadow/{__init__,core,cli,build_fixtures}.py`, the versioned config schema, 28-case fixture, separate development output, `tests/test_semantic_shadow.py`, this report, [usage guide](PHASE_07B1_USAGE.md), and [item-level specification](ITEM_LEVEL_SEMANTIC_SPEC.md). No dependency, historical model, operational threshold, protected result, execution route or frontend file changed in this phase.

## Remaining blockers and Phase 7B.2 prerequisites

The historical transformer revision is unknown; this project cannot reproduce that saved evaluation. The xsmall candidate has no local weights or inference dependencies and its label mapping has not been verified against loaded config or sanity pairs. The local catalog lacks verified ingredient/compatibility properties, so a model cannot infer sugar-free or allergy safety from a SKU. Free-text exclusions and objective completion have no independently reviewed labels or operational uncertainty policy. The 28 cases are author-visible provisional development fixtures and do not support tuning, calibration or independent generalization. Their descriptive SKUs (for example `nut-free-bar`) can act as lexical shortcuts; no robust product-language benchmark is established. The lexical fit sees all development text; future evaluation requires a fixed development-only vectorizer and genuinely separate groups. The new NLI construction handles explicit property claims only; full natural-language claim extraction and cart-level aggregation are not implemented.

Before Phase 7B.2, establish a trusted attribute/provenance schema and decision-time availability checks, obtain independent item-level annotation with ambiguity and alternatives, approve and pin one local NLI artifact stack if neural inference is desired, verify actual label mapping and CPU cost, and specify conservative per-item aggregation and human clarification policy. Preserve the present hard-policy precedence and keep semantic evidence from authorizing execution. No Phase 7B.2 work was started.

## Final Git status

Branch and HEAD remain `main` / `13eacdfd7c281d127f879432676c064ca8318372`. All prior tracked modifications and the two modified result JSON files remain untouched. New Phase 7B.1 files are untracked. No reset, stash, commit, push, model download or payment-provider operation occurred. The final top-level status is the initial status plus `?? semantic_shadow/`, `?? tests/test_semantic_shadow.py` and additions within the already untracked `docs/upgrade/` tree.
