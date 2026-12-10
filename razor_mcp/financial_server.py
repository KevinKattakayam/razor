"""Opt-in financial MCP v2; v1 tool definitions and pins remain unchanged."""
import argparse,asyncio,json,secrets
from pathlib import Path
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import ValidationError
from execution_firewall import LocalFirewall,FirewallError
from execution_firewall.banking_models import InvoicePaymentRequest
from execution_firewall.developer_api import CAPABILITIES
from financial_ledger import LedgerError
from .server import RazorMCPServer,APPROVED_TOOLS,_identifier,_serve,_guard
from .integrity import ToolPins,Observations

SERVER_ID='razor-local-financial-v2'
FINANCIAL_TOOLS=APPROVED_TOOLS|{'financial_capabilities','propose_invoice_payment','financial_assessment'}


class FinancialMCPServer(RazorMCPServer):
    def __init__(self,firewall,auth):
        who=firewall._actor(auth,'agent')
        MCPServer.__init__(self,name=SERVER_ID,version='2.0.0',instructions='Local simulation only. Approval is separately authenticated. Observations are advisory.')
        self.firewall=firewall;self.auth=auth;self.tenant=who.tenant;self.agent=who.subject
        self.pins=ToolPins(firewall.path);self.observations=Observations(firewall.path);self.session_id=secrets.token_hex(16)
        self._install_tools()
    async def list_tools(self):
        tools=await MCPServer.list_tools(self)
        if {t.name for t in tools}!=FINANCIAL_TOOLS:raise ToolError('tool_allowlist_mismatch')
        try:self.pins.check(tools,server_id=SERVER_ID)
        except ValueError:raise ToolError('tool_manifest_mismatch') from None
        return tools
    async def call_tool(self,name,arguments,context=None):
        if name not in FINANCIAL_TOOLS:raise ToolError('tool_not_approved')
        tools=await self.list_tools();tool=next(t for t in tools if t.name==name)
        if not isinstance(arguments,dict) or len(json.dumps(arguments,default=str))>16384 or set(arguments)-set(tool.input_schema.get('properties',{})):
            raise ToolError('invalid_tool_arguments')
        try:result=await MCPServer.call_tool(self,name,arguments,context)
        except (FirewallError,LedgerError,ValidationError):raise ToolError('financial_operation_rejected') from None
        self.observations.record(session_id=self.session_id,server_id=SERVER_ID,tool_name=name,
            fingerprint=self.pins.check(tools,server_id=SERVER_ID)[name],arguments=arguments,
            result=result.model_dump(mode='json'),trust_class='local_agent_tool_advisory_or_simulated',
            operation_ref=arguments.get('operation_id') or arguments.get('request',{}).get('operation_id'))
        return result
    def _install_tools(self):
        super()._install_tools()
        @self.tool(name='financial_capabilities',structured_output=False)
        async def financial_capabilities()->dict:
            """Versioned local financial capabilities. No external execution, principal approval or source authority."""
            return {**CAPABILITIES,'mcp_toolset_version':2,'trust_classification':'server_local_configuration'}
        @self.tool(name='propose_invoice_payment',structured_output=False)
        @_guard
        async def propose_invoice_payment(request:dict)->dict:
            """Propose full supplier invoice settlement from trusted local facts under signed v3 authority; never approves."""
            try:proposal=InvoicePaymentRequest.model_validate_json(json.dumps(request,allow_nan=False))
            except (ValueError,TypeError):raise ToolError('invalid_invoice_request') from None
            return self.firewall.propose_invoice(auth=self.auth,request=proposal)
        @self.tool(name='financial_assessment',structured_output=False)
        @_guard
        async def financial_assessment(operation_id:str)->dict:
            """Read persisted native observations; advisory only, no inference and no execution authority."""
            status=self.firewall.inspect(auth=self.auth,operation_id=_identifier(operation_id))
            return {'schema_version':'razor-mcp-financial-assessment-v1','operation_id':operation_id,
                'advisory_only':True,'execution_authorized':False,'observations':status.get('intelligence'),
                'risk_disposition':status.get('analytical_risk_disposition','not_evaluated_or_unavailable'),
                'trust_classification':'server_observed_local_records_not_external_bank_verification'}


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--db',required=True);parser.add_argument('--tenant',required=True)
    parser.add_argument('--agent',required=True);parser.add_argument('--secret-file',required=True)
    args=parser.parse_args();p=Path(args.secret_file)
    if p.stat().st_mode & 0o077:raise SystemExit('agent credential file must be owner-only')
    from execution_firewall.api import _fixture_risk
    asyncio.run(_serve(FinancialMCPServer(LocalFirewall(args.db,risk_evaluator=_fixture_risk),
        (args.tenant,args.agent,p.read_text().strip()))))

if __name__=='__main__':main()
