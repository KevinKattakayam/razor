"""Agent-only local MCP façade for the Phase 4A simulated execution kernel."""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import secrets
from functools import wraps
from pathlib import Path

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import ValidationError

from execution_firewall import FirewallError, LocalFirewall, PurchaseRequest
from financial_ledger import LedgerError
from .async_stdio import safe_stdio_server
from .integrity import Observations, SERVER_ID, ToolPins

APPROVED_TOOLS = frozenset({
    'catalog_search', 'propose_purchase', 'inspect_operation',
    'request_contract_approval', 'request_transaction_approval',
    'inspect_approval_status', 'submit_approved_operation', 'inspect_budget',
})
IDENTIFIER = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$')


def _identifier(value: str) -> str:
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise ToolError('invalid_identifier')
    return value


def _guard(fn):
    @wraps(fn)
    async def checked(*args, **kwargs):
        try:
            return await fn(*args, **kwargs)
        except (FirewallError, LedgerError) as exc:
            raise ToolError(str(exc)) from None
    return checked


class RazorMCPServer(MCPServer):
    def __init__(self, firewall: LocalFirewall, auth: tuple[str, str, str], *,
                 pins: ToolPins, observations: Observations, session_id: str | None = None):
        actor = firewall._actor(auth, 'agent')
        super().__init__(name=SERVER_ID, version='1.0.0',
                         instructions='Local simulated financial workflow. Principal approval is separate.')
        self.firewall, self.auth, self.pins, self.observations = firewall, auth, pins, observations
        self.session_id = session_id or secrets.token_hex(16)
        self.tenant, self.agent = actor.tenant, actor.subject
        self._install_tools()

    async def list_tools(self):
        tools = await super().list_tools()
        if {tool.name for tool in tools} != APPROVED_TOOLS:
            raise ToolError('tool_allowlist_mismatch')
        try:
            self.pins.check(tools)
        except ValueError as exc:
            raise ToolError('tool_manifest_mismatch') from exc
        return tools

    async def call_tool(self, name, arguments, context=None):
        if name not in APPROVED_TOOLS:
            raise ToolError('tool_not_approved')
        tools = await self.list_tools()  # Check the observed definition before every invocation.
        tool = next(item for item in tools if item.name == name)
        if not isinstance(arguments, dict) or len(json.dumps(arguments, default=str)) > 16384:
            raise ToolError('invalid_tool_arguments')
        properties = tool.input_schema.get('properties', {})
        if set(arguments) - set(properties):
            raise ToolError('unexpected_tool_arguments')
        try:
            result = await super().call_tool(name, arguments, context)
        except (FirewallError, LedgerError, ValidationError) as exc:
            raise ToolError(str(exc) if not isinstance(exc, ValidationError) else 'invalid_purchase_request') from exc
        try:
            self.observations.record(session_id=self.session_id, server_id=SERVER_ID,
                tool_name=name, fingerprint=self.pins.check(tools)[name], arguments=arguments,
                result=result.model_dump(mode='json'), trust_class='local_agent_tool',
                operation_ref=arguments.get('operation_id'))
        except Exception:
            # Provenance is mandatory for successful action delivery. A storage failure
            # may occur after a state change; fail closed and rely on operation idempotency.
            raise ToolError('provenance_record_unavailable')
        return result

    def _install_tools(self):
        fw, auth = self.firewall, self.auth

        @self.tool(name='catalog_search', structured_output=False)
        @_guard
        async def catalog_search(merchant_id: str) -> dict:
            """Read server-controlled local catalog products and integer minor-unit prices."""
            return {'merchant_id': _identifier(merchant_id),
                    'products': fw.catalog.search(tenant=self.tenant, merchant_id=merchant_id),
                    'trust_classification': 'server_local_fixture_only'}

        @self.tool(name='propose_purchase', structured_output=False)
        @_guard
        async def propose_purchase(request: dict) -> dict:
            """Resolve a referenced purchase from the local catalog; caller prices are forbidden."""
            if not isinstance(request, dict) or len(json.dumps(request, default=str)) > 12000:
                raise ToolError('invalid_purchase_request')
            try:
                proposal = PurchaseRequest.model_validate_json(json.dumps(request, allow_nan=False))
            except ValidationError as exc:
                raise ToolError('invalid_purchase_request') from exc
            return fw.propose(auth=auth, request=proposal)

        @self.tool(name='inspect_operation', structured_output=False)
        @_guard
        async def inspect_operation(operation_id: str) -> dict:
            """Inspect exact operation, approval, reservation and simulated outcome."""
            return fw.inspect(auth=auth, operation_id=_identifier(operation_id))

        @self.tool(name='request_contract_approval', structured_output=False)
        @_guard
        async def request_contract_approval(contract_id: str, revision: int) -> dict:
            """Request separate principal approval of a signed contract revision."""
            if type(revision) is not int or revision < 1:
                raise ToolError('invalid_revision')
            aid = fw.request_contract_approval(auth=auth, contract_id=_identifier(contract_id), revision=revision)
            return {'approval_id': aid, 'state': 'pending', 'execution_authorized': False}

        @self.tool(name='request_transaction_approval', structured_output=False)
        @_guard
        async def request_transaction_approval(operation_id: str) -> dict:
            """Request principal approval bound to this canonical operation digest."""
            aid = fw.request_transaction_approval(auth=auth, operation_id=_identifier(operation_id))
            return {'approval_id': aid, 'state': 'pending', 'execution_authorized': False}

        @self.tool(name='inspect_approval_status', structured_output=False)
        @_guard
        async def inspect_approval_status(approval_id: str) -> dict:
            """Read approval state only; cannot approve or alter it."""
            return fw.inspect_approval_for_agent(auth=auth, approval_id=_identifier(approval_id))

        @self.tool(name='submit_approved_operation', structured_output=False)
        @_guard
        async def submit_approved_operation(operation_id: str) -> dict:
            """Submit exact approved operation through the existing local simulation gateway."""
            oid = _identifier(operation_id)
            current = fw.inspect(auth=auth, operation_id=oid)
            if current['state'] == 'PROPOSED':
                fw.prepare(auth=auth, operation_id=oid)
            return fw.execute(auth=auth, operation_id=oid)

        @self.tool(name='inspect_budget', structured_output=False)
        @_guard
        async def inspect_budget(contract_id: str) -> dict:
            """Read authoritative local ledger account for the bound contract family."""
            return fw.inspect_budget_for_agent(auth=auth, contract_id=_identifier(contract_id))


def build_server(firewall: LocalFirewall, auth: tuple[str, str, str], *,
                 session_id: str | None = None) -> RazorMCPServer:
    return RazorMCPServer(firewall, auth, pins=ToolPins(firewall.path),
                          observations=Observations(firewall.path), session_id=session_id)


async def _serve(server: RazorMCPServer):
    async with safe_stdio_server() as (read_stream, write_stream):
        await server._lowlevel_server.run(read_stream, write_stream,
                                          server._lowlevel_server.create_initialization_options())


def main():
    parser = argparse.ArgumentParser(description='Razor local simulated MCP agent server')
    parser.add_argument('--db', required=True)
    parser.add_argument('--tenant', required=True)
    parser.add_argument('--agent', required=True)
    parser.add_argument('--secret-file', required=True)
    args = parser.parse_args()
    path = Path(args.secret_file)
    if path.stat().st_mode & 0o077:
        raise SystemExit('agent credential file must be owner-only')
    secret = path.read_text(encoding='utf-8').strip()
    from execution_firewall.api import _fixture_risk
    server = build_server(LocalFirewall(args.db, risk_evaluator=_fixture_risk),
                          (args.tenant, args.agent, secret))
    asyncio.run(_serve(server))


if __name__ == '__main__':
    main()
