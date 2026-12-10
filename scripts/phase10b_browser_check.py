"""Drive the real local UI through Chrome DevTools; creates only isolated fixtures."""
import argparse
import base64
import hashlib
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from websockets.sync.client import connect

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.phase09c_fixture import provision, application
import main


class Browser:
    def __init__(self, ws):
        self.ws = ws
        self.sequence = 0
        self.errors = []
        self.font_failures = 0

    def call(self, method, params=None):
        self.sequence += 1
        expected = self.sequence
        self.ws.send(json.dumps({'id': expected, 'method': method, 'params': params or {}}))
        while True:
            response = json.loads(self.ws.recv(timeout=15))
            if response.get('method') == 'Network.loadingFailed' and response.get('params', {}).get('type') == 'Font':
                self.font_failures += 1
            elif response.get('method') in ('Runtime.exceptionThrown', 'Network.loadingFailed') or (
                response.get('method') == 'Runtime.consoleAPICalled' and response.get('params', {}).get('type') == 'error'):
                self.errors.append(response)
            if response.get('id') == expected:
                if 'error' in response:
                    raise RuntimeError(response['error'])
                return response.get('result', {})

    def js(self, source):
        result = self.call('Runtime.evaluate', {'expression': source, 'awaitPromise': True,
                                                'returnByValue': True})
        if 'exceptionDetails' in result:
            raise RuntimeError(result['exceptionDetails'].get('text', 'browser exception'))
        return result.get('result', {}).get('value')

    def until(self, expression, timeout=15):
        end = time.time() + timeout
        while time.time() < end:
            value = self.js(expression)
            if value:
                return value
            time.sleep(.15)
        state = self.js("({identity:document.querySelector('#identity')?.textContent,connectError:document.querySelector('#connect-error')?.textContent,contentEnd:document.querySelector('#content')?.textContent?.slice(-1200),toast:document.querySelector('#toast')?.textContent,dialog:document.querySelector('#connect')?.open,user:document.querySelector('#local-user')?.value,secretLength:document.querySelector('#local-secret')?.value.length,formValid:document.querySelector('#connect-form')?.checkValidity()})")
        raise AssertionError(f'Browser did not reach expected state: {expression}; state={state}; errors={len(self.errors)}')

    def shot(self, path, width, height):
        self.call('Emulation.setDeviceMetricsOverride', {'width': width, 'height': height,
                  'deviceScaleFactor': 1, 'mobile': width < 600})
        encoded = self.call('Page.captureScreenshot', {'format': 'png'})['data']
        path.write_bytes(base64.b64decode(encoded))


