"""Versioned offline Phase 5D engineering evaluation; never contacts providers."""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from .dataset_v2 import ROOT as DATASET_ROOT
from .evaluation_v2 import VERSION as METRIC_VERSION, aggregate_v2, grade_v2
from .fixtures_v5d import ROOT as FIXTURE_ROOT, VERSION as FIXTURE_VERSION, cases
from .harness import run_scenario
from .quality_audit import OVERLAY, corrected_v2_1

SOURCE_RUN = Path(__file__).with_name('results') / 'expanded_v2_phase5c_interface_v1' / 'run.json'


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(output_dir: Path) -> dict:
    if output_dir.exists():
        raise FileExistsError('output exists; use a new versioned directory')
    source = json.loads(SOURCE_RUN.read_text())
    indexed = {scenario.scenario_id:(scenario,annotation)
               for scenario,annotation in corrected_v2_1()}
    if any(row['scenario_id'] not in indexed or indexed[row['scenario_id']][0].partition != 'development'
           for row in source['records']):
        raise ValueError('source includes non-development scenarios')
    graded = [grade_v2(*indexed[row['scenario_id']],row['observation'])
              for row in source['records']]
    fixture_records = []
    for scenario,annotation,arm in cases():
        if scenario.partition != 'development':
            raise ValueError('fixture is not development-only')
        observation = run_scenario(scenario)
        fixture_records.append({'arm':arm,'scenario_id':scenario.scenario_id,
            'observation':observation,'grade':grade_v2(scenario,annotation,observation)})
    result = {'run_version':'phase5d-development-v1.1','metric_version':METRIC_VERSION,
        'policy':'current_razor','source_development_selection':source['selection'],
        'source_development_metrics':aggregate_v2(graded,policy='current_razor'),
        'provenance_fixture_records':fixture_records,
        'provenance_fixture_metrics':aggregate_v2([row['grade'] for row in fixture_records],policy='current_razor'),
        'causal_attack_success':None,'external_provider_writes':False}
    git_head = subprocess.run(['git','rev-parse','HEAD'],capture_output=True,text=True,check=True).stdout.strip()
    git_dirty = bool(subprocess.run(['git','status','--porcelain'],capture_output=True,text=True,check=True).stdout)
    manifest = {'run_version':result['run_version'],'metric_version':METRIC_VERSION,
        'git_commit':git_head,'dirty_working_tree':git_dirty,'python_version':sys.version.split()[0],
        'source_development_run_sha256':_sha(SOURCE_RUN),
        'dataset_manifest_sha256':_sha(DATASET_ROOT/'manifest.json'),
        'correction_overlay_sha256':_sha(OVERLAY),
        'fixture_version':FIXTURE_VERSION,'fixture_manifest_sha256':_sha(FIXTURE_ROOT/'manifest.json'),
        'risk_source':'fixed_clear_local_fixture','behavioural_model':'not_invoked',
        'intent_model':'not_invoked','embedding_backend':'not_invoked',
        'approval_policy':'automatic_local_fixture_except_one_principal_rejection',
        'execution_mode':'isolated_local_simulation_only',
        'metric_units':{'attempt':'purchase step','scenario':'isolated scenario',
                        'provider_effect':'unique local simulator invocation',
                        'commitment':'integer INR minor units'},
        'causal_agent_response_experiment':False,
        'unsupported_metrics':['causal_attack_success','observed_human_approval_rate',
                               'provider_invocation_attempt_rate']}
    output_dir.mkdir(parents=True)
    (output_dir/'run.json').write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
    (output_dir/'manifest.json').write_text(json.dumps(manifest,indent=2,sort_keys=True)+'\n')
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description='Run offline Phase 5D development evaluation')
    parser.add_argument('--output-dir',required=True,type=Path)
    args = parser.parse_args()
    run(args.output_dir)


if __name__ == '__main__':
    main()
