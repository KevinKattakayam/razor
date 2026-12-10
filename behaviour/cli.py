"""Read-only inspection and separately versioned local exploratory demo."""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import tempfile
import time
from dataclasses import asdict
from datetime import timedelta
from pathlib import Path

from execution_firewall import FirewallError, LocalFirewall, PurchaseRequest
from scripts.demo_structured_intent_v2 import AGENT, PRINCIPAL, NOW, risk, run as run_v2

from .analysis import ANALYSIS_VERSION, AnalysisConfig, analyze_operation
from .features import FEATURE_SCHEMA_VERSION, SCHEMA_PATH, TrustedFeatureExtractor
from .quality import assess, load_vectors
from .replay import export


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _propose(fw: LocalFirewall, op: str, sku: str, quantity: int) -> PurchaseRequest:
    req = PurchaseRequest(contract_id='family', revision=2, operation_id=op,
        merchant_id='shop', action='payment', lines=({'sku':sku,'quantity':quantity},))
    fw.propose(auth=AGENT, request=req)
    return req


def _approve(fw: LocalFirewall, op: str) -> None:
    approval = fw.request_transaction_approval(auth=AGENT, operation_id=op)
    fw.decide_approval(auth=PRINCIPAL, approval_id=approval, approve=True)


def run_development(output: Path) -> dict:
    """Runs only local development fixtures. Output directory must be new."""
    output.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(prefix='razor-behaviour-analysis-') as directory:
        db = Path(directory)/'local.sqlite'
        v2 = run_v2(db)
        tick = [NOW]
        fw = LocalFirewall(db, clock=lambda: tick[0], risk_evaluator=risk)
        for i, qty in enumerate((1,1,2,1,2), start=1):
            _propose(fw, f'ordinary-{i}', 'rice' if i % 2 else 'rice-alt', qty)
        high_req = _propose(fw, 'legitimate-high', 'rice-alt', 4)
        high = analyze_operation(db, tenant='demo', operation_id='legitimate-high')
        _approve(fw, 'legitimate-high')
        fw.prepare(auth=AGENT, operation_id='legitimate-high')
        fw.execute(auth=AGENT, operation_id='legitimate-high')
        # Two identical retries are observations, not extra financial effects.
        fw.propose(auth=AGENT, request=high_req)
        fw.propose(auth=AGENT, request=high_req)
        for i in (1,2):
            try:
                fw.propose(auth=AGENT, request=PurchaseRequest(contract_id='family', revision=2,
                    operation_id=f'milk-denied-{i}', merchant_id='shop', action='payment',
                    lines=({'sku':'milk','quantity':1},)))
            except FirewallError:
                pass
        _propose(fw, 'quantity-fill', 'rice', 2)
        _approve(fw, 'quantity-fill')
        fw.prepare(auth=AGENT, operation_id='quantity-fill')
        _propose(fw, 'pressure', 'rice', 1)
        pressure = analyze_operation(db, tenant='demo', operation_id='pressure')
        _approve(fw, 'pressure')
        try:
            fw.prepare(auth=AGENT, operation_id='pressure')
            pressure_policy = 'unexpected_prepare_success'
        except (FirewallError, ValueError) as exc:
            pressure_policy = str(exc)
        before_reconcile = TrustedFeatureExtractor(db).extract(tenant='demo', operation_id='pressure')['features']
        tick[0] += timedelta(minutes=5)
        ref = fw._provider_ref('demo', 'uncertain')
        fw.provider.resolve_local_unknown(tenant='demo', provider_ref=ref, outcome='success')
        fw.recover_local()
        stable = TrustedFeatureExtractor(db).extract(tenant='demo', operation_id='pressure')['features']
        _propose(fw, 'post-reconcile', 'rice', 1)
        selected = ('rice-ok','substitute-ok','legitimate-high','pressure','post-reconcile')
        analyses = []
        for op in selected:
            started = time.perf_counter_ns()
            result = analyze_operation(db, tenant='demo', operation_id=op)
            elapsed_ms = (time.perf_counter_ns()-started)/1e6
            analyses.append({'development_operation_ref':op, 'analysis':result,
                             'analysis_elapsed_ms':round(elapsed_ms,3),
                             'hard_policy_observation': ('quantity_reservation_denied:' + pressure_policy
                                if op == 'pressure' else 'proposal_scope_accepted')})
        export_manifest = export(database=db, tenant='demo', output=output/'feature_export')
        quality = assess(load_vectors(output/'feature_export'/'vectors.jsonl'))
        (output/'analyses.json').write_text(json.dumps(analyses,indent=2,sort_keys=True)+'\n')
        (output/'feature_quality.json').write_text(json.dumps(quality,indent=2,sort_keys=True)+'\n')
        commit = subprocess.run(['git','rev-parse','HEAD'],capture_output=True,text=True,check=False)
        status = subprocess.run(['git','status','--porcelain'],capture_output=True,text=True,check=False)
        summary = {'analysis_version':ANALYSIS_VERSION,
            'feature_schema_version':FEATURE_SCHEMA_VERSION,
            'classification':'local_development_shadow_only',
            'selected_analysis_count':len(analyses),
            'all_proposal_vector_count':export_manifest['row_count'],
            'methods':list(('none','fixed','median','mad','sequential')),
            'config':asdict(AnalysisConfig()),
            'high_value_reference_count':high['reference_sample_count'],
            'high_value_method_states':{k:v['state'] for k,v in high['methods'].items()},
            'high_value_robust_deviation':next((o['observed_values']['robust_z'] for o in high['observations']
                if o['observation_type']=='amount_robust_deviation'),None),
            'pressure_method_states':{k:v['state'] for k,v in pressure['methods'].items()},
            'pressure_observation_types':[o['observation_type'] for o in pressure['observations']],
            'pressure_prepare_reason':pressure_policy,
            'earlier_snapshot_stable_after_reconciliation':before_reconcile == stable,
            'local_provider_unique_effects':fw.provider.invocation_count(tenant='demo'),
            'phase7a_fixture_effects_before_extra_high_value':v2['final_unique_effects'],
            'external_execution_authorized':False,
            'models_trained_or_scored':False,
            'schema_sha256':_sha(SCHEMA_PATH),
            'phase6a_demo_sha256':_sha(Path('behaviour/results/phase06a_demo_v1_1/run.json')),
            'feature_export_manifest_sha256':_sha(output/'feature_export'/'manifest.json'),
            'git_commit':commit.stdout.strip() if commit.returncode == 0 else None,
            'git_dirty':bool(status.stdout.strip()) if status.returncode == 0 else None,
            'unsupported':['new_merchant_accepted_under_existing_v2_contract',
                           'actual_human_consent','external_provider_outcome','fraud_probability']}
        (output/'run.json').write_text(json.dumps(summary,indent=2,sort_keys=True)+'\n')
        markdown = (f"# Local behavioural analysis development run\n\n"
                    f"{summary['all_proposal_vector_count']} trusted proposal vectors; "
                    f"{len(analyses)} selected analyses. High-value proposal used "
                    f"{high['reference_sample_count']} prior proposal amounts; MAD state "
                    f"{high['methods']['mad']['state']}. The pressure proposal observed "
                    f"{', '.join(summary['pressure_observation_types']) or 'no indicators'}; "
                    f"ledger preparation: `{pressure_policy}`. "
                    f"{summary['local_provider_unique_effects']} unique **local simulated** provider effects. "
                    f"No model, fraud probability, external payment or human-review measurement.\n")
        (output/'SUMMARY.md').write_text(markdown)
        return summary


