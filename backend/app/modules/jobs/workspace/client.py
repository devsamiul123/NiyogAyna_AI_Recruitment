import asyncio
import os
import sys
from pathlib import Path

from mcp import Client
from mcp.client.stdio import StdioServerParameters

from app.core.config import get_settings

WORKSPACE_TOOLS = {"edit_score_weights", "revise_job_description", "approve_job_description", "open_applications", "close_applications", "save_application_links", "publish_application", "retry_publication", "start_live_tunnel"}


class WorkspaceUnavailable(Exception):
    pass


def server_parameters(session_token):
    environment = {key: value for key, value in os.environ.items() if key.upper() in {"PATH", "SYSTEMROOT", "WINDIR", "TMP", "TEMP"}}
    root = Path(__file__).resolve().parents[4]
    environment.update(NIYOGAYNA_MCP_API_URL=get_settings().niyogayna_mcp_api_url,
        NIYOGAYNA_MCP_SESSION=session_token, PYTHONPATH=str(root))
    return StdioServerParameters(command=sys.executable, args=["-m", "app.modules.jobs.workspace.mcp"],
        env=environment, cwd=str(root))


class WorkspaceClient:
    def __init__(self, session_token, parameters=None):
        self.connection = Client(parameters or server_parameters(session_token), read_timeout_seconds=30)

    async def __aenter__(self):
        entered = False
        try:
            self.client = await self.connection.__aenter__()
            entered = True
            tools = await self.client.list_tools()
            if {tool.name for tool in tools.tools} != WORKSPACE_TOOLS:
                raise WorkspaceUnavailable("Job workspace MCP tool catalog changed; retry after the server update")
            return self
        except BaseException:
            if entered:
                await self.connection.__aexit__(*sys.exc_info())
            raise

    async def __aexit__(self, *args):
        try:
            return await self.connection.__aexit__(*args)
        except BaseExceptionGroup as error:
            pending = [error]
            leaves = []
            while pending:
                item = pending.pop()
                if isinstance(item, BaseExceptionGroup):
                    pending.extend(item.exceptions)
                else:
                    leaves.append(item)
            if len(leaves) == 1 and isinstance(leaves[0], WorkspaceUnavailable):
                raise leaves[0] from None
            raise

    async def call(self, name, arguments):
        if name not in WORKSPACE_TOOLS:
            raise WorkspaceUnavailable("Unsupported job workspace action")
        async with asyncio.timeout(35):
            result = await self.client.call_tool(name, arguments)
        if result.is_error or not isinstance(result.structured_content, dict):
            detail = next((item.text for item in result.content if hasattr(item, "text")), "")
            raise WorkspaceUnavailable(detail[:250] or "Job workspace action failed; refresh and retry")
        return result.structured_content
