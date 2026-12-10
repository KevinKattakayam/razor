"""Descriptive feature quality screen for small development-only exports."""
from __future__ import annotations

import json
import math
import statistics
from pathlib import Path

from .features import FEATURE_NAMES, FEATURE_SCHEMA_VERSION, SCHEMA


def load_vectors(path: str | Path) -> list[dict]:
    rows = []
    for line in Path(path).read_text().splitlines():
        row = json.loads(line)
        if set(row) != {'schema_version','features'} or row['schema_version'] != FEATURE_SCHEMA_VERSION:
            raise ValueError('unexpected_feature_export_shape')
        values = row['features']
        if not isinstance(values, dict) or set(values) != set(FEATURE_NAMES):
            raise ValueError('feature_schema_mismatch')
        for spec in SCHEMA['features']:
            value = values[spec['name']]
            if value is None:
                if not spec['nullable']:
                    raise ValueError('required_feature_missing')
                continue
            if spec['type'] == 'integer' and type(value) is not int:
                raise ValueError('invalid_feature_type')
            if spec['type'] == 'number' and (type(value) not in (int,float) or not math.isfinite(value)):
                raise ValueError('invalid_feature_type')
        rows.append(values)
    return rows


def _expected(name: str) -> str:
    if name in ('cold_start','history_complete','merchant_novel','product_novel'):
        return '0 or 1 (nullable where schema permits)'
    if name in ('budget_available_minor','min_product_quantity_available'):
        return 'integer; may be negative after a reduced signed ceiling'
    if name == 'proposed_amount_minor':
        return 'positive integer INR minor units'
    return 'nonnegative numeric when available'


def _reliability(name: str) -> tuple[str, str]:
    if name in ('cold_start','history_complete','usable_prior_operations','history_age_seconds'):
        return 'journal coverage metadata', 'not an anomaly signal'
    if name.startswith('budget_') or name.startswith('current_product_quantity_') or name == 'min_product_quantity_available':
        return 'local signed authority plus ledger journal', 'privileged DB/host control; local simulation only'
    if name == 'proposed_amount_minor':
        return 'server-resolved local catalog proposal', 'agent selects products; external merchant facts unverified'
    if name.startswith('approval_') or name.startswith('contract_'):
        return 'local approval or authorization journal', 'agent can request approvals; revision can be legitimate'
    if name in ('merchant_novel','product_novel','distinct_merchants_7d','distinct_products_7d',
                'repeated_product_attempts_7d'):
        return 'local catalog proposal journal', 'agent selects merchant/products; novelty is not fraud'
    return 'authenticated agent attempt journal', 'agent can create or replay attempts; descriptive only'


def assess(vectors: list[dict]) -> dict:
    """No labels, fitting, threshold search or held-out data are used."""
    n = len(vectors)
    matrix = []
    for spec in SCHEMA['features']:
        name = spec['name']
        present = [row[name] for row in vectors if row[name] is not None]
        distinct = len(set(present))
        source, risk = _reliability(name)
        cold = sorted({row[name] for row in vectors if row.get('cold_start') == 1
                       and row[name] is not None})
        matrix.append({'name': name, 'type': spec['type'], 'unit': spec['unit'],
            'expected_range': _expected(name),
            'observed_min': min(present) if present else None,
            'observed_max': max(present) if present else None,
            'observed_nonmissing': len(present), 'missing_count': n-len(present),
            'missing_fraction': (n-len(present))/n if n else None,
            'distinct_nonmissing': distinct,
            'constant_in_sample': bool(present and distinct == 1),
            'near_constant_in_sample': bool(n >= 10 and present and
                max(present.count(x) for x in set(present))/len(present) >= .9),
            'cold_start_observed_values': cold,
            'source_reliability': source, 'manipulation_or_interpretation_limit': risk,
            'suitability': ('unavailable_in_sample' if not present else
                            'reliability_only' if name in ('cold_start','history_complete',
                                                           'usable_prior_operations','history_age_seconds') else
                            'descriptive_only')})
    related = []
    # Pairwise correlations are an inspection aid only. On these tiny correlated
    # fixtures they do not justify feature selection or an independence claim.
    for i, left in enumerate(FEATURE_NAMES):
        for right in FEATURE_NAMES[i+1:]:
            pairs = [(row[left],row[right]) for row in vectors
                     if row[left] is not None and row[right] is not None]
            if len(pairs) < 5 or len({a for a,b in pairs}) < 2 or len({b for a,b in pairs}) < 2:
                continue
            x, y = zip(*pairs)
            corr = statistics.correlation(x,y)
            if abs(corr) >= .95:
                related.append({'left':left,'right':right,'pearson_r':round(corr,4),
                                'paired_rows':len(pairs)})
    related.sort(key=lambda item: (-abs(item['pearson_r']), item['left'], item['right']))
    return {'quality_version':'razor-behaviour-quality-v1',
            'feature_schema_version':FEATURE_SCHEMA_VERSION,
            'development_vector_count':n, 'feature_count':len(FEATURE_NAMES),
            'feature_matrix':matrix,
            'strongly_related_pairs_descriptive_only':related[:30],
            'total_pairs_at_absolute_r_ge_0_95':len(related),
            'limitations':['tiny_author_visible_local_fixture','no_population_representativeness',
                           'correlation_does_not_imply_redundancy_or_causation']}
