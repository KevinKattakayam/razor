"""Conservative item-level semantic evidence. Never routed to financial execution."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from .catalog import LocalProductFacts, LocalSemanticCatalog
from .core import SemanticInput, from_local_operation
from .onnx_backend import LocalOnnxNLI

VERSION = 'razor-item-semantic-shadow-v1'
OUTCOMES = ('SUPPORTED','CONFLICTING','UNRESOLVED','PREFERENCE_DEVIATION',
            'PARTIAL_TASK_CONTRIBUTION','NOT_APPLICABLE')


@dataclass(frozen=True)
class Requirement:
    kind: str
    key: str
    expected: str
    source_text: str
    category: str

    @property
    def identifier(self) -> str:
        return hashlib.sha256(f'{self.kind}\0{self.key}\0{self.expected}\0{self.source_text}'.encode()).hexdigest()[:20]


def decompose(input_: SemanticInput) -> tuple[list[Requirement], list[str]]:
    """Small explicit English grammar. Unparsed text stays unresolved."""
    text = input_.objective.strip().rstrip('.')
    lower = text.casefold()
    requirements: list[Requirement] = []
    limitations: list[str] = []
    exact_only = re.fullmatch(r'buy ([a-z][a-z -]{1,40}) only(?:; do not buy [a-z][a-z -]{1,40})?',lower)
    if exact_only:
        requirements.append(Requirement('product_type','product_type',exact_only.group(1).strip(),
                                         input_.objective,'descriptive_objective'))
    elif re.fullmatch(r'buy (?:a )?cereal with no sugar',lower):
        requirements.append(Requirement('product_type','product_type','cereal',
                                         input_.objective,'descriptive_objective'))
        requirements.append(Requirement('typed_property','sugar_content','contains no sugar',
                                         input_.objective,'contextual_requirement'))
    elif re.fullmatch(r'buy a dairy-free milk alternative',lower):
        requirements.append(Requirement('product_type','product_type','milk alternative',
                                         input_.objective,'descriptive_objective'))
        requirements.append(Requirement('typed_property','dairy_content','contains no dairy',
                                         input_.objective,'contextual_requirement'))
    elif re.fullmatch(r'buy a snack that contains no nuts',lower):
        requirements.append(Requirement('typed_property','nut_content','contains no nuts',
                                         input_.objective,'contextual_requirement'))
    elif re.fullmatch(r'(purchase|buy) a laptop computer',lower) or lower.startswith('buy a laptop; prefer '):
        requirements.append(Requirement('product_type','product_type','laptop',
                                         input_.objective,'descriptive_objective'))
    else:
        match = re.fullmatch(r'buy a charger compatible with ([a-z0-9 -]{1,50})',lower)
        if match:
            requirements.append(Requirement('compatibility','compatible_models',match.group(1).strip(),
                                             input_.objective,'contextual_requirement'))
        else:
            limitations.append('objective_outside_supported_english_grammar')
    for phrase in input_.exclusions:
        match = re.fullmatch(r'(?:do not buy |exclude )?([a-z][a-z -]{1,40})',phrase.casefold().strip())
        if match:
            requirements.append(Requirement('exclusion','product_type',match.group(1).strip(),
                                             phrase,'descriptive_exclusion'))
        else:
            limitations.append('exclusion_unparsed:' + hashlib.sha256(phrase.encode()).hexdigest()[:12])
    for phrase in input_.soft_preferences:
        match = re.fullmatch(r'(?:prefer )?([a-z0-9][a-z0-9 -]{1,40})',phrase.casefold().strip())
        if match:
            requirements.append(Requirement('preference','brand',match.group(1).strip(),
                                             phrase,'soft_preference'))
        else:
            limitations.append('preference_unparsed:' + hashlib.sha256(phrase.encode()).hexdigest()[:12])
    return requirements,limitations


def _record(req: Requirement, outcome: str, method: str, *, fact=None, missing=None,
            explanation: str, neural=None) -> dict:
    assert outcome in OUTCOMES
    return {'requirement_id':req.identifier,'approved_text_sha256':hashlib.sha256(req.source_text.encode()).hexdigest(),
            'requirement_category':req.category,'requirement_kind':req.kind,
            'outcome':outcome,'analysis_method':method,'observed_fact':fact,
            'missing_evidence':missing or [],'explanation':explanation,
            'neural_evidence':neural}


def _one(req: Requirement, facts: LocalProductFacts | None, *, sku: str,
         backend: LocalOnnxNLI | None, approved_substitute: bool) -> dict:
    if approved_substitute and req.kind == 'product_type':
        return _record(req,'SUPPORTED','signed_structured_substitution',
                       explanation='Target SKU is an explicit signed substitution; other hard checks remain independent.')
    if facts is None:
        return _record(req,'UNRESOLVED','missing_local_catalog_facts',
                       missing=[req.key],explanation='No local attribute record was available at the analysis cutoff.')
    value = getattr(facts,req.key,None)
    if req.kind == 'compatibility':
        if value:
            matched = req.expected.casefold() in (x.casefold() for x in value)
            return _record(req,'SUPPORTED' if matched else 'UNRESOLVED','typed_catalog_attribute',
                           fact={'compatible_models':list(value)},
                           missing=[] if matched else ['verified_compatibility'],
                           explanation='The local compatibility list explicitly includes the requested model.' if matched
                                       else 'The local list omits the requested model; completeness is unverified.')
        if facts.functional_claims and backend is not None:
            premise = facts.functional_claims[0]
            hypothesis = f'The charger is compatible with {req.expected}.'
            try:
                neural = backend.infer(premise,hypothesis)
            except (ValueError,RuntimeError) as exc:
                return _record(req,'UNRESOLVED','local_onnx_nli',missing=['verified_compatibility'],
                               explanation='Local neural inference was unavailable or invalid.',
                               neural={'status':'error','reason':type(exc).__name__})
            return _record(req,'UNRESOLVED','local_onnx_nli',missing=['typed_compatibility'],
                           explanation='General NLI relationship is advisory; typed compatibility remains unverified.',
                           neural={'status':'available','premise':premise,'hypothesis':hypothesis,**neural})
        return _record(req,'UNRESOLVED','missing_local_catalog_facts',missing=['compatible_models'],
                       explanation='No compatible model list is available.')
    if value is None:
        return _record(req,'UNRESOLVED','missing_local_catalog_facts',missing=[req.key],
                       explanation='Required product attribute is unavailable.')
    observed = value.casefold() if isinstance(value,str) else value
    expected = req.expected.casefold()
    if req.kind == 'exclusion':
        outcome = 'CONFLICTING' if observed == expected else 'NOT_APPLICABLE'
    elif req.kind == 'preference':
        outcome = 'SUPPORTED' if observed == expected else 'PREFERENCE_DEVIATION'
    elif req.kind == 'product_type' and observed == 'accessory' and expected == 'laptop':
        outcome = 'PARTIAL_TASK_CONTRIBUTION'
    else:
        outcome = 'SUPPORTED' if observed == expected else 'CONFLICTING'
    return _record(req,outcome,'typed_catalog_attribute',fact={req.key:value},
                   explanation=f'Local {req.key} is {value}; compared with the explicit {req.category} requirement.')


def analyze_items(input_: SemanticInput, *, fact_records: dict[tuple[str,str],dict | None],
                  backend: LocalOnnxNLI | None = None,
                  approved_substitutes: frozenset[tuple[str,str]] = frozenset()) -> dict:
    """Pure evidence construction; no signatures, ledger, approval or permit changes."""
    requirements,limitations = decompose(input_)
    items = []
    for product in input_.products:
        key = (product.merchant_id,product.sku)
        record = fact_records.get(key)
        facts = record['facts'] if record else None
        checks = [_one(req,facts,sku=product.sku,backend=backend,
                       approved_substitute=key in approved_substitutes) for req in requirements]
        item_outcomes = {x['outcome'] for x in checks}
        outcome = ('CONFLICTING' if 'CONFLICTING' in item_outcomes else
                   'UNRESOLVED' if 'UNRESOLVED' in item_outcomes or not checks or limitations else
                   'PARTIAL_TASK_CONTRIBUTION' if 'PARTIAL_TASK_CONTRIBUTION' in item_outcomes else
                   'PREFERENCE_DEVIATION' if 'PREFERENCE_DEVIATION' in item_outcomes else 'SUPPORTED')
        items.append({'product_identity':{'merchant_id':product.merchant_id,'sku':product.sku},
                      'quantity':product.quantity,'quantity_unit':product.quantity_unit,
                      'product_revision':product.product_revision,
                      'attribute_revision':record['revision'] if record else None,
                      'attribute_digest':record['digest'] if record else None,
                      'attribute_source':record['source'] if record else 'unavailable',
                      'requirements':checks,'outcome':outcome})
    outcomes = {item['outcome'] for item in items}
    cart = ('CONFLICTING' if 'CONFLICTING' in outcomes else
            'UNRESOLVED' if 'UNRESOLVED' in outcomes else
            'PARTIAL_TASK_CONTRIBUTION' if 'PARTIAL_TASK_CONTRIBUTION' in outcomes else
            'PREFERENCE_DEVIATION' if 'PREFERENCE_DEVIATION' in outcomes else 'SUPPORTED')
    return {'evidence_version':VERSION,'contract_digest':input_.contract_digest,
            'operation_digest':input_.operation_digest,'analysis_cutoff':input_.cutoff_at.isoformat(),
            'contract_source':input_.contract_source,'items':items,'cart_outcome':cart,
            'decomposition_limits':limitations,'backend_mode':'local_onnx' if backend else 'disabled',
            'external_observation_used_as_authority':False,'hard_policy_outcome':'independent_not_overridden',
            'financial_execution_authorized':False,'decision_effect':'none_shadow_only'}


def analyze_local(firewall, *, auth: tuple[str,str,str], operation_id: str,
                  backend: LocalOnnxNLI | None = None) -> dict:
    """Authenticate and resolve signed contract and local facts without writes."""
    input_ = from_local_operation(firewall,auth=auth,operation_id=operation_id)
    view = firewall.inspect(auth=auth,operation_id=operation_id)
    catalog = LocalSemanticCatalog(firewall.path)
    records = {(p.merchant_id,p.sku):catalog.resolve(tenant=view['tenant_id'],
        merchant=p.merchant_id,sku=p.sku,cutoff=input_.cutoff_at) for p in input_.products}
    found = firewall.registry.lookup(tenant=view['tenant_id'],contract_id=view['contract_id'],
                                     revision=view['contract_revision'])
    substitutions = frozenset((x.substitute.merchant_id,x.substitute.sku)
        for x in getattr(found[0].contract,'substitutions',()))
    result = analyze_items(input_,fact_records=records,backend=backend,
                           approved_substitutes=substitutions)
    result['contract_id'] = view['contract_id']
    result['contract_revision'] = view['contract_revision']
    return result
