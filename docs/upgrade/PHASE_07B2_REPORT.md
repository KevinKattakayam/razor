# Phase 7B.2 — Item-level semantic shadow analysis

## Executive summary

Implemented a narrow, versioned item-level semantic evidence path and one approved, pinned local CPU NLI backend. The engine distinguishes typed catalog comparisons, missing facts, soft preference deviations, partial task contribution and advisory NLI relationships. It does **not** alter Razor's authorization, approval, reservation, execution or reconciliation decisions. Local neural inference ran successfully; no cloud AI or financial provider was contacted. This phase does not establish a complete semantic enforcement engine.

## Initial repository and evidence

Initial branch `main`, commit `13eacdfd7c281d127f879432676c064ca8318372`. The working tree was already dirty with earlier phase implementations and user modifications, including `results/a6_evidence_packet.json` and `results/console_demo_state.json`. No resets, stashes, pushes, historical benchmark edits or model changes were made. The Phase 7B.1 report recorded 28 development comparisons, 11 focused and 309 full-suite passing tests, with historical sentence-transformer reproduction unavailable. Existing v2 contract and financial controls remain separate from the new shadow path.

Before implementation, 50 previously protected files plus six Phase 7B.1 semantic artifacts were recorded in `/tmp/razor-p7b2-protected-before.sha256`. Their final verification is below.

## Reused architecture and trusted inputs

`SemanticInput` and `from_local_operation` from Phase 7B.1 read the signed contract and authenticated local operation. The existing `LocalFirewall` and local catalog resolve stable merchant-scoped SKU, category, quantity, revision and operation digest. A separate `LocalSemanticCatalog` stores small typed simulation attributes with tenant, merchant, SKU, revision, recorded time and a content digest. It is provisioned only through a trusted internal Python interface, with no ordinary API or MCP writer. Reads use the operation observation cutoff. Facts are explicitly labeled local simulation data; fixture facts are author provisional. Caller text cannot replace catalog facts.

Supported typed attributes are product type, brand, sugar/dairy/nut content, compatible model IDs and short functional claims. Missing properties stay missing. The additional semantic attribute version is shown in evidence but is **not** part of the signed operation digest; it cannot be used as an executable hard policy. Catalog attribute changes after a proposal therefore require a future binding and approval design before semantic enforcement. This is safe here because analysis is shadow-only.

## Requirement and item algorithm

The engine retains original approved objective/exclusion/preference text hashes and uses a deliberately small English grammar. It recognizes rice-only, sugar-free cereal, dairy-free alternative, nut-free snack, laptop, charger compatibility and simple brand preferences. An unsupported or ambiguous phrase stays unresolved. It does not silently translate free text into contract v2 authority. Signed structured substitutions are separately identified and cannot override exclusions or hard policy. Each item is checked independently. Cart priority is `CONFLICTING`, then `UNRESOLVED`, `PARTIAL_TASK_CONTRIBUTION`, `PREFERENCE_DEVIATION`, `SUPPORTED`; a favorable item cannot average away a conflict. These are semantic evidence labels, not financial dispositions or fraud findings.

Trusted typed facts use exact comparisons. A local functional claim about charger compatibility is compared directionally: claim as premise and requested compatibility as hypothesis. Even when NLI reports entailment, missing typed compatibility keeps the domain outcome `UNRESOLVED`. The backend's raw logits are preserved; they are not calibrated financial probabilities. A neutral or unavailable model cannot establish safety. No inference is run where direct typed comparison suffices. The supported grammar is deliberately incomplete and does not cover general contextual language or sequential objective completion.

## Neural backend and resource decision

