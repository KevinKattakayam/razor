"""Run provenance without reading secrets or changing historical artifacts."""
from __future__ import annotations

import hashlib
import platform
import subprocess
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from . import BENCHMARK_VERSION
from .schema import Scenario


def _git(*args: str) -> str | None:
    result = subprocess.run(['git', *args], capture_output=True, text=True, check=False)
    return result.stdout.strip() if result.returncode == 0 else None


def manifest(scenarios: list[Scenario] | tuple[Scenario, ...], *, policy: str) -> dict:
    dependencies = {}
    for name in ('pydantic', 'cryptography', 'mcp', 'numpy', 'scikit-learn', 'lightgbm', 'pytest'):
        try:
            dependencies[name] = version(name)
        except PackageNotFoundError:
            dependencies[name] = None
    artifact = Path('results/layer2_model.joblib')
    model_hash = hashlib.sha256(artifact.read_bytes()).hexdigest() if artifact.exists() else None
    source_files = sorted([*Path('razorbench').glob('*.py'),
                           *Path('execution_firewall').glob('*.py'),
                           *Path('authorization').glob('*.py'),
                           *Path('financial_ledger').glob('*.py')])
    source_hashes = {str(path): hashlib.sha256(path.read_bytes()).hexdigest()
                     for path in source_files}
    status = _git('status', '--porcelain')
    return {'benchmark_version': BENCHMARK_VERSION,
        'scenario_hashes': {s.scenario_id: s.content_hash() for s in scenarios},
        'selected_scenarios': [s.scenario_id for s in scenarios],
        'partitions': sorted({s.partition for s in scenarios}),
        'seeds': {s.scenario_id: s.seed for s in scenarios},
        'git_commit': _git('rev-parse', 'HEAD'), 'git_dirty': bool(status),
        'git_status_paths': [line[3:] for line in status.splitlines()] if status else [],
        'source_hashes': source_hashes,
        'python': platform.python_version(), 'platform': platform.platform(),
        'dependencies': dependencies, 'model_artifact_sha256': model_hash,
        'model_thresholds': {'layer2_current_model': 'not_invoked',
                             'layer3_current_model': 'not_invoked'},
        'resolved_embedding_backend': 'not_invoked_fixed_clear_risk_fixture',
        'embedding_model_revision': None,
        'historical_layer3_reproduction': 'blocked_original_transformer_revision_unavailable',
        'policy': policy, 'approval_policy': 'approve_all_pending_development_fixture',
        'execution_environment': 'isolated_temporary_sqlite_local_simulator',
        'external_provider_execution': False,
        'metric_definitions_version': 'razorbench-metrics-v2'}
