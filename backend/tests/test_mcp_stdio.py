import asyncio
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from mcp import Client
from mcp.client.stdio import StdioServerParameters
from test_assessments import assessment_sources, save


def test_actual_stdio_handshake_and_evidence_tool(client, db, tmp_path, assessment_sources):
    saved = save(client, assessment_sources)
    path = tmp_path / "stdio.token"
    path.write_text("fictional-test-token-" + "x" * 32, encoding="utf-8")
    path.chmod(0o600)
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append(self.path)
            data = json.dumps({"saved": saved}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    api = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=api.serve_forever, daemon=True)
    thread.start()
    parameters = StdioServerParameters(command=sys.executable, args=["-m", "app.integrations.recruitment_mcp"],
        env={**os.environ, "NIYOGAYNA_MCP_API_URL": f"http://127.0.0.1:{api.server_port}",
             "NIYOGAYNA_MCP_SESSION_FILE": str(path)})

    async def exercise():
        async with Client(parameters, read_timeout_seconds=20) as mcp:
            tools = await mcp.list_tools()
            assert len(tools.tools) == 4
            result = await mcp.call_tool("get_candidate_evidence", {"interview_id": str(assessment_sources["interview"].id)})
            assert not result.is_error and result.structured_content["source_hash"] == saved["source_hash"]
    try:
        asyncio.run(exercise())
    finally:
        api.shutdown()
        api.server_close()
        thread.join(timeout=5)
    assert len(requests) == 1 and requests[0].startswith("/api/v1/analysis-reports/assessments/interviews/")
