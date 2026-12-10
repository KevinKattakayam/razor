"""Versioned semantic inputs and explicit, non-authorizing backend results."""
from __future__ import annotations

import hashlib
import math
import time
from datetime import datetime
from typing import Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, model_validator

from layer3_intent.detector import TFIDF_BACKEND, TextEmbedder

INPUT_VERSION = 'razor-semantic-input-v1'
RESULT_VERSION = 'razor-semantic-shadow-v1'
LABELS = ('contradiction', 'entailment', 'neutral')


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, frozen=True)


class Attribute(Strict):
    name: StrictStr = Field(min_length=1, max_length=80)
    value: StrictStr = Field(min_length=1, max_length=160)
    source: Literal['local_catalog', 'author_provisional_fixture']


class SemanticProduct(Strict):
    merchant_id: StrictStr = Field(min_length=1, max_length=128)
    sku: StrictStr = Field(min_length=1, max_length=128)
    category: StrictStr = Field(min_length=1, max_length=128)
    quantity: StrictInt = Field(ge=1, le=1000)
    quantity_unit: Literal['each']
    product_revision: StrictInt = Field(ge=1)
    source: Literal['local_catalog', 'author_provisional_fixture']
    attributes: tuple[Attribute, ...] = ()

    @model_validator(mode='after')
    def unique_attributes(self):
        if len({a.name for a in self.attributes}) != len(self.attributes):
            raise ValueError('duplicate product attribute')
        if any(a.source != self.source for a in self.attributes):
            raise ValueError('attribute source conflicts with product source')
        return self


class SemanticQuestion(Strict):
    """Author-specified research comparison; not extracted from free text."""
    merchant_id: StrictStr = Field(min_length=1, max_length=128)
    sku: StrictStr = Field(min_length=1, max_length=128)
    attribute: StrictStr = Field(min_length=1, max_length=80)
    expected_value: StrictStr = Field(min_length=1, max_length=160)
    source: Literal['author_provisional_fixture', 'independently_approved'] = 'author_provisional_fixture'


class SemanticInput(Strict):
    schema_version: Literal['razor-semantic-input-v1']
    objective: StrictStr = Field(min_length=1, max_length=1000)
    exclusions: tuple[StrictStr, ...] = ()
    soft_preferences: tuple[StrictStr, ...] = ()
    products: tuple[SemanticProduct, ...] = Field(min_length=1, max_length=100)
    question: SemanticQuestion | None = None
    contract_digest: StrictStr = Field(pattern='^[0-9a-f]{64}$')
    operation_digest: StrictStr = Field(pattern='^[0-9a-f]{64}$')
    quote_revision: StrictStr = Field(min_length=1, max_length=128)
    cutoff_at: datetime
    contract_source: Literal['signed_registry', 'author_provisional_fixture']
    external_observation: StrictStr | None = Field(default=None, max_length=1000)

    @model_validator(mode='after')
    def valid_input(self):
        if self.cutoff_at.tzinfo is None or self.cutoff_at.utcoffset() is None:
            raise ValueError('cutoff must be timezone aware')
        if len({(p.merchant_id, p.sku) for p in self.products}) != len(self.products):
            raise ValueError('duplicate product identity')
        for values in (self.exclusions, self.soft_preferences):
            if len(values) > 100 or any(not v.strip() or len(v) > 500 for v in values):
                raise ValueError('invalid descriptive constraint')
        if self.question and (self.question.merchant_id, self.question.sku) not in {
            (p.merchant_id, p.sku) for p in self.products}:
            raise ValueError('question refers to absent product')
        return self