def run(output):
    output.mkdir(parents=True, exist_ok=True)
    os.environ['CONSOLE_USERNAME'] = 'browser-operator'
    console_password = secrets.token_urlsafe(28)
    os.environ['CONSOLE_PASSWORD'] = console_password
    with tempfile.TemporaryDirectory(prefix='razor-phase10b-') as tmp:
        fixture = provision(Path(tmp))
        assert fixture.fw.integration is None, 'Browser fixture must have no external payout runtime'
        original_audit, original_demo = main.AUDIT_DB, main.CONSOLE_STATE_PATH
        protected_hashes = {path: hashlib.sha256(path.read_bytes()).hexdigest()
                            for path in (original_audit, original_demo) if path.exists()}
        main.AUDIT_DB = Path(tmp) / 'legacy-audit.sqlite'
        main.CONSOLE_STATE_PATH = Path(tmp) / 'legacy-demo-state.json'
        try:
          with application(fixture) as (url, requests):
            profile = Path(tmp) / 'chrome'
            chrome = subprocess.Popen(['google-chrome', '--headless=new', '--no-sandbox',
                '--disable-gpu', '--disable-dev-shm-usage', '--remote-allow-origins=*',
                '--remote-debugging-port=0', f'--user-data-dir={profile}', 'about:blank'],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                port_file = profile / 'DevToolsActivePort'
                for _ in range(100):
                    if port_file.exists():
                        break
                    if chrome.poll() is not None:
                        raise RuntimeError('Chrome exited before DevTools startup')
                    time.sleep(.1)
                port = port_file.read_text().splitlines()[0]
                pages = json.load(urllib.request.urlopen(f'http://127.0.0.1:{port}/json/list'))
                page = next(p for p in pages if p['type'] == 'page')
                with connect(page['webSocketDebuggerUrl'], origin='http://localhost') as ws:
                    browser = Browser(ws)
                    browser.call('Page.enable')
                    browser.call('Runtime.enable')
                    browser.call('Network.enable')
                    console_basic = base64.b64encode(f'browser-operator:{console_password}'.encode()).decode()
                    browser.call('Network.setExtraHTTPHeaders', {'headers': {'Authorization': 'Basic ' + console_basic}})
                    browser.call('Page.navigate', {'url': url + '/razor.html'})
                    browser.until("document.querySelector('#connect')?.open === true")
                    browser.call('Network.setExtraHTTPHeaders', {'headers': {}})
                    browser.js('window.confirm=()=>true')
                    def identity(auth):
                        user = auth[0] + '/' + auth[1]
                        browser.js("document.querySelector('#local-user').value=" + json.dumps(user))
                        browser.js("document.querySelector('#local-secret').value=" + json.dumps(auth[2]))
                        browser.js("document.querySelector('#connect-submit').click()")
                        browser.until("document.querySelector('#identity')?.textContent.includes('" + user + "') && !document.querySelector('#connect')?.open && document.querySelector('#content .grid') !== null && !document.querySelector('#content')?.inert")
                    def switch(auth):
                        browser.js("document.querySelector('#signout').click()")
                        browser.until("document.querySelector('#connect')?.open === true")
                        identity(auth)
                    def nav(name):
                        browser.js("document.querySelector('[data-page=\"" + name + "\"]').click()")
                        browser.until("document.querySelector('#title')?.textContent.length > 0 && !document.querySelector('#content .loading') && !document.querySelector('#content')?.inert")
                    def click_text(label):
                        expression = "Array.from(document.querySelectorAll('#content button')).find(x=>x.textContent===" + json.dumps(label) + ")?.click()"
                        browser.js(expression)
                    identity(fixture.agent)
                    agent_basic = base64.b64encode(f'{fixture.agent[0]}/{fixture.agent[1]}:{fixture.agent[2]}'.encode()).decode()
                    wrong_role_status = browser.js("fetch('/v1/local/principal/pending-approvals',{headers:{Authorization:'Basic " + agent_basic + "'}}).then(r=>r.status)")
                    assert wrong_role_status == 403, 'Server accepted agent access to principal queue'
                    nav('operations')
                    browser.until("document.querySelector('#content')?.textContent.includes('Use selected invoice')")
                    click_text('Use selected invoice')
                    browser.until("document.querySelector('#toast')?.textContent.includes('Trusted invoice')")
                    browser.until("document.querySelector('#content')?.textContent.includes('Request signed contract approval')")
                    click_text('Request signed contract approval')
                    browser.until("document.querySelector('#toast')?.textContent.includes('approval requested')")
                    switch(fixture.principal)
                    nav('approvals')
                    browser.until("document.querySelector('#content')?.textContent.includes('contract')")
                    browser.js("document.querySelector('#content tr[tabindex]')?.click()")
                    browser.until("document.querySelector('#content')?.textContent.includes('Approve exact snapshot')")
                    browser.shot(output / 'contract-approval-1366x768.png', 1366, 768)
                    click_text('Approve exact snapshot')
                    browser.until("document.querySelector('#toast')?.textContent.includes('approved')")
                    switch(fixture.agent)
                    nav('operations')
                    browser.js("document.querySelector('.form-grid button[type=submit]')?.click()")
                    browser.until("document.querySelector('#toast')?.textContent.includes('Proposal recorded')")
                    browser.until("document.querySelector('#content')?.textContent.includes('Request principal approval')")
                    click_text('Request principal approval')
                    browser.until("document.querySelector('#toast')?.textContent.includes('Approval requested')")
                    switch(fixture.principal)
                    nav('approvals')
                    browser.js("document.querySelector('#content tr[tabindex]')?.click()")
                    browser.until("document.querySelector('#content')?.textContent.includes('Approve exact snapshot')")
                    browser.shot(output / 'principal-approval-1366x768.png', 1366, 768)
                    click_text('Approve exact snapshot')
                    browser.until("document.querySelector('#toast')?.textContent.includes('approved')")
                    switch(fixture.agent)
                    nav('operations')
                    browser.js("document.querySelector('#content tr[tabindex]')?.click()")
                    browser.until("document.querySelector('#content')?.textContent.includes('Prepare reservation')")
                    click_text('Prepare reservation')
                    browser.until("document.querySelector('#content')?.textContent.includes('Execute local simulation')")
                    click_text('Execute local simulation')
                    browser.until("document.querySelector('#content')?.textContent.includes('COMMITTED')")
                    operation_id = browser.js("document.querySelector('#content tr[tabindex] td')?.textContent")
                    viewport_overflow = {}
                    for width, height in [(1366, 768), (1920, 1080), (768, 1024), (390, 844)]:
                        browser.shot(output / f'operations-{width}x{height}.png', width, height)
                        viewport_overflow[str(width)] = browser.js('document.documentElement.scrollWidth > innerWidth')
                    browser.js("document.querySelector('.form-grid button[type=submit]').click()")
                    browser.until("document.querySelector('#toast')?.textContent.includes('invoice_already_allocated_or_settled')")
                    browser.shot(output / 'duplicate-denied-1366x768.png', 1366, 768)
                    expected_denial = {'path': '/v1/local/invoice-payments', 'status': 403,
                        'reason': 'invoice_already_allocated_or_settled'}
                    browser.until("document.querySelector('#content')?.textContent.includes('Use selected product')")
                    browser.js("Array.from(document.querySelectorAll('#content h2')).find(x=>x.textContent==='Trusted local choices')?.scrollIntoView()")
                    browser.shot(output / 'catalog-selector-1366x768.png', 1366, 768)
                    click_text('Use selected product')
                    browser.until("document.querySelector('#toast')?.textContent.includes('Bound product')")
                    click_text('Request signed contract approval')
                    browser.until("document.querySelector('#toast')?.textContent.includes('approval requested')")
                    switch(fixture.principal)
                    nav('approvals')
                    browser.js("document.querySelector('#content tr[tabindex]')?.click()")
                    browser.until("document.querySelector('#content')?.textContent.includes('Approve exact snapshot')")
                    click_text('Approve exact snapshot')
                    browser.until("document.querySelector('#toast')?.textContent.includes('approved')")
                    switch(fixture.agent)
                    nav('operations')
                    browser.until("document.querySelector('#content')?.textContent.includes('Use selected product')")
                    click_text('Use selected product')
                    browser.js("document.querySelector('.form-grid button[type=submit]').click()")
                    browser.until("document.querySelector('#toast')?.textContent.includes('Proposal recorded')")
                    browser.until("document.querySelector('#content')?.textContent.includes('Request principal approval')")
                    click_text('Request principal approval')
                    browser.until("document.querySelector('#toast')?.textContent.includes('Approval requested')")
                    switch(fixture.principal)
                    nav('approvals')
                    browser.js("document.querySelector('#content tr[tabindex]')?.click()")
                    browser.until("document.querySelector('#content')?.textContent.includes('Approve exact snapshot')")
                    click_text('Approve exact snapshot')
                    browser.until("document.querySelector('#toast')?.textContent.includes('approved')")
                    switch(fixture.agent)
                    nav('operations')
                    browser.js("Array.from(document.querySelectorAll('#content tr[tabindex]')).find(x=>x.textContent.includes('purchase-1'))?.click()")
                    browser.until("document.querySelector('#content')?.textContent.includes('Prepare reservation')")
                    click_text('Prepare reservation')
                    browser.until("document.querySelector('#content')?.textContent.includes('Execute local simulation')")
                    browser.js("window.__originalFetch=window.fetch;window.fetch=(...args)=>{if(String(args[0]).endsWith('/execute')){window.fetch=window.__originalFetch;return Promise.reject(new TypeError('isolated transport failure'))}return window.__originalFetch(...args)}")
                    click_text('Execute local simulation')
                    browser.until("document.querySelector('#toast')?.textContent.includes('Write outcome unknown')")
                    browser.until("document.querySelector('#content')?.textContent.includes('PREPARED')")
                    with fixture.fw._db() as db:
                        assert db.execute("SELECT count(*) FROM simulated_provider_ops").fetchone()[0] == 1, 'Transport failure created an extra financial effect'
                    click_text('Execute local simulation')
                    browser.until("document.querySelector('#content')?.textContent.includes('COMMITTED')")
                    browser.js("Array.from(document.querySelectorAll('#content tr[tabindex]')).find(x=>x.textContent.includes('purchase-1'))?.scrollIntoView()")
                    browser.shot(output / 'catalog-purchase-1366x768.png', 1366, 768)
                    browser.js("(()=>{const f=document.querySelector('#content .form-grid'),i=f.querySelectorAll('input');f.querySelector('select').value='PURCHASE';f.querySelector('select').dispatchEvent(new Event('change'));i[0].value='unauthorized-purchase';i[1].value='invoices';i[2].value='1';i[3].value='paper';i[4].value='office-shop';i[5].value='1';f.querySelector('button[type=submit]').click()})()")
                    browser.until("document.querySelector('#toast')?.textContent.includes('authorization_restrictive')")
                    unauthorized_purchase_denied = any(r['path'] == '/v1/local/operations' and r['method'] == 'POST' and r.get('status') == 403 for r in requests)
                    assert unauthorized_purchase_denied, 'Browser purchase outside signed operation scope was accepted'
                    switch(fixture.investigator)
                    nav('cases')
                    browser.until("document.querySelector('#content .form-grid input') !== null")
                    browser.js("document.querySelector('#content .form-grid input').value=" + json.dumps(operation_id))
                    browser.js("document.querySelectorAll('#content .form-grid input')[1].value='Review local payment evidence'")
                    click_text('Open investigation')
                    browser.until("document.querySelector('#content tr[tabindex]') !== null")
                    browser.js("document.querySelector('#content tr[tabindex]').click()")
                    browser.until("document.querySelector('#content')?.textContent.includes('Generate evidence package')")
                    click_text('Generate evidence package')
                    browser.until("document.querySelector('#content')?.textContent.includes('Export package JSON')")
                    browser.until("document.querySelector('#content')?.textContent.includes('\"valid\": true')")
                    browser.shot(output / 'investigation-1366x768.png', 1366, 768)
                    browser.js("Array.from(document.querySelectorAll('#content h2')).find(x=>x.textContent.startsWith('Package '))?.scrollIntoView()")
                    browser.shot(output / 'evidence-package-1366x768.png', 1366, 768)
                    legacy_start = len(requests)
                    target_request = urllib.request.Request(f'http://127.0.0.1:{port}/json/new?about:blank', method='PUT')
                    legacy_target = json.load(urllib.request.urlopen(target_request))
                    with connect(legacy_target['webSocketDebuggerUrl'], origin='http://localhost') as legacy_ws:
                        legacy = Browser(legacy_ws)
                        legacy.call('Page.enable'); legacy.call('Runtime.enable'); legacy.call('Network.enable')
                        legacy.call('Network.setExtraHTTPHeaders', {'headers': {'Authorization': 'Basic ' + console_basic}})
                        legacy.call('Page.navigate', {'url': url + '/index.html'})
                        legacy.until("document.title.includes('Agent Transaction Risk Layer')")
                        legacy_visible = legacy.js("document.body.textContent.includes('Intent can still be hijacked')")
                        legacy.js('window.confirm=()=>true')
                        legacy.until("document.querySelectorAll('#feed-body tr[data-id]').length > 0")
                        legacy.js("document.querySelector('#run-a6').click()")
                        legacy.until("document.querySelector('.step[data-step=\"4\"] .step-result')?.textContent.includes('recommend escalation')", timeout=12)
                        legacy_outcomes = [legacy.js(f"document.querySelector('.step[data-step=\"{n}\"] .step-result')?.textContent") for n in range(1, 5)]
                        legacy.js("document.querySelector('[data-contest]')?.click()")
                        legacy.until("document.querySelector('#feed-body')?.textContent.includes('pending review')")
                        legacy_action_recorded = main.CONSOLE_STATE_PATH.exists() and bool(json.loads(main.CONSOLE_STATE_PATH.read_text()).get('actions'))
                        legacy.shot(output / 'legacy-a6-1366x768.png', 1366, 768)
                        browser.errors.extend(legacy.errors)
                        browser.font_failures += legacy.font_failures
                    with fixture.fw._db() as db:
                        counts = {'committed': db.execute("SELECT count(*) FROM local_operations WHERE state='COMMITTED'").fetchone()[0],
                                  'successful_local_effects': db.execute("SELECT count(*) FROM simulated_provider_ops WHERE outcome='success'").fetchone()[0]}
                    report = {'browser_workflow': 'agent -> separate principal contract and transaction approvals -> invoice and catalog proposals -> reservation and local simulated execution',
                              'counts': counts, 'external_provider_requests': 0,
                              'browser_errors': len(browser.errors),
                              'external_font_load_failures': browser.font_failures,
                              'browser_error_types': [e.get('method') + ':' + str(e.get('params', {}).get('type', e.get('params', {}).get('errorText', ''))) for e in browser.errors],
                              'http_requests': len(requests),
                              'legacy_a6_console_visible': legacy_visible,
                              'legacy_a6_outcomes': legacy_outcomes,
                              'legacy_local_action_recorded': legacy_action_recorded,
                              'wrong_role_server_status': wrong_role_status,
                              'unauthorized_purchase_denied': unauthorized_purchase_denied,
                              'purchase_transport_failure': 'unknown outcome shown; same operation ID remained PREPARED before retry',
                              'evidence_package_verified_in_browser': True,
                              'expected_duplicate_denial': expected_denial,
                              'failed_application_http': [{**r, 'phase': 'legacy_navigation' if index >= legacy_start else 'financial_workspace'} for index, r in enumerate(requests) if r.get('status', 0) >= 400 and r['path'] != '/favicon.ico' and not (r['path'] == expected_denial['path'] and r['method'] == 'POST' and r['status'] == expected_denial['status']) and not (r['path'] == '/v1/local/principal/pending-approvals' and r['status'] == wrong_role_status) and not (r['path'] == '/v1/local/operations' and r['method'] == 'POST' and r['status'] == 403)],
                              'viewport_body_overflow': viewport_overflow,
                              'screenshots': [p.name for p in output.glob('*.png')]}
                    (output / 'result.json').write_text(json.dumps(report, indent=2) + '\n')
                    print(json.dumps(report, indent=2))
                    assert counts['committed'] == 2 and counts['successful_local_effects'] == 2
                    assert sum(r['method'] == 'POST' and r['path'] == expected_denial['path'] and r.get('status') == 403 for r in requests) == 1
                    assert legacy_visible and legacy_action_recorded and 'pass' in legacy_outcomes[0] and 'pass' in legacy_outcomes[1] and 'flagged' in legacy_outcomes[2]
                    assert not browser.errors and not report['failed_application_http'] and not any(viewport_overflow.values())
            finally:
                chrome.terminate()
                try: chrome.wait(timeout=5)
                except subprocess.TimeoutExpired: chrome.kill()
        finally:
            main.AUDIT_DB, main.CONSOLE_STATE_PATH = original_audit, original_demo
            assert all(hashlib.sha256(path.read_bytes()).hexdigest() == digest
                       for path, digest in protected_hashes.items()), 'Original runtime store changed during browser check'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(); parser.add_argument('--output', type=Path, required=True)
    run(parser.parse_args().output)
