"""Offline Phase 6A feature demonstration; no model scoring or provider network."""
from __future__ import annotations

import argparse
import json
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pydantic import ValidationError

from behaviour import TrustedFeatureExtractor
from behaviour.replay import export
from execution_firewall import LocalFirewall, PurchaseRequest
from scripts.demo_structured_intent_v2 import (AGENT, PRINCIPAL, NOW, risk,
                                                run as run_v2)


def run() -> dict:
    with tempfile.TemporaryDirectory(prefix='razor-behaviour-demo-') as directory:
        base = Path(directory)
        path = base/'local.sqlite'
        v2 = run_v2(path)
        tick = [NOW]
        fw = LocalFirewall(path, clock=lambda: tick[0], risk_evaluator=risk)
        extractor = TrustedFeatureExtractor(path)
        cold = extractor.extract(tenant='demo', operation_id='rice-ok')['features']
        rapid = extractor.extract(tenant='demo', operation_id='three-b')['features']
        request = PurchaseRequest(contract_id='family', revision=2, operation_id='alt-large',
            merchant_id='shop', action='payment', lines=({'sku':'rice-alt','quantity':4},))
        fw.propose(auth=AGENT, request=request)
        uncertain_earlier = extractor.extract(tenant='demo', operation_id='alt-large')['features']
        approval = fw.request_transaction_approval(auth=AGENT, operation_id='alt-large')
        fw.decide_approval(auth=PRINCIPAL, approval_id=approval, approve=True)
        fw.prepare(auth=AGENT, operation_id='alt-large')
        fw.execute(auth=AGENT, operation_id='alt-large')
        fw.propose(auth=AGENT, request=request)  # observed retry, no second provider effect
        near = PurchaseRequest(contract_id='family', revision=2, operation_id='near-limit',
            merchant_id='shop', action='payment', lines=({'sku':'rice','quantity':2},))
        fw.propose(auth=AGENT, request=near)
        online = extractor.extract(tenant='demo', operation_id='near-limit')['features']
        try:
            PurchaseRequest(contract_id='family', revision=2, operation_id='fabricated',
                merchant_id='shop', action='payment', lines=({'sku':'rice','quantity':1},),
                prior_unique_attempts_24h=9999)
            fabricated_rejected = False
        except ValidationError:
            fabricated_rejected = True
        ref = fw._provider_ref('demo', 'uncertain')
        tick[0] += timedelta(minutes=5)
        fw.provider.resolve_local_unknown(tenant='demo', provider_ref=ref, outcome='success')
        fw.recover_local()
        unchanged = extractor.extract(tenant='demo', operation_id='near-limit')['features']
        later = extractor.extract(tenant='demo', operation_id='near-limit',
            cutoff_at=tick[0]+timedelta(seconds=1))['features']
        manifest = export(database=path, tenant='demo', output=base/'export')
        index = [json.loads(line) for line in (base/'export'/'operational_index.jsonl').read_text().splitlines()]
        rows = [json.loads(line) for line in (base/'export'/'vectors.jsonl').read_text().splitlines()]
        row = next(item['row'] for item in index if item['operation_id'] == 'near-limit')
        parity = rows[row]['features'] == online
        return {'classification': 'offline_local_shadow_features',
            'schema_version': 'razor-trusted-behaviour-v1',
            'feature_count': len(online), 'cold_start': {k: cold[k] for k in (
                'cold_start','prior_unique_attempts_24h','budget_available_minor')},
            'rapid_history': {k: rapid[k] for k in (
                'prior_unique_attempts_1h','seconds_since_previous_attempt',
                'proposed_vs_prior_mean_ratio')},
            'uncertain_before_later_reconciliation': {k: uncertain_earlier[k] for k in (
                'prior_commits_24h','budget_uncertain_minor')},
            'near_budget_and_quantity': {k: online[k] for k in (
                'budget_committed_minor','budget_uncertain_minor','budget_available_minor',
                'proposed_amount_minor','proposed_to_available_ratio',
                'current_product_quantity_uncertain','min_product_quantity_available',
                'prior_retries_24h','contract_revisions_7d')},
            'earlier_snapshot_unchanged_after_reconciliation': unchanged == online,
            'later_commits_24h': later['prior_commits_24h'],
            'later_uncertain_minor': later['budget_uncertain_minor'],
            'fabricated_caller_stats_rejected': fabricated_rejected,
            'online_offline_equal': parity, 'exported_rows': manifest['row_count'],
            'v2_rice_effects': v2['rice_effects'], 'v2_milk_additional_effects':
                v2['milk_effects']-v2['rice_effects'],
            'unique_local_provider_effects': fw.provider.invocation_count(tenant='demo'),
            'actual_external_execution_authorized': False,
            'model_scored': False}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    result = json.dumps(run(), indent=2, sort_keys=True) + '\n'
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open('x', encoding='utf-8') as handle:
            handle.write(result)
    else:
        print(result, end='')