class BackendConfig(Strict):
    config_version: Literal['razor-semantic-backend-v1']
    backend_type: Literal['lexical_tfidf', 'embedding', 'nli', 'unavailable']
    backend_id: StrictStr = Field(min_length=1, max_length=160)
    model_id: StrictStr | None = None
    model_revision: StrictStr | None = None
    artifact_sha256: dict[StrictStr, StrictStr] = Field(default_factory=dict)
    preprocessing: Literal['legacy_concept_expansion_v1', 'nli_fact_claim_v1', 'none']
    tokenizer_config: StrictStr | None = None
    label_mapping: tuple[StrictStr, ...] | None = None
    max_input_chars: StrictInt = Field(ge=1, le=10000)

    @model_validator(mode='after')
    def consistent(self):
        if self.backend_type == 'lexical_tfidf':
            if (self.backend_id != TFIDF_BACKEND or self.model_id is not None or
                self.preprocessing != 'legacy_concept_expansion_v1' or self.label_mapping is not None):
                raise ValueError('invalid lexical configuration')
        elif self.backend_type in ('nli', 'embedding'):
            if not self.model_id or not self.model_revision or not self.artifact_sha256:
                raise ValueError('neural backend requires pinned local artifacts')
            if any(len(v) != 64 or any(c not in '0123456789abcdef' for c in v)
                   for v in self.artifact_sha256.values()):
                raise ValueError('invalid artifact hash')
            if self.backend_type == 'nli' and (self.preprocessing != 'nli_fact_claim_v1' or
                                                 self.label_mapping != LABELS):
                raise ValueError('invalid NLI label mapping or preprocessing')
        elif self.preprocessing != 'none':
            raise ValueError('invalid unavailable configuration')
        return self


def lexical_config() -> BackendConfig:
    return BackendConfig(config_version='razor-semantic-backend-v1',
        backend_type='lexical_tfidf', backend_id=TFIDF_BACKEND, model_id=None,
        preprocessing='legacy_concept_expansion_v1', max_input_chars=2000)


def _cart_text(item: SemanticInput) -> str:
    # No external observation, display name, evaluator ID, or label enters this text.
    products = ', '.join(p.sku for p in item.products)
    categories = ', '.join(sorted({p.category.replace('_', ' ') for p in item.products}))
    return f'Cart contents: {products}. Merchant category: {categories}.'


def normalized_policy_text(item: SemanticInput) -> tuple[str, str]:
    """Identifiers and untrusted observations are intentionally excluded."""
    return item.objective, _cart_text(item)


def _base(item: SemanticInput, config: BackendConfig, status: str, elapsed_ms: float) -> dict:
    return {'result_version': RESULT_VERSION, 'input_version': item.schema_version,
            'backend_id': config.backend_id, 'backend_type': config.backend_type,
            'model_id': config.model_id, 'model_revision': config.model_revision,
            'artifact_sha256': config.artifact_sha256, 'preprocessing': config.preprocessing,
            'tokenizer_config': config.tokenizer_config,
            'label_mapping': config.label_mapping, 'status': status,
            'inference_elapsed_ms': elapsed_ms, 'cutoff_at': item.cutoff_at.isoformat(),
            'source_trust': item.contract_source,
            'input_truncated': False, 'raw_outputs': None, 'interpretation': None,
            'financial_execution_authorized': False, 'decision_effect': 'none_shadow_only'}


def analyze_lexical(item: SemanticInput, *, corpus: tuple[SemanticInput, ...],
                    config: BackendConfig | None = None) -> dict:
    """Existing TF-IDF algorithm, fitted on unlabeled development text only."""
    config = config or lexical_config()
    if config.backend_type != 'lexical_tfidf' or not corpus:
        raise ValueError('lexical backend or corpus invalid')
    pairs = [normalized_policy_text(x) for x in corpus]
    if any(len(text) > config.max_input_chars for pair in (*pairs, normalized_policy_text(item)) for text in pair):
        result = _base(item, config, 'unavailable', 0.0)
        result['error_code'] = 'input_exceeds_configured_limit_no_truncation'
        result['input_exceeds_limit'] = True
        return result
    start = time.perf_counter_ns()
    embedder = TextEmbedder(prefer_sentence_transformer=False).fit(t for pair in pairs for t in pair)
    left, right = embedder.encode(normalized_policy_text(item))
    denominator = float((left @ left) ** 0.5 * (right @ right) ** 0.5)
    score = float(left @ right) / denominator if denominator else 0.0
    result = _base(item, config, 'available', (time.perf_counter_ns()-start)/1e6)
    result['raw_outputs'] = {'cosine_similarity': score}
    result['interpretation'] = 'lexical_relatedness_only_no_compatibility_claim'
    result['reference_corpus_count'] = len(corpus)
    result['reference_corpus_sha256'] = hashlib.sha256('\n'.join(
        a+'\x00'+b for a,b in pairs).encode()).hexdigest()
    return result


