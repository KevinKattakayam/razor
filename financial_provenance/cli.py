"""Offline, development-only banking evidence comparison."""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import resource
import subprocess
from pathlib import Path

from .engine import analyze
from .models import EvidenceCase

FIXTURE=Path(__file__).with_name('fixtures')/'banking_development_v1_1.json'
MODEL=Path(__file__).resolve().parents[1]/'semantic_shadow/model_cache/xsmall-avx2'
MODEL_MANIFEST=Path(__file__).resolve().parents[1]/'semantic_shadow/model_provision_manifest_v1.json'


def digest(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run(output: Path, *, neural: bool=True):
    source=json.loads(FIXTURE.read_text())
    if source['partition']!='development_only' or source['dataset_version']!='razor-banking-provenance-dev-v1.1':
        raise ValueError('unsupported_fixture_partition')
    backend=None; backend_status='disabled'
    if neural:
        from semantic_shadow.onnx_backend import LocalOnnxNLI, ModelUnavailable
        try:
            backend=LocalOnnxNLI(MODEL,MODEL_MANIFEST)
            backend_status='pinned_local_cpu_available'
        except (ModelUnavailable,ImportError,OSError) as exc:
            backend_status='unavailable:'+type(exc).__name__
    rows=[]
    for fixture in source['cases']:
        case=EvidenceCase.model_validate_json(json.dumps(fixture['runtime']))
        result=analyze(case,neural_backend=backend,
                       semantic_refs=tuple(fixture['semantic_refs']) if fixture['semantic_refs'] else None)
        rows.append({'case_id':fixture['case_id'],'family':fixture['family'],
                     'provisional_annotation':fixture['annotation'],'evidence':result})
    output.mkdir(parents=True,exist_ok=False)
    with (output/'results.json').open('x') as f:
        json.dump(rows,f,indent=2,sort_keys=True);f.write('\n')
    commit=subprocess.run(['git','rev-parse','HEAD'],capture_output=True,text=True,check=False)
    status=subprocess.run(['git','status','--porcelain'],capture_output=True,text=True,check=False)
    outcomes={x:sum(r['evidence']['outcome']==x for r in rows) for x in sorted({
        r['evidence']['outcome'] for r in rows})}
    manifest={'run_version':'razor-financial-provenance-run-v1.3',
        'fixture_sha256':digest(FIXTURE),'results_sha256':digest(output/'results.json'),
        'case_count':len(rows),'outcomes':outcomes,'annotation_status':source['annotation_status'],
        'model_status':backend_status,'model_revision':backend.revision if backend else None,
        'model_artifact_sha256':backend.model_sha256 if backend else None,
        'model_load_ms':backend.load_ms if backend else None,
        'local_neural_requests':backend.request_count if backend else 0,
        'max_process_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        'external_ai_requests':0,'external_provider_invocations':0,
        'actual_external_execution_authorized':False,
        'git_commit':commit.stdout.strip(),'git_dirty':bool(status.stdout.strip()),
        'python':platform.python_version()}
    with (output/'manifest.json').open('x') as f:
        json.dump(manifest,f,indent=2,sort_keys=True);f.write('\n')
    (output/'SUMMARY.md').write_text('# Banking provenance development run\n\n'
        f'{len(rows)} author-provisional offline cases. Outcomes: {outcomes}. '
        f'Actual local neural requests: {manifest["local_neural_requests"]}; '
        'external financial provider invocations: 0. No fraud accuracy or causal attack claim.\n')
    return manifest


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--output',required=True,type=Path)
    p.add_argument('--backend',choices=('local_onnx','disabled'),default='local_onnx')
    args=p.parse_args()
    print(json.dumps(run(args.output,neural=args.backend=='local_onnx'),indent=2,sort_keys=True))


if __name__=='__main__': main()
