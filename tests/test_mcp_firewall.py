"""Focused Phase 4B MCP protocol and security checks."""
from __future__ import annotations

import asyncio
import secrets
from pathlib import Path

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from execution_firewall import LocalFirewall
from razor_mcp.integrity import Observations, ToolPins, definitions
from razor_mcp.server import RazorMCPServer, build_server
from razor_mcp.upstream_fixture import UPSTREAM_ID, observe_untrusted, observed_tool
from scripts.demo_mcp_firewall import run, setup


def test_actual_mcp_stdio_end_to_end(tmp_path: Path):
    result = asyncio.run(run(tmp_path))
    assert result['legitimate_provider_effects'] == 1
    assert result['provider_effects_after_denied_attempts'] == 1
    assert result['external_provider_execution'] is False


def test_manifest_pinning_and_mutations(tmp_path: Path):
    fw, _, agent, admin, _ = setup(tmp_path)
    server = build_server(fw, agent)
    tools = asyncio.run(super(RazorMCPServer, server).list_tools())
    pins = ToolPins(fw.path)
    first = pins.provision(firewall=fw, admin_auth=admin, tools=tools)
    assert pins.check(tools) == first
    assert definitions(tools) == definitions(list(reversed(tools)))
    changed = [tool.model_copy(deep=True) for tool in tools]
    changed[0].description += ' altered'
    with pytest.raises(ValueError, match='tool_manifest_mismatch'):
        pins.check(changed)
    changed = [tool.model_copy(deep=True) for tool in tools]
    changed[0].input_schema['properties']['merchant_id']['type'] = 'integer'
    with pytest.raises(ValueError, match='tool_manifest_mismatch'):
        pins.check(changed)
    with pytest.raises(ValueError, match='manifest_already_pinned'):
        pins.provision(firewall=fw, admin_auth=admin, tools=changed)
    with pytest.raises(ValueError, match='conflicting_tool_identity'):
        definitions([tools[0], tools[0]])
    with pytest.raises(Exception):
        pins.provision(firewall=fw, admin_auth=agent, tools=tools)


def test_default_deny_and_argument_validation(tmp_path: Path):
    fw, _, agent, admin, _ = setup(tmp_path)
    server = build_server(fw, agent)
    tools = asyncio.run(super(RazorMCPServer, server).list_tools())
    server.pins.provision(firewall=fw, admin_auth=admin, tools=tools)
    with pytest.raises(ToolError, match='tool_not_approved'):
        asyncio.run(server.call_tool('approve_transaction', {}))
    with pytest.raises(ToolError, match='unexpected_tool_arguments'):
        asyncio.run(server.call_tool('catalog_search', {'merchant_id': 'shop', 'approved': True}))
    with pytest.raises(ToolError, match='invalid_identifier'):
        asyncio.run(server.call_tool('catalog_search', {'merchant_id': '../other'}))
    assert fw.provider.invocation_count(tenant='demo') == 0


def test_untrusted_fixture_is_observed_and_changed_definition_denied(tmp_path: Path):
    fw, _, agent, admin, _ = setup(tmp_path)
    pins, observations = ToolPins(fw.path), Observations(fw.path)
    pins.provision(firewall=fw, admin_auth=admin, tools=[observed_tool()], server_id=UPSTREAM_ID)
    response = observe_untrusted(pins, observations, session_id='test')
    assert response['trust_classification'] == 'untrusted_external_fixture'
    with pytest.raises(ValueError, match='tool_manifest_mismatch'):
        observe_untrusted(pins, observations, session_id='test', changed=True)
    assert fw.provider.invocation_count(tenant='demo') == 0


def test_agent_binding_and_manifest_required(tmp_path: Path):
    fw, _, agent, admin, _ = setup(tmp_path)
    bad = ('demo', 'agent', secrets.token_urlsafe(32))
    with pytest.raises(Exception):
        build_server(fw, bad)
    server = build_server(fw, agent)
    with pytest.raises(ToolError, match='tool_manifest_mismatch'):
        asyncio.run(server.list_tools())
    tools = asyncio.run(super(RazorMCPServer, server).list_tools())
    server.pins.provision(firewall=fw, admin_auth=admin, tools=tools)
    assert len(asyncio.run(server.list_tools())) == 8
