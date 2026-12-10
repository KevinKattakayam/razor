"""Frontend-serving and browser security boundary regressions for Phase 10B."""
import base64
import secrets
from pathlib import Path

from fastapi.testclient import TestClient
import requests

from main import app
from scripts.phase09c_fixture import provision, application


ROOT = Path(__file__).resolve().parents[1]


def test_operations_workspace_and_original_console_stay_distinct(monkeypatch):
    monkeypatch.setenv('CONSOLE_USERNAME', 'phase10b')
    monkeypatch.setenv('CONSOLE_PASSWORD', 'isolated-test-password')
    auth = {'Authorization': 'Basic ' + base64.b64encode(b'phase10b:isolated-test-password').decode()}
    with TestClient(app) as client:
        assert client.get('/razor.html').status_code == 401
        landing = client.get('/', headers=auth, follow_redirects=False)
        assert landing.status_code == 307 and landing.headers['location'] == '/razor.html'
        assert 'RAZOR' in client.get('/razor.html', headers=auth).text
        assert 'Original A6' in client.get('/razor.html', headers=auth).text
        assert client.get('/index.html', headers=auth).status_code == 200


def test_interactive_ui_keeps_credentials_scoped_and_untrusted_text_inert():
    source = (ROOT / 'console/razor.js').read_text()
    assert 'textContent' in source
    assert 'innerHTML' not in source
    assert 'localStorage' not in source and 'sessionStorage' not in source
    assert "'/v1/local/" in source
    assert 'expected_evidence_digest' in source
    assert 'expected_version' in source
    assert 'actual_external_execution_authorized' not in source or 'false' in source


def test_no_browser_path_to_external_payment_or_dispute_write():
    source = (ROOT / 'console/razor.js').read_text()
    assert 'api.razorpay.com' not in source
    assert '/api/disputes/' not in source
    assert '/api/mandates/' not in source
    assert 'reservation-recovery' in source
    assert 'invoice-payments' in source


def test_proposal_choices_are_scoped_and_read_only(tmp_path):
    fixture = provision(tmp_path)
    with application(fixture) as (url, recorded):
        agent = requests.get(url + '/v1/local/agent/proposal-options',
            auth=(fixture.agent[0] + '/' + fixture.agent[1], fixture.agent[2]), timeout=5)
        assert agent.status_code == 200
        data = agent.json()
        assert data['source'] == 'LOCAL_TRUSTED_FIXTURE'
        assert data['invoices'][0]['obligation_id'] == 'inv-1'
        assert data['invoices'][0]['amount_minor'] == 10000
        assert data['invoices'][0]['matching_contracts'] == [{'contract_id': 'invoices', 'revision': 1}]
        principal = requests.get(url + '/v1/local/agent/proposal-options',
            auth=(fixture.principal[0] + '/' + fixture.principal[1], fixture.principal[2]), timeout=5)
        assert principal.status_code == 403
        assert all(row['path'] != '/v1/local/agent/proposal-options' or row['method'] == 'GET' for row in recorded)


def test_catalog_choices_respect_signed_scope_and_identity(tmp_path):
    fixture = provision(tmp_path)
    fixture.fw.catalog.provision_product(tenant='tenant', merchant='office-shop',
        sku='unapproved', category='office', price_minor=1000)
    stranger = ('tenant', 'other-agent', secrets.token_urlsafe(32))
    fixture.fw.identities.provision(tenant='tenant', subject=stranger[1], role='agent',
        principal='other-person', secret=stranger[2])
    with application(fixture) as (url, _):
        endpoint = url + '/v1/local/agent/catalog-options'
        def get(auth):
            return requests.get(endpoint, auth=(auth[0] + '/' + auth[1], auth[2]), timeout=5)
        result = get(fixture.agent)
        assert result.status_code == 200
        assert result.json()['options'] == [{
            'contract_id': 'purchase-budget', 'revision': 1, 'operation_id': 'purchase-1',
            'merchant_id': 'office-shop', 'sku': 'paper', 'category': 'office',
            'unit_price_minor': 1000, 'quantity': 1, 'total_minor': 1000,
            'currency': 'INR', 'beneficiary_id': 'shop-payee', 'purpose': 'Buy office paper',
            'product_revision': 1, 'obligation_revision': 1}]
        assert get(fixture.principal).status_code == 403
        assert get(stranger).json()['options'] == []