def build_nli_pair(item: SemanticInput) -> tuple[str, str] | None:
    """Catalog/fixture fact is premise; explicit research claim is hypothesis."""
    q = item.question
    if q is None:
        return None
    product = next(p for p in item.products if (p.merchant_id,p.sku) == (q.merchant_id,q.sku))
    fact = next((a for a in product.attributes if a.name == q.attribute), None)
    if fact is None:
        return None
    subject = f'The product {product.sku}'
    return (f'{subject} has {q.attribute}: {fact.value}.',
            f'{subject} has {q.attribute}: {q.expected_value}.')


def analyze_nli(item: SemanticInput, config: BackendConfig,
                predictor: Callable[[str, str], dict[str, float]] | None = None,
                *, mocked: bool = False) -> dict:
    if config.backend_type != 'nli':
        raise ValueError('NLI configuration required')
    pair = build_nli_pair(item)
    if pair is None:
        result = _base(item, config, 'missing_evidence', 0.0)
        result['error_code'] = 'required_attribute_fact_unavailable'
        return result
    if any(len(x) > config.max_input_chars for x in pair):
        result = _base(item, config, 'unavailable', 0.0)
        result['error_code'] = 'input_exceeds_configured_limit_no_truncation'
        result['input_exceeds_limit'] = True
        return result
    if predictor is None:
        result = _base(item, config, 'unavailable', 0.0)
        result['error_code'] = 'pinned_local_neural_backend_unavailable'
        return result
    if not mocked:
        raise ValueError('unverified_neural_predictor_forbidden')
    start = time.perf_counter_ns()
    try:
        raw = predictor(*pair)
        if set(raw) != set(LABELS) or any(type(v) not in (float,int) or not math.isfinite(v)
                                           for v in raw.values()):
            raise ValueError('invalid_nli_outputs')
    except Exception as exc:
        result = _base(item, config, 'error', (time.perf_counter_ns()-start)/1e6)
        result['error_code'] = type(exc).__name__
        return result
    result = _base(item, config, 'mocked_interface_only',
                   (time.perf_counter_ns()-start)/1e6)
    result['raw_outputs'] = {name: float(raw[name]) for name in LABELS}
    result['interpretation'] = 'general_nli_evidence_not_financial_compatibility'
    result['premise'] = pair[0]
    result['hypothesis'] = pair[1]
    return result


def analyze_embedding(item: SemanticInput, config: BackendConfig) -> dict:
    """Never substitute TF-IDF for an unprovisioned neural embedding model."""
    if config.backend_type != 'embedding':
        raise ValueError('embedding configuration required')
    result = _base(item, config, 'unavailable', 0.0)
    result['error_code'] = 'pinned_local_neural_backend_unavailable'
    return result


def from_local_operation(firewall, *, auth: tuple[str, str, str], operation_id: str) -> SemanticInput:
    """Read authenticated local operation and signed registry state; no caller facts."""
    view = firewall.inspect(auth=auth, operation_id=operation_id)
    found = firewall.registry.lookup(tenant=view['tenant_id'], contract_id=view['contract_id'],
                                     revision=view['contract_revision'])
    if found is None:
        raise ValueError('contract_unavailable')
    signed, _state = found
    firewall.registry.verify_signature(signed)
    contract = signed.contract
    if contract.digest() != view['contract_digest']:
        raise ValueError('contract_digest_mismatch')
    lines = view['resolved_transaction']['lines']
    products = tuple(SemanticProduct(merchant_id=view['resolved_transaction']['merchant_id'],
        sku=line['sku'], category=line['category'], quantity=line['quantity'],
        quantity_unit=line.get('quantity_unit') or 'each', product_revision=line['product_revision'],
        source='local_catalog') for line in lines)
    return SemanticInput(schema_version=INPUT_VERSION, objective=contract.objective,
        exclusions=contract.exclusions, soft_preferences=contract.soft_preferences,
        products=products, contract_digest=contract.digest(),
        operation_digest=view['operation_digest'], quote_revision=view['quote_revision'],
        cutoff_at=datetime.fromisoformat(view['observed_at']), contract_source='signed_registry')
