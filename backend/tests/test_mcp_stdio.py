import asyncio
import json
import os
import sys
import threading
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from mcp import Client
from mcp.client.stdio import StdioServerParameters
from app.core.config import get_settings
from app.modules.jobs.feasibility.service import pool_context, requirement_evidence_page
from app.modules.jobs.feasibility.models import FeasibilityRun
from app.modules.jobs.models import Job
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker
from app.shared.applications.models import ApplicationCV
from uuid import UUID
from test_feasibility_evidence import feasibility_setup
from test_recruitment_mcp import seed_evidence


def test_external_stdio_and_application_workflow_use_same_tools(client, db, tmp_path, monkeypatch, feasibility_setup):
    values = feasibility_setup
    seed_evidence(db, values)
    context = pool_context(db, db.get(Job, UUID(values['job']['id'])), 'live')
    token = client.cookies.get('niyogayna_session')
    path = tmp_path / 'stdio.token'
    path.write_text(token, encoding='utf-8'); path.chmod(0o600)
    requests = []
    page = requirement_evidence_page(db, db.get(Job, UUID(values['job']['id'])), 'live', 'python', context['snapshot_hash'])
    mutation = {'pending': False}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append((self.path, self.headers.get('Cookie')))
            assert self.headers.get('Cookie') == 'niyogayna_session=' + token
            if mutation['pending']:
                mutation['pending'] = False
                with sessionmaker(bind=db.get_bind())() as session:
                    cv = session.get(ApplicationCV, values['cv'].id)
                    cv.screening_revision += 1
                    session.commit()
            data = json.dumps(page if '/evidence/' in self.path else context).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers(); self.wfile.write(data)

        def log_message(self, *args):
            pass

    api = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=api.serve_forever, daemon=True); thread.start()
    address = f'http://127.0.0.1:{api.server_port}'
    monkeypatch.setattr(get_settings(), 'niyogayna_mcp_api_url', address)
    parameters = StdioServerParameters(command=sys.executable, args=['-m', 'app.integrations.recruitment_mcp'],
        env={**os.environ, 'NIYOGAYNA_MCP_API_URL': address, 'NIYOGAYNA_MCP_SESSION_FILE': str(path)})

    async def exercise():
        async with Client(parameters, read_timeout_seconds=30) as mcp:
            tools = await mcp.list_tools()
            assert len(tools.tools) == 4
            snapshot = await mcp.call_tool('describe_applicant_pool', {'job_id': values['job']['id']})
            assert not snapshot.is_error
            result = await mcp.call_tool('find_requirement_bottlenecks', {'job_id': values['job']['id'],
                'snapshot_hash': snapshot.structured_content['snapshot_hash']})
            assert not result.is_error
            return result.structured_content

    try:
        external = asyncio.run(exercise())
        response = client.post(values['path'] + '/analyze', json={'pool': 'live', 'snapshot_hash': context['snapshot_hash']})
        assert response.status_code == 200, response.text
        saved = response.json()['history'][0]
        assert saved['result']['findings'] == external
        assert [row.get('tool') for row in saved['trace'][1:]] == ['describe_applicant_pool', 'find_requirement_bottlenecks']
        assert all(row['success'] for row in saved['trace'])
        assert token not in json.dumps(saved)
        demo = subprocess.run([sys.executable, '-m', 'app.modules.jobs.feasibility.demo', '--job-id', values['job']['id'],
            '--pool', 'live', '--make-desirable', 'aws', '--make-desirable', 'years', '--evidence', 'python'],
            env={**os.environ, 'NIYOGAYNA_MCP_API_URL': address, 'NIYOGAYNA_MCP_SESSION_FILE': str(path)}, capture_output=True, text=True, timeout=50)
        assert demo.returncode == 0, demo.stderr
        example = json.loads(demo.stdout)
        assert example['result']['findings'] == external
        assert example['result']['simulation']['counts']['evidence_supported'] == 1
        assert example['result']['evidence']['entries'][0]['cell']['quote'] == 'Python backend development.'
        assert len(example['trace']) == 5
        assert token not in demo.stdout
        mutation['pending'] = True
        response = client.post(values['path'] + '/analyze', json={'pool': 'live'})
        assert response.status_code == 503
        db.expire_all()
        failed = db.scalar(select(FeasibilityRun).where(FeasibilityRun.status == 'failed'))
        assert failed.result is None
    finally:
        api.shutdown(); api.server_close(); thread.join(timeout=5)
    assert len(requests) == 10
    assert sum('/feasibility/context' in request[0] for request in requests) == 9


def test_mcp_failure_does_not_fall_back_to_local_calculation(client, db, monkeypatch, feasibility_setup):
    seed_evidence(db, feasibility_setup)
    monkeypatch.setattr(get_settings(), 'niyogayna_mcp_api_url', 'http://127.0.0.1:1')
    response = client.post(feasibility_setup['path'] + '/analyze', json={})
    assert response.status_code == 503
    db.expire_all()
    run = db.scalar(select(FeasibilityRun))
    assert run.status == 'failed' and run.result is None