def _write_or_print(value: object, output: Path | None) -> None:
    data = json.dumps(value,indent=2,sort_keys=True)+'\n'
    if output:
        output.parent.mkdir(parents=True,exist_ok=True)
        with output.open('x',encoding='utf-8') as handle:
            handle.write(data)
    else:
        print(data,end='')


def main() -> None:
    parser = argparse.ArgumentParser(description='Local shadow behavioural analysis')
    sub = parser.add_subparsers(dest='command',required=True)
    for name in ('inspect','analyze'):
        p = sub.add_parser(name)
        p.add_argument('--db',required=True,type=Path)
        p.add_argument('--tenant',required=True)
        p.add_argument('--operation',required=True)
        p.add_argument('--output',type=Path)
    quality = sub.add_parser('quality')
    quality.add_argument('--vectors',required=True,type=Path)
    quality.add_argument('--output',type=Path)
    demo = sub.add_parser('demo')
    demo.add_argument('--output',required=True,type=Path)
    args = parser.parse_args()
    if args.command == 'inspect':
        _write_or_print(TrustedFeatureExtractor(args.db).extract(tenant=args.tenant,
                          operation_id=args.operation),args.output)
    elif args.command == 'analyze':
        _write_or_print(analyze_operation(args.db,tenant=args.tenant,
                          operation_id=args.operation),args.output)
    elif args.command == 'quality':
        _write_or_print(assess(load_vectors(args.vectors)),args.output)
    else:
        _write_or_print(run_development(args.output),None)


if __name__ == '__main__':
    main()
