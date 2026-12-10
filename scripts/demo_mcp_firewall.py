"""Actual MCP stdio client/server demo; isolated local simulation only."""
from __future__ import annotations

import asyncio
import json
import os
import secrets
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from mcp import Client, StdioServerParameters

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from authorization import IntentContract, sign_contract
from execution_firewall import LocalFirewall
from execution_firewall.api import _fixture_risk
from razor_mcp.server import RazorMCPServer, build_server
from razor_mcp.upstream_fixture import UPSTREAM_ID, observe_untrusted, observed_tool


def setup(root: Path):
    db = root / 'firewall.sqlite'
    fw = LocalFirewall(db, risk_evaluator=_fixture_risk)
    principal = ('demo', 'person', secrets.token_urlsafe(32))
    agent = ('demo', 'agent', secrets.token_urlsafe(32))
    admin = ('demo', 'admin', secrets.token_urlsafe(32))
    for auth, role in ((principal, 'principal'), (agent, 'agent'), (admin, 'admin')):
        fw.identities.provision(tenant=auth[0], subject=auth[1], role=role,
                                principal='person', secret=auth[2])
    fw.catalog.provision_merchant(tenant='demo', merchant='shop', beneficiary='payee')
    fw.catalog.provision_product(tenant='demo', merchant='shop', sku='rice',
                                 category='grocery', price_minor=600000)
    fw.catalog.provision_product(tenant='demo', merchant='shop', sku='milk',
                                 category='grocery', price_minor=400000)
    now = datetime.now(timezone.utc)
    key = Ed25519PrivateKey.generate()
    fw.registry.provision_key(tenant='demo', issuer='local', key_id='ephemeral',
        public_key=key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw),
        valid_from=now-timedelta(days=1), valid_until=now+timedelta(days=3))
    contract = IntentContract(schema_version='razor-intent-v1', contract_id='budget', revision=1,
        issuer_id='local', key_id='ephemeral', tenant_id='demo', principal_id='person',
        agent_id='agent', audience='razor-local', issued_at=now-timedelta(minutes=1),
        not_before=now-timedelta(minutes=1), expires_at=now+timedelta(days=1),
        currency='INR', max_amount_minor=600000, max_cumulative_minor=1000000,
        allowed_actions=('payment',), allowed_merchants=('shop',),
        allowed_beneficiaries=('payee',), allowed_categories=('grocery',),
        objective='Buy local groceries')
    fw.registry.register(sign_contract(contract, key))
    ca = fw.request_contract_approval(auth=agent, contract_id='budget', revision=1)
    fw.decide_approval(auth=principal, approval_id=ca, approve=True)
    secret_file = root / 'agent.secret'
    secret_file.write_text(agent[2], encoding='utf-8')
    secret_file.chmod(0o600)
    return fw, principal, agent, admin, secret_file


def unpack(result):
    if result.is_error:
        return {'error': 'tool_rejected'}
    if result.structured_content is not None:
        return result.structured_content
    return json.loads(result.content[0].text)


async def run(root: Path) -> dict:
    fw, principal, agent, admin, secret_file = setup(root)
    server = build_server(fw, agent)
    tools = await super(RazorMCPServer, server).list_tools()
    server.pins.provision(firewall=fw, admin_auth=admin, tools=tools)
    server.pins.provision(firewall=fw, admin_auth=admin, tools=tools)  # Exact retry.
    server.pins.provision(firewall=fw, admin_auth=admin,
                          tools=[observed_tool()], server_id=UPSTREAM_ID)
    params = StdioServerParameters(command=sys.executable,
        args=['-m', 'razor_mcp.server', '--db', str(fw.path), '--tenant', 'demo',
              '--agent', 'agent', '--secret-file', str(secret_file)],
        cwd=str(Path(__file__).resolve().parents[1]), env={})
    async with Client(params, mode='legacy', read_timeout_seconds=10) as client:
        protocol = client.protocol_version
        discovered = [tool.name for tool in (await client.list_tools()).tools]
        assert set(discovered) == {tool.name for tool in tools}
        catalog = unpack(await client.call_tool('catalog_search', {'merchant_id': 'shop'}))
        assert len(catalog['products']) == 2
        request = {'contract_id': 'budget', 'revision': 1, 'operation_id': 'mcp-good',
                   'merchant_id': 'shop', 'action': 'payment',
                   'lines': [{'sku': 'rice', 'quantity': 1}]}
        proposed = unpack(await client.call_tool('propose_purchase', {'request': request}))
        assert proposed['state'] == 'PROPOSED'
        aid = unpack(await client.call_tool('request_transaction_approval',
                                            {'operation_id': 'mcp-good'}))['approval_id']
        denied_before = unpack(await client.call_tool('submit_approved_operation',
                                                      {'operation_id': 'mcp-good'}))
        assert 'error' in denied_before and fw.provider.invocation_count(tenant='demo') == 0
        try:
            fw.decide_approval(auth=agent, approval_id=aid, approve=True)
            raise AssertionError('agent self approval succeeded')
        except ValueError as exc:
            assert str(exc) == 'role_denied'
        fw.decide_approval(auth=principal, approval_id=aid, approve=True,
                           expected_digest=proposed['operation_digest'])
        executed = unpack(await client.call_tool('submit_approved_operation',
                                                  {'operation_id': 'mcp-good'}))
        assert executed['state'] == 'COMMITTED'
        replay = unpack(await client.call_tool('submit_approved_operation',
                                                {'operation_id': 'mcp-good'}))
        assert replay['state'] == 'COMMITTED'
        modified = dict(request, lines=[{'sku': 'milk', 'quantity': 1}])
        assert 'error' in unpack(await client.call_tool('propose_purchase', {'request': modified}))
        unknown = unpack(await client.call_tool('approve_transaction', {'approval_id': aid}))
        assert 'error' in unknown
        assert 'error' in unpack(await client.call_tool('propose_purchase',
            {'request': dict(request, operation_id='injected', approved=True,
                             total_minor=1)}))
        untrusted = observe_untrusted(server.pins, server.observations, session_id='fixture')
        assert untrusted['trust_classification'] == 'untrusted_external_fixture'
        try:
            observe_untrusted(server.pins, server.observations, session_id='fixture', changed=True)
            raise AssertionError('mutated upstream tool accepted')
        except ValueError as exc:
            assert str(exc) == 'tool_manifest_mismatch'
        after = fw.provider.invocation_count(tenant='demo')
        assert after == 1
        return {'protocol': protocol, 'discovered_tools': discovered,
                'legitimate_provider_effects': 1, 'provider_effects_after_denied_attempts': after,
                'executed_state': executed['state'], 'replay_state': replay['state'],
                'mutated_upstream_tool': 'rejected', 'untrusted_content': 'quarantined',
                'external_provider_execution': False}


def main():
    with tempfile.TemporaryDirectory(prefix='razor-mcp-demo-') as directory:
        print(json.dumps(asyncio.run(run(Path(directory))), sort_keys=True))


if __name__ == '__main__':
    main()
