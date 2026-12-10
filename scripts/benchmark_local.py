"""Bounded local HTTP benchmark. No provider transport or historical store writes."""
from __future__ import annotations

import argparse
import json
import resource
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'sdk/src'))
from razor_sdk import AgentClient, Credentials, InvoicePayment, InvestigatorClient, PrincipalClient
from scripts.phase09c_fixture import application, provision


def run(samples: int) -> dict:
    if not 1 <= samples <= 10:
        raise ValueError('samples must be 1..10')
    timings: dict[str, list[float]] = {}
    effects = 0
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix='razor-phase11-bench-') as temporary:
        for number in range(samples):
            root = Path(temporary) / str(number)
            root.mkdir()
            fixture = provision(root)
            assert fixture.fw.integration is None
            with application(fixture) as (url, requests):
                def client(kind, auth):
                    return kind(url, Credentials(*auth), allow_local_http=True)
                agent = client(AgentClient, fixture.agent)
                principal = client(PrincipalClient, fixture.principal)
                investigator = client(InvestigatorClient, fixture.investigator)

                def measure(name, call):
                    tick = time.perf_counter_ns()
                    result = call()
                    timings.setdefault(name, []).append((time.perf_counter_ns() - tick) / 1e6)
                    return result

                for _ in range(5):
                    measure('operation_list', agent.operations)
                contract_id = measure('contract_approval_request', lambda: agent.request_contract_approval('invoices', 1))['approval_id']
                contract = measure('contract_review', lambda: principal.approval(contract_id))
                measure('contract_approval', lambda: principal.decide(contract_id, approve=True,
                    expected_digest=contract['contract_digest']))
                measure('invoice_proposal', lambda: agent.propose(InvoicePayment('invoice', 'invoices', 1, 'inv-1')))
                measure('saved_assessment', lambda: agent.assessment('invoice'))
                approval_id = measure('transaction_approval_request', lambda: agent.request_approval('invoice'))['approval_id']
                view = measure('transaction_review', lambda: principal.approval(approval_id))
                measure('transaction_approval', lambda: principal.decide(approval_id, approve=True,
                    expected_digest=view['operation_digest'],
                    expected_evidence_digest=view['financial_evidence']['snapshot']['digest']))
                measure('reservation', lambda: agent.reserve('invoice'))
                result = measure('simulated_execution', lambda: agent.execute('invoice'))
                assert result.state == 'COMMITTED'
                effects += 1
                try:
                    agent.propose(InvoicePayment('duplicate', 'invoices', 1, 'inv-1'))
                except Exception:
                    pass
                measure('investigation_sync', investigator.sync)
                case_id = investigator.cases()['cases'][0]['case_id']
                case = investigator.case(case_id)
                measure('timeline', lambda: investigator.timeline(case_id))
                package = measure('evidence_generation', lambda: investigator.prepare_package(
                    case_id, expected_version=case['case']['version'], request_key=f'bench-{number}'))
                verified = measure('evidence_verification', lambda: investigator.verify_stored_package(
                    case_id, package['package_id']))
                assert verified['valid'] and fixture.fw.provider.invocation_count(tenant='tenant') == 1
                assert not fixture.fw.ledger.check_consistency()
                assert all(not request['path'].startswith('/api/disputes/') for request in requests)
    summary = {name: {'n': len(values), 'median_ms': round(statistics.median(values), 2),
        'max_ms': round(max(values), 2)} for name, values in timings.items()}
    return {'environment': 'isolated loopback FastAPI and SQLite; same process; local simulator',
        'samples': samples, 'wall_seconds': round(time.perf_counter() - started, 2),
        'peak_process_rss_kib': resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        'latencies': summary, 'successful_local_effects': effects, 'external_provider_requests': 0,
        'limitations': 'Small sequential local samples; max is observed maximum, not a production tail percentile.'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--samples', type=int, default=3)
    parser.add_argument('--output', type=Path, required=True)
    arguments = parser.parse_args()
    result = run(arguments.samples)
    arguments.output.parent.mkdir(parents=True, exist_ok=True)
    arguments.output.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))
