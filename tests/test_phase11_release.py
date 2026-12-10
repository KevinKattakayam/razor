"""Local release boundaries; every test uses temporary stores."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import main
from scripts.run_demo import prepare


def test_launcher_provisions_once_and_reuse_preserves_records(tmp_path):
    root = tmp_path / 'demo'
    prepare(root, reuse=False)
    identity = json.loads((root / 'principal.json').read_text())
    assert identity['subject'] == 'person'
    assert (root / 'console.json').stat().st_mode & 0o077 == 0
    before = (root / 'local.sqlite').read_bytes()
    assert prepare(root, reuse=True) == root
    assert (root / 'local.sqlite').read_bytes() == before
    with pytest.raises(FileExistsError):
        prepare(root, reuse=False)
    with pytest.raises(ValueError):
        prepare(tmp_path, reuse=True)


def test_readiness_distinguishes_liveness_and_local_database(tmp_path, monkeypatch):
    monkeypatch.setattr(main, 'AUDIT_DB', tmp_path / 'audit.sqlite')
    monkeypatch.setenv('CONSOLE_USERNAME', 'release-check')
    monkeypatch.setenv('CONSOLE_PASSWORD', 'not-a-default-password')
    monkeypatch.setenv('RAZOR_ENABLE_LOCAL_SIMULATION', '1')
    monkeypatch.setenv('RAZOR_LOCAL_FIREWALL_DB', str(tmp_path / 'missing.sqlite'))
    with TestClient(main.app) as client:
        assert client.get('/health').json()['scope'] == 'process_liveness_only'
        result = client.get('/v1/readiness', auth=('release-check', 'not-a-default-password'))
        assert result.status_code == 503
        assert result.json()['local_simulator']['status'] == 'unavailable'
        path = tmp_path / 'local.sqlite'
        import sqlite3
        with sqlite3.connect(path) as db:
            db.execute('CREATE TABLE sentinel (value INTEGER)')
        monkeypatch.setenv('RAZOR_LOCAL_FIREWALL_DB', str(path))
        assert client.get('/v1/readiness', auth=('release-check', 'not-a-default-password')).status_code == 503
        with sqlite3.connect(path) as db:
            db.execute('CREATE TABLE local_operations (operation_id TEXT)')
        result = client.get('/v1/readiness', auth=('release-check', 'not-a-default-password'))
        assert result.status_code == 200
        assert result.json()['optional_neural_inference'] == 'not_probed'
        assert result.json()['external_provider_writes'] == 'disabled'


def test_legacy_console_has_no_external_runtime_assets():
    from pathlib import Path
    html = (Path(__file__).resolve().parents[1] / 'console/index.html').read_text()
    assert 'fonts.googleapis.com' not in html
    assert 'fonts.gstatic.com' not in html
    assert 'src="http' not in html and 'href="http' not in html
