import asyncio
import os
import sys
from pathlib import Path
from time import perf_counter
from mcp import Client
from mcp.client.stdio import StdioServerParameters
from app.core.config import get_settings

ADVISOR_TOOLS = {"describe_applicant_pool", "find_requirement_bottlenecks", "simulate_requirement_changes", "get_requirement_evidence"}


class AdvisorUnavailable(Exception):
    pass


def server_parameters(session_token):
    settings = get_settings()
    environment = {key: value for key, value in os.environ.items() if key.upper() in {"PATH", "SYSTEMROOT", "WINDIR", "TMP", "TEMP"}}
    environment.update(NIYOGAYNA_MCP_API_URL=settings.niyogayna_mcp_api_url,
        NIYOGAYNA_MCP_SESSION=session_token, PYTHONPATH=str(Path(__file__).resolve().parents[4]))
    return StdioServerParameters(command=sys.executable, args=["-m", "app.integrations.recruitment_mcp"],
        env=environment, cwd=str(Path(__file__).resolve().parents[4]))


class AdvisorClient:
    def __init__(self, session_token, parameters=None):
        self.connection = Client(parameters or server_parameters(session_token), read_timeout_seconds=30)
        self.trace = []

    async def __aenter__(self):
        entered = False
        try:
            self.client = await self.connection.__aenter__()
            entered = True
            tools = await self.client.list_tools()
            if {tool.name for tool in tools.tools} != ADVISOR_TOOLS:
                raise AdvisorUnavailable("The configured MCP tool catalog does not match the advisor")
            self.trace.append({"stage": "discover", "tools": sorted(ADVISOR_TOOLS), "success": True})
            return self
        except BaseException:
            if entered:
                await self.connection.__aexit__(*sys.exc_info())
            raise

    async def __aexit__(self, *args):
        return await self.connection.__aexit__(*args)

    async def call(self, name, arguments):
        if name not in ADVISOR_TOOLS:
            raise AdvisorUnavailable("Unsupported advisor operation")
        started = perf_counter()
        record = {"tool": name, "success": False}
        try:
            async with asyncio.timeout(35):
                result = await self.client.call_tool(name, arguments)
            if result.is_error or not isinstance(result.structured_content, dict):
                raise AdvisorUnavailable("The advisor tool could not complete this snapshot; refresh and retry")
            record["success"] = True
            record["snapshot_hash"] = result.structured_content.get("snapshot_hash")
            return result.structured_content
        finally:
            record["duration_ms"] = round((perf_counter() - started) * 1000)
            self.trace.append(record)
