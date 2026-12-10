"""Read-only offline export of proposal-time trusted feature snapshots."""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import sqlite3
import subprocess
from pathlib import Path

from .features import FEATURE_SCHEMA_VERSION, SCHEMA_PATH, TrustedFeatureExtractor


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def export(*, database: Path, tenant: str, output: Path) -> dict:
    if not database.is_file() or not tenant:
        raise ValueError('database and tenant required')
    with sqlite3.connect(f'file:{database}?mode=ro', uri=True) as db:
        proposals = db.execute('''SELECT operation_id,sequence FROM behaviour_events
            WHERE tenant=? AND event_type='operation_proposed' ORDER BY sequence''',
            (tenant,)).fetchall()
        coverage = db.execute('SELECT prior_history_unavailable FROM behaviour_meta WHERE singleton=1').fetchone()
        operation_ids = {row[0] for row in db.execute('SELECT operation_id FROM local_operations WHERE tenant=?',
                                                      (tenant,)).fetchall()}
        proposal_ids = {row[0] for row in proposals}
        missing_proposals = len(operation_ids - proposal_ids)
        reservation_ids = {row[0] for row in db.execute(
            'SELECT operation_id FROM financial_reservations WHERE tenant=?', (tenant,)).fetchall()}
        event_reservations = {row[0] for row in db.execute(
            "SELECT operation_id FROM behaviour_events WHERE tenant=? AND event_type='reservation_created'",
            (tenant,)).fetchall()}
        missing_reservations = len(reservation_ids - event_reservations)
        if not coverage[0] and (missing_proposals or missing_reservations):
            raise ValueError('journal_missing_authoritative_operation_history')
    output.mkdir(parents=True, exist_ok=False)
    extractor = TrustedFeatureExtractor(database)
    vectors = []
    index = []
    availability = []
    for number, (operation_id, sequence) in enumerate(proposals):
        snapshot = extractor.extract(tenant=tenant, operation_id=operation_id)
        vectors.append({'schema_version': FEATURE_SCHEMA_VERSION,
                        'features': snapshot['features']})
        index.append({'row': number, 'tenant': tenant, 'operation_id': operation_id,
                      'proposal_sequence': sequence})
        availability.append({'row': number, **snapshot['audit']})
    (output / 'vectors.jsonl').write_text(''.join(json.dumps(x, sort_keys=True) + '\n' for x in vectors))
    (output / 'operational_index.jsonl').write_text(''.join(json.dumps(x, sort_keys=True) + '\n' for x in index))
    (output / 'availability.jsonl').write_text(''.join(json.dumps(x, sort_keys=True) + '\n' for x in availability))
    commit = subprocess.run(['git', 'rev-parse', 'HEAD'], capture_output=True, text=True, check=False)
    status = subprocess.run(['git', 'status', '--porcelain'], capture_output=True, text=True, check=False)
    manifest = {'export_version': 'razor-behaviour-export-v1', 'schema_version': FEATURE_SCHEMA_VERSION,
                'row_count': len(vectors), 'source_classification': 'local_simulation_journal',
                'database_sha256_at_export': _hash(database), 'schema_sha256': _hash(SCHEMA_PATH),
                'python': platform.python_version(), 'sqlite': sqlite3.sqlite_version,
                'git_commit': commit.stdout.strip() if commit.returncode == 0 else None,
                'git_dirty': bool(status.stdout.strip()) if status.returncode == 0 else None,
                'labels_in_vectors': False, 'historical_layer2_compatible': False,
                'model_used': None, 'history_complete': not bool(coverage[0]),
                'missing_proposal_events': missing_proposals,
                'missing_reservation_events': missing_reservations,
                'source_coverage_limit': 'pre-journal records are unavailable; see per-row availability'}
    (output / 'manifest.json').write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n')
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description='Export proposal-time local trusted features')
    parser.add_argument('--db', required=True, type=Path)
    parser.add_argument('--tenant', required=True)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(export(database=args.db, tenant=args.tenant, output=args.output), sort_keys=True))


if __name__ == '__main__':
    main()
