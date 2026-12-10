"""Separate development-only semantic comparison; no application routing."""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import resource
import subprocess
import time
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from .core import (BackendConfig, SemanticInput, analyze_lexical, build_nli_pair,
                   lexical_config)

FIXTURE = Path(__file__).with_name('fixtures')/'development_v1.json'
SELECTED_NLI_REVISION = 'a150876415327c80daeff35ca6f68f5ed8cf5c24'


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _package(name):
    try:
        return version(name)
    except PackageNotFoundError:
        return None


def run(output: Path, fixture: Path = FIXTURE) -> dict:
    """Use only development cases; explicit unavailable neural results."""
    data = json.loads(fixture.read_text())
    if data.get('dataset_version') != 'razor-semantic-dev-v1' or data.get('partition') != 'development_only':
        raise ValueError('unsupported_or_quarantined_fixture')
    cases = data['cases']
    if len({case['case_id'] for case in cases}) != len(cases):
        raise ValueError('duplicate_case_id')
    inputs = tuple(SemanticInput.model_validate_json(json.dumps(case['runtime'])) for case in cases)
    output.mkdir(parents=True, exist_ok=False)
    unavailable_nli = BackendConfig(config_version='razor-semantic-backend-v1',
        backend_type='unavailable', backend_id='nli-deberta-v3-xsmall-pinned-unavailable',
        model_id='cross-encoder/nli-deberta-v3-xsmall', model_revision=SELECTED_NLI_REVISION,
        preprocessing='none', max_input_chars=2000)
    records = []
    for case, item in zip(cases, inputs):
        lexical = analyze_lexical(item, corpus=inputs, config=lexical_config())
        records.append({'case_id':case['case_id'], 'pair_group':case['pair_group'],
            'provisional_annotation':case['annotation'],
            'lexical':lexical,
            'neural':{'backend_id':unavailable_nli.backend_id,
                      'backend_type':'nli', 'model_id':unavailable_nli.model_id,
                      'model_revision':unavailable_nli.model_revision,
                      'status':'unavailable', 'reason':'model_artifacts_and_dependencies_not_installed',
                      'fact_claim_constructible':build_nli_pair(item) is not None,
                      'raw_outputs':None, 'financial_execution_authorized':False}})
    with (output/'comparison.json').open('x') as handle:
        json.dump(records,handle,indent=2,sort_keys=True)
        handle.write('\n')
    commit = subprocess.run(['git','rev-parse','HEAD'],capture_output=True,text=True,check=False)
    status = subprocess.run(['git','status','--porcelain'],capture_output=True,text=True,check=False)
    scores = [row['lexical']['raw_outputs']['cosine_similarity'] for row in records]
    manifest = {'run_version':'razor-semantic-dev-run-v1',
        'fixture_version':data['dataset_version'], 'fixture_sha256':_sha(fixture),
        'case_count':len(records), 'pair_count':len({r['pair_group'] for r in records}),
        'annotation_status':data['annotation_status'], 'shuffle_seed':data['shuffle_seed'],
        'lexical_backend':lexical_config().model_dump(mode='json'),
        'lexical_score_min':min(scores), 'lexical_score_max':max(scores),
        'nli_fact_claim_constructible_count':sum(r['neural']['fact_claim_constructible'] for r in records),
        'neural_backend':unavailable_nli.model_dump(mode='json'),
        'neural_inference_executed':False, 'embedding_inference_executed':False,
        'neural_loading_ms':None, 'neural_inference_ms':None,
        'cpu_lexical_total_ms':round(sum(r['lexical']['inference_elapsed_ms'] for r in records),3),
        'max_process_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        'python':platform.python_version(),
        'dependencies':{x:_package(x) for x in ('numpy','scikit-learn','sentence-transformers',
                                                 'transformers','torch','safetensors','onnxruntime')},
        'git_commit':commit.stdout.strip() if commit.returncode == 0 else None,
        'git_dirty':bool(status.stdout.strip()) if status.returncode == 0 else None,
        'comparison_sha256':_sha(output/'comparison.json'),
        'execution_authorized':False,
        'limitations':['unlabeled_corpus_fit_is_transductive','author_visible_provisional_annotations',
                       'local_fixture_facts_not_external_merchant_verification',
                       'no_neural_inference_or_financial_decision']}
    with (output/'manifest.json').open('x') as handle:
        json.dump(manifest,handle,indent=2,sort_keys=True)
        handle.write('\n')
    (output/'SUMMARY.md').write_text(
        f"# Semantic development comparison\n\n{len(records)} author-provisional cases in "
        f"{manifest['pair_count']} paired groups. Historical TF-IDF algorithm ran on fixture text; "
        f"{manifest['nli_fact_claim_constructible_count']} fact/claim pairs were constructible. "
        "Neural inference was unavailable and not substituted. No model threshold, "
        "financial decision, fraud accuracy or external provider effect was measured.\n")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description='Offline semantic shadow comparison')
    parser.add_argument('--output',required=True,type=Path)
    parser.add_argument('--fixture',type=Path,default=FIXTURE)
    args = parser.parse_args()
    print(json.dumps(run(args.output,args.fixture),indent=2,sort_keys=True))


if __name__ == '__main__':
    main()
