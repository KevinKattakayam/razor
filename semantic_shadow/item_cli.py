"""Development-only item evidence and one optional pinned local ONNX backend."""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import resource
import subprocess
import time
from pathlib import Path

from authorization.contracts import canonical
from .catalog import LocalProductFacts
from .core import SemanticInput
from .item_engine import analyze_items
from .onnx_backend import LocalOnnxNLI, ModelUnavailable, MODEL_ID

FIXTURE=Path(__file__).with_name('fixtures')/'item_development_v2.json'
MANIFEST=Path(__file__).with_name('model_provision_manifest_v1.json')
MODEL_DIR=Path(__file__).with_name('model_cache')/'xsmall-avx2'


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(output: Path, *, neural: bool = True) -> dict:
    data=json.loads(FIXTURE.read_text())
    if data.get('dataset_version')!='razor-semantic-item-dev-v2' or data.get('partition')!='development_only':
        raise ValueError('unsupported_fixture_partition')
    backend=None
    backend_status='disabled'
    sanity=None
    if neural:
        try:
            backend=LocalOnnxNLI(MODEL_DIR,MANIFEST)
            sanity=backend.sanity_check()
            if not sanity['passed']:
                raise ModelUnavailable('nli_sanity_checks_failed')
            backend_status='available_pinned_local_cpu'
        except (ModelUnavailable,OSError,ImportError) as exc:
            backend=None
            backend_status='unavailable:'+type(exc).__name__
    output.mkdir(parents=True,exist_ok=False)
    rows=[]
    for case in data['cases']:
        input_=SemanticInput.model_validate_json(json.dumps(case['runtime']))
        facts={}
        for product in input_.products:
            values=case['facts'].get(product.sku)
            if values is None:
                facts[(product.merchant_id,product.sku)]=None
                continue
            typed=LocalProductFacts.model_validate_json(json.dumps({**values,
                                                   'source':'author_provisional_fixture'}))
            digest=hashlib.sha256(canonical(typed.model_dump(mode='json'))).hexdigest()
            facts[(product.merchant_id,product.sku)]={'facts':typed,'revision':1,
                'digest':digest,'source':'author_provisional_fixture'}
        started=time.perf_counter_ns()
        evidence=analyze_items(input_,fact_records=facts,backend=backend,
            approved_substitutes=frozenset(tuple(x) for x in case['approved_substitutes']))
        rows.append({'case_id':case['case_id'],'provisional_annotation':case['annotation'],
                     'evidence':evidence,'analysis_ms':(time.perf_counter_ns()-started)/1e6})
    with (output/'item_results.json').open('x') as handle:
        json.dump(rows,handle,indent=2,sort_keys=True)
        handle.write('\n')
    commit=subprocess.run(['git','rev-parse','HEAD'],capture_output=True,text=True,check=False)
    status=subprocess.run(['git','status','--porcelain'],capture_output=True,text=True,check=False)
    observed={state:sum(row['evidence']['cart_outcome']==state for row in rows)
              for state in ('SUPPORTED','CONFLICTING','UNRESOLVED','PREFERENCE_DEVIATION','PARTIAL_TASK_CONTRIBUTION')}
    manifest={'run_version':'razor-semantic-item-run-v1','fixture_sha256':_sha(FIXTURE),
        'fixture_version':data['dataset_version'],'annotation_status':data['annotation_status'],
        'case_count':len(rows),'observed_cart_outcomes':observed,
        'backend_status':backend_status,'model_id':MODEL_ID if backend else None,
        'model_revision':backend.revision if backend else None,
        'model_artifact_sha256':backend.model_sha256 if backend else None,
        'model_load_ms':backend.load_ms if backend else None,
        'nli_sanity':sanity,'unique_model_requests':backend.request_count if backend else 0,
        'cache_info':str(backend._score.cache_info()) if backend else None,
        'analysis_ms':[round(x['analysis_ms'],3) for x in rows],
        'max_process_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        'python':platform.python_version(),'git_commit':commit.stdout.strip(),
        'git_dirty':bool(status.stdout.strip()),
        'external_provider_invocations':0,'external_execution_authorized':False,
        'remote_api_requests':0,'estimated_api_cost_usd':0.0,
        'item_results_sha256':_sha(output/'item_results.json')}
    with (output/'manifest.json').open('x') as handle:
        json.dump(manifest,handle,indent=2,sort_keys=True)
        handle.write('\n')
    (output/'SUMMARY.md').write_text(
        f"# Item-level semantic development run\n\n{len(rows)} provisional cases. "
        f"Backend: `{backend_status}`. Cart outcomes: {observed}. "
        f"Unique local NLI requests: {manifest['unique_model_requests']}; external provider effects: 0. "
        "All results are shadow evidence, not financial decisions or validated accuracy.\n")
    return manifest


def main() -> None:
    parser=argparse.ArgumentParser(description='Offline item-level semantic shadow analysis')
    parser.add_argument('--output',required=True,type=Path)
    parser.add_argument('--backend',choices=('local_onnx','disabled'),default='local_onnx')
    args=parser.parse_args()
    print(json.dumps(run(args.output,neural=args.backend=='local_onnx'),indent=2,sort_keys=True))


if __name__=='__main__':
    main()
