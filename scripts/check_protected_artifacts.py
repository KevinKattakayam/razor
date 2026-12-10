"""Verify available Phase 9C-derived immutable artifacts without rewriting a baseline."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / 'docs/upgrade/phase10b/immutable_from_phase09c.sha256'


def digest(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            hasher.update(chunk)
    return hasher.hexdigest()


def verify(require_all: bool = False) -> dict[str, int]:
    matched = missing = changed = 0
    for line in MANIFEST.read_text().splitlines():
        expected, name = line.split('  ', 1)
        path = ROOT / name
        if not path.is_file():
            missing += 1
        elif digest(path) == expected:
            matched += 1
        else:
            changed += 1
            print(f'MISMATCH: {name}')
    summary = {'matched': matched, 'missing': missing, 'changed': changed}
    print(summary)
    if changed or (require_all and missing):
        raise SystemExit(1)
    return summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--require-all', action='store_true', help='Fail if any local protected artifact is missing')
    arguments = parser.parse_args()
    verify(arguments.require_all)
