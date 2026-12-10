"""Explainable, read-only behavioural observations; never a payment decision."""
from __future__ import annotations

import json
import math
import sqlite3
import statistics
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from .features import FEATURE_NAMES, FEATURE_SCHEMA_VERSION, SCHEMA, TrustedFeatureExtractor

ANALYSIS_VERSION = 'razor-behaviour-analysis-v1'
METHODS = ('none', 'fixed', 'median', 'mad', 'sequential')


@dataclass(frozen=True)
class AnalysisConfig:
    """Illustrative, unvalidated development parameters; not fraud thresholds."""
    min_median_samples: int = 5
    min_mad_samples: int = 8
    velocity_attempts_1h: int = 3
    repeated_retries_24h: int = 2
    repeated_denials_24h: int = 2
    approval_requests_24h: int = 3
    budget_utilization_fraction: float = 0.8
    near_quantity_remaining_each: int = 1

    def __post_init__(self):
        for key in ('min_median_samples', 'min_mad_samples', 'velocity_attempts_1h',
                    'repeated_retries_24h', 'repeated_denials_24h',
                    'approval_requests_24h'):
            if type(getattr(self, key)) is not int or getattr(self, key) < 1:
                raise ValueError('invalid analysis count parameter')
        if self.min_mad_samples < self.min_median_samples:
            raise ValueError('MAD sample requirement below median requirement')
        if (type(self.near_quantity_remaining_each) is not int or
                self.near_quantity_remaining_each < 0):
            raise ValueError('invalid quantity parameter')
        if (not isinstance(self.budget_utilization_fraction, (int, float)) or
                isinstance(self.budget_utilization_fraction, bool) or
                not math.isfinite(self.budget_utilization_fraction) or
                not 0 < self.budget_utilization_fraction <= 1):
            raise ValueError('invalid utilization parameter')


def validate_snapshot(snapshot: dict) -> None:
    if snapshot.get('schema_version') != FEATURE_SCHEMA_VERSION:
        raise ValueError('feature_schema_mismatch')
    values = snapshot.get('features')
    audit = snapshot.get('audit')
    if not isinstance(values, dict) or tuple(values) != FEATURE_NAMES or not isinstance(audit, dict):
        raise ValueError('feature_shape_invalid')
    if audit.get('source') != 'server_observed_local_journal' or not isinstance(audit.get('history_complete'), bool):
        raise ValueError('feature_source_untrusted')
    if values['history_complete'] != int(audit['history_complete']):
        raise ValueError('history_coverage_mismatch')
    if not audit['history_complete'] and any(value is not None for name, value in values.items()
        if name not in ('proposed_amount_minor', 'history_complete')):
        raise ValueError('incomplete_history_not_null')
    try:
        datetime.fromisoformat(audit['cutoff_at'])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError('invalid_analysis_cutoff') from exc
    for spec in SCHEMA['features']:
        value = values[spec['name']]
        if value is None:
            if not spec['nullable']:
                raise ValueError('required_feature_missing')
            continue
        if spec['type'] == 'integer':
            if type(value) is not int:
                raise ValueError('feature_type_invalid:' + spec['name'])
        elif type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError('feature_type_invalid:' + spec['name'])
    if values['proposed_amount_minor'] <= 0 or values['history_complete'] not in (0, 1):
        raise ValueError('feature_value_invalid')


def _reference_amounts(path: Path, *, tenant: str, operation_id: str, audit: dict) -> tuple[list[int], int]:
    """Same point-in-time, tenant/principal/agent and currency as the current proposal."""
    with sqlite3.connect(f'file:{path}?mode=ro', uri=True) as db:
        db.row_factory = sqlite3.Row
        db.execute('BEGIN')
        proposal = db.execute('''SELECT * FROM behaviour_events WHERE tenant=? AND operation_id=?
            AND event_type='operation_proposed' ORDER BY sequence LIMIT 1''',
            (tenant, operation_id)).fetchone()
        if proposal is None or proposal['sequence'] != audit['current_proposal_sequence']:
            raise ValueError('proposal_reference_mismatch')
        current = json.loads(proposal['payload_json'])
        cutoff, sequence = audit['cutoff_at'], audit['cutoff_sequence']
        rows = db.execute('''SELECT operation_id,payload_json FROM behaviour_events
            WHERE tenant=? AND principal=? AND agent=? AND event_type='operation_proposed'
              AND (recorded_at<? OR (recorded_at=? AND sequence<?))
            ORDER BY recorded_at,sequence''',
            (tenant, proposal['principal'], proposal['agent'], cutoff, cutoff, sequence)).fetchall()
    amounts = []
    for row in rows:
        if row['operation_id'] == operation_id:
            continue
        payload = json.loads(row['payload_json'])
        if payload.get('currency') == current['currency']:
            amount = payload.get('amount_minor')
            if type(amount) is not int or amount <= 0:
                raise ValueError('invalid_reference_amount')
            amounts.append(amount)
    return amounts, len([row for row in rows if row['operation_id'] != operation_id])