The user explicitly approved the one local model/dependency download. The selected model is [`cross-encoder/nli-deberta-v3-xsmall`](https://huggingface.co/cross-encoder/nli-deberta-v3-xsmall), revision `a150876415327c80daeff35ca6f68f5ed8cf5c24`, Apache-2.0, official AVX2 quantized ONNX artifact. The CPU has AVX2 (Intel i5-1135G7); Python is 3.12.3; preflight observed 7.4 GiB RAM and about 32 GiB free disk. The exact six files, sizes and SHA-256 values are in [the provision manifest](../../semantic_shadow/model_provision_manifest_v1.json). The ONNX file is 87,377,068 bytes, SHA-256 `21b14751a95520953bfcc607ceeb617de7cbeaeb6d60f4c8966716c743985337`; the six files total 96,036,418 bytes. The installed artifact and relevant dependency directories occupy about **203 MiB** combined, within the proposed 300 MB persistent budget. Temporary wheel/download space was transient and was not retained as a separate model cache.

Installed CPU-only `onnxruntime==1.32.0` and `tokenizers==0.23.3`, recorded in [optional requirements](../../semantic_shadow/requirements-onnx.txt), with small transitive dependencies (`flatbuffers`, `protobuf`, `huggingface-hub`, `hf-xet`, `filelock`, `fsspec`). No Torch, Transformers, CUDA or second weight format was installed. The artifacts live in Git-ignored `semantic_shadow/model_cache/xsmall-avx2/`. The loader verifies every file hash, pinned revision, `config.json` label mapping (`contradiction`, `entailment`, `neutral`), tokenizer length and actual ONNX input/output signatures. It uses only CPU, no runtime network, no unsafe pickle, no implicit truncation, at most 256 tokens and 2,000 characters per side. Explicit missing-model and invalid-output states fail closed. Cached inference is limited to 256 complete sentence pairs per pinned model instance.

Tokenizer pair encoding uses the exact pinned upstream `tokenizer.json` TemplateProcessing setup. Three actual model sanity pairs returned entailment for rice→food, contradiction for sugar→no sugar and neutral for rice→blue sky. The corresponding logits and exact labels appear in [the run manifest](../../semantic_shadow/results/item_development_v2_3/manifest.json). ONNX exposed `input_ids` and `attention_mask` as int64 and a float logits tensor of width three. Quantized results are separately identified; no full-precision equivalence is claimed.

The backend selector has explicit `lexical`, `local_onnx`, `remote_api` and `disabled` modes. `remote_api` is intentionally unavailable: no provider, key, request, price or privacy policy was approved because local inference fit the resource budget. It never silently falls back to another mode. A future hosted model would have different semantics from this NLI model and would require verified availability and explicit transaction-data opt-in.

## Evidence and development results

[Versioned evidence schema](../../semantic_shadow/item_evidence_schema_v1.json) records contract/operation digest, cutoff, item identity and quantity, attribute revision/digest/source, requirement text reference, method, raw neural evidence where used, missing facts, item/cart outcome and `financial_execution_authorized=false`. Fixture extension [item_development_v2.json](../../semantic_shadow/fixtures/item_development_v2.json) has 15 author-provisional cases. The final new run is [item_development_v2_3](../../semantic_shadow/results/item_development_v2_3/); previous exploratory outputs remain untouched. A nonmatching compatibility list is unresolved because the local fixture does not assert that the list is exhaustive.

| Outcome | Cases |
|---|---:|
| Supported | 6 |
| Conflicting | 3 |
| Unresolved | 4 |
| Preference deviation | 1 |
| Partial task contribution | 1 |

All 15 observed labels matched their **author-provisional** fixture expectations. This is descriptive development agreement, not independent accuracy. Examples: rice supported; milk conflicted with rice-only; sugar-containing cereal conflicted; missing sugar content was unresolved; laptop accessory contributed only partially; a compatible charger with a typed model ID was supported; a functional claim alone produced NLI entailment but remained unresolved; one conflicting item made a mixed cart conflicting. A misleading external description did not alter an authoritative typed product fact. A favorable semantic result in item-15 did not evaluate or override its independent hard-policy fixture. There were four actual unique NLI requests: three sanity checks and one advisory fixture comparison. No remote API or payment-provider invocations occurred in the fixture run.

Separate authenticated signed-operation regression used a v1 contract with broad grocery financial scope, a rice-only objective and milk exclusion. Both rice and milk were valid financial proposals under v1; shadow evidence marked rice `SUPPORTED` and milk `CONFLICTING`. The SQLite file was byte-for-byte unchanged by analysis, and simulator invocation count remained zero. V2 hard prohibitions continue to be enforced by the existing execution firewall, independently of semantic observations.

Measured on this laptop: model session load and maximum whole-process RSS are recorded in the final development [manifest](../../semantic_shadow/results/item_development_v2_3/manifest.json) (RSS includes the Python process, not just the model). A separate 30-pair local CPU timing run measured **520.6 ms** load, first inference **10.34 ms**, warm median **9.38 ms**, warm p95 **9.61 ms**, and whole-process maximum RSS **745,368 KiB**. The timing input was thirty distinct sugar/no-sugar sentence pairs; [resource measurements](../../semantic_shadow/results/item_development_v2_1/inference_resources.json) are a small local benchmark, not a production latency guarantee. API requests and estimated API cost: **0**, **$0**.

## Validation and protection

Focused: `.venv/bin/pytest -q tests/test_item_semantic_shadow.py` → **26 passed**. Tests cover all 15 fixtures, unsupported language and facts, untrusted text isolation, substitution/exclusion priority, strict inputs, tenant/time-scoped catalog reads, nonexhaustive compatibility evidence, real pinned ONNX labels and caching, oversized input rejection, manifest tamper rejection, and signed-operation execution invariance. The actual ONNX test ran, with **zero skips**. Full: `.venv/bin/pytest -q` → **335 passed, zero failed, zero skipped, two existing joblib/NumPy deprecation warnings**, 91.47 seconds. Separately, the JSON Schema validated all 15 final evidence records. The historical Layer 3 backend and payment controls were unchanged. Final `sha256sum -c /tmp/razor-p7b2-protected-before.sha256` → **56/56 matched**.

## Files, compatibility and remaining limitations

New: `semantic_shadow/onnx_backend.py`, `catalog.py`, `item_engine.py`, `backends.py`, `build_item_fixtures.py`, `item_cli.py`, the fixture, evidence schema, manifest, optional requirements, developer guide, new run outputs and `tests/test_item_semantic_shadow.py`. `.gitignore` excludes downloaded model weights. No existing API, MCP financial tool, model threshold, historical result or protected artifact changed. [Developer instructions](../../semantic_shadow/ITEM_LEVEL_USAGE.md) explain offline usage.

Remaining blockers: no independent human labels; small author-visible fixtures; narrow English grammar; synthetic local product attributes without independent merchant verification; no production human authentication; NLI generalization and calibration unvalidated; no executable binding of semantic attributes to approval; no full item/task contribution or sequence reasoning; no cloud backend implementation. This analysis does not prevent semantic objective conflicts in the operational v1 execution path. External payment execution remains disabled. Phase 7C should address provenance and source reliability without treating generated text as authority; any later semantic intervention requires reviewed requirements, evidence binding, independent evaluation and a separately tested decision policy.

## Final Git status

Branch and commit unchanged: `main`, `13eacdfd7c281d127f879432676c064ca8318372`. Working tree remains dirty (44 short-status entries including earlier phase work and this phase). The two pre-existing modified result files remain modified and hash-matched. No commit or push was made.