def _observation(kind: str, method: str, names: tuple[str, ...], observed: dict,
                 reference: dict, count: int, explanation: str, *, limitation: str) -> dict:
    return {'observation_type': kind, 'method': method, 'feature_names': list(names),
            'observed_values': observed, 'reference_values': reference,
            'reference_sample_count': count, 'source_trust': 'server_observed_local_simulation',
            'explanation': explanation, 'limitation': limitation,
            'execution_authorized': False}


def analyze_operation(path: str | Path, *, tenant: str, operation_id: str,
                      methods: tuple[str, ...] = METHODS,
                      config: AnalysisConfig | None = None) -> dict:
    """Read-only shadow interface. No argument can override feature history or identity."""
    if not isinstance(methods, tuple) or len(set(methods)) != len(methods) or any(m not in METHODS for m in methods):
        raise ValueError('unsupported_analysis_method')
    config = config or AnalysisConfig()
    snapshot = TrustedFeatureExtractor(path).extract(tenant=tenant, operation_id=operation_id)
    validate_snapshot(snapshot)
    v = snapshot['features']
    audit = snapshot['audit']
    amounts, all_prior = (_reference_amounts(Path(path), tenant=tenant, operation_id=operation_id, audit=audit)
                          if audit['history_complete'] else ([], 0))
    if audit['history_complete'] and all_prior != v['usable_prior_operations']:
        raise ValueError('reference_history_mismatch')
    observations = []
    statuses = {}
    n = len(amounts)
    if 'none' in methods:
        statuses['none'] = {'state': 'available', 'reference_sample_count': n,
                            'reason': 'no behavioural observations by design'}
    if 'fixed' in methods:
        if not audit['history_complete']:
            statuses['fixed'] = {'state': 'unavailable', 'reason': 'pre_journal_history_unknown',
                                  'reference_sample_count': 0}
        else:
            statuses['fixed'] = {'state': 'available', 'reference_sample_count': n,
                                  'reason': 'descriptive_indicators_only'}
            ratio = v['budget_utilization_ratio']
            if ratio is not None and ratio >= config.budget_utilization_fraction:
                observations.append(_observation('budget_exposure', 'fixed',
                    ('budget_utilization_ratio','budget_committed_minor','budget_reserved_minor','budget_uncertain_minor'),
                    {k:v[k] for k in ('budget_utilization_ratio','budget_committed_minor',
                                      'budget_reserved_minor','budget_uncertain_minor')},
                    {'illustrative_fraction':config.budget_utilization_fraction}, n,
                    f"Family obligations use {ratio:.3f} of signed monetary authority.",
                    limitation='Exposure is not fraud or actual financial loss.'))
            if v['budget_uncertain_minor'] is not None and v['budget_uncertain_minor'] > 0:
                observations.append(_observation('uncertain_exposure', 'fixed',
                    ('budget_uncertain_minor',), {'budget_uncertain_minor':v['budget_uncertain_minor']},
                    {}, n, f"Local uncertain exposure is {v['budget_uncertain_minor']} INR minor units.",
                    limitation='Simulated outcome is unresolved; no external settlement is verified.'))
            qty = v['min_product_quantity_available']
            if qty is not None and qty <= config.near_quantity_remaining_each:
                observations.append(_observation('quantity_authority_pressure', 'fixed',
                    ('min_product_quantity_available',), {'min_product_quantity_available':qty},
                    {'illustrative_remaining_each':config.near_quantity_remaining_each}, n,
                    f"Minimum remaining signed product quantity is {qty} each.",
                    limitation='This is authority allocation, not physical inventory or a fraud signal.'))
            if n > 0:
                for feature, kind in (('merchant_novel','new_merchant'), ('product_novel','new_product')):
                    if v[feature] == 1:
                        observations.append(_observation(kind, 'fixed', (feature,), {feature:1},
                            {'prior_accepted_proposals':n}, n,
                            f"{kind.replace('_',' ').capitalize()} in this agent's observed proposals.",
                            limitation='Novelty alone does not imply malicious intent.'))
    if 'median' in methods:
        if not audit['history_complete']:
            statuses['median'] = {'state':'unavailable','reason':'pre_journal_history_unknown','reference_sample_count':0}
        elif n < config.min_median_samples:
            statuses['median'] = {'state':'insufficient_history','reason':'too_few_prior_proposals',
                                  'reference_sample_count':n}
        else:
            median = statistics.median(amounts)
            ratio = v['proposed_amount_minor']/median if median > 0 else None
            statuses['median'] = {'state':'available','reference_sample_count':n,
                                  'reason':'descriptive_ratio_not_probability'}
            observations.append(_observation('amount_vs_median', 'median',
                ('proposed_amount_minor',), {'proposed_amount_minor':v['proposed_amount_minor'],
                                             'ratio_to_median':ratio},
                {'median_prior_minor':median}, n,
                f"Proposed {v['proposed_amount_minor']} INR minor units versus prior median {median:g}; ratio {ratio:.3f}.",
                limitation='Prior accepted proposals are not necessarily completed purchases; ratio is not fraud probability.'))
    if 'mad' in methods:
        if not audit['history_complete']:
            statuses['mad'] = {'state':'unavailable','reason':'pre_journal_history_unknown','reference_sample_count':0}
        elif n < config.min_mad_samples:
            statuses['mad'] = {'state':'insufficient_history','reason':'too_few_prior_proposals',
                               'reference_sample_count':n}
        else:
            median = statistics.median(amounts)
            mad = statistics.median(abs(x-median) for x in amounts)
            if mad == 0:
                statuses['mad'] = {'state':'unsupported_zero_dispersion','reason':'MAD_is_zero',
                                   'reference_sample_count':n}
            else:
                z = (v['proposed_amount_minor']-median)/(1.4826*mad)
                statuses['mad'] = {'state':'available','reason':'robust_deviation_not_probability',
                                   'reference_sample_count':n}
                observations.append(_observation('amount_robust_deviation', 'mad',
                    ('proposed_amount_minor',), {'proposed_amount_minor':v['proposed_amount_minor'],
                                                 'robust_z':z},
                    {'median_prior_minor':median,'mad_prior_minor':mad,'scale_constant':1.4826}, n,
                    f"Proposed {v['proposed_amount_minor']} versus median {median:g}; MAD {mad:g}; robust deviation {z:.3f}.",
                    limitation='A descriptive robust deviation, not a calibrated probability or attack verdict.'))
    if 'sequential' in methods:
        if not audit['history_complete']:
            statuses['sequential'] = {'state':'unavailable','reason':'pre_journal_history_unknown',
                                      'reference_sample_count':0}
        else:
            statuses['sequential'] = {'state':'available','reason':'illustrative_count_indicators',
                                      'reference_sample_count':n}
            checks = (
                ('prior_unique_attempts_1h','rapid_proposals',config.velocity_attempts_1h),
                ('prior_retries_24h','repeated_idempotent_retries',config.repeated_retries_24h),
                ('prior_denials_24h','repeated_denied_operations',config.repeated_denials_24h),
                ('approval_requests_24h','approval_request_volume',config.approval_requests_24h),
            )
            for feature, kind, threshold in checks:
                value = v[feature]
                if value is not None and value >= threshold:
                    observations.append(_observation(kind, 'sequential', (feature,), {feature:value},
                        {'illustrative_count':threshold}, n,
                        f"Observed {value} {feature.replace('_',' ')} (illustrative level {threshold}).",
                        limitation='Agent-controlled attempts can inflate counts; no maliciousness conclusion.'))
    return {'analysis_version': ANALYSIS_VERSION, 'feature_schema_version': FEATURE_SCHEMA_VERSION,
            'analysis_timestamp': audit['cutoff_at'], 'source_trust': audit['source'],
            'history_available': audit['history_complete'], 'reference_sample_count': n,
            'methods': statuses, 'observations': observations,
            'parameters': asdict(config), 'features': v,
            'limitations': ['local_simulation_only','unvalidated_development_parameters',
                            'no_fraud_probability_or_universal_score'],
            'execution_authorized': False, 'decision_effect': 'none_shadow_only',
            'universal_anomaly_score': None}
