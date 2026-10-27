import asyncio
import json
from datetime import datetime, timedelta, timezone
from uuid import UUID
import httpx
import pytest
from mcp import Client
from mcp.server.mcpserver.exceptions import ToolError
from sqlalchemy import select
from app.main import app
from app.integrations.recruitment_mcp import RecruitmentGateway, bounded, create_server, login_session, logout_session, read_session, redact
from app.modules.jobs.feasibility.client import ADVISOR_TOOLS, server_parameters
from app.modules.jobs.feasibility.evidence import evidence_source, fingerprint, normalize_evidence
from app.modules.jobs.feasibility.models import FeasibilityConfiguration, RequirementEvidence
from app.modules.jobs.models import Job
from app.shared.auth.models import AuthSession, User
from app.shared.auth.security import hash_password, hash_token
from app.shared.applications.models import ApplicationCV
from test_feasibility_evidence import feasibility_setup
from test_auth import login


def seed_evidence(db, values):
    configuration = db.scalar(select(FeasibilityConfiguration))
    job = db.get(Job, UUID(values['job']['id']))
    source = evidence_source(configuration, values['cv'], job.owner_id)
    output = {'cells': [
        {'criterion_id': 'python', 'state': 'supported', 'location': 'Page 1', 'quote': 'Python backend development.'},
        {'criterion_id': 'years', 'state': 'not_supported', 'location': 'Page 1', 'quote': '3 years of backend experience.', 'observed_years': 3},
    ]}
    row = RequirementEvidence(configuration_id=configuration.id, cv_id=values['cv'].id, source=source,
        source_hash=fingerprint(source), provider='ollama', model='text-model', timeout_seconds=30,
        max_attempts=1, status='ready', result=normalize_evidence(output, source))
    db.add(row); db.commit()
    return row


def gateway_for(client, tmp_path):
    path = tmp_path / 'interviewer.token'
    path.write_text(client.cookies.get('niyogayna_session'), encoding='utf-8'); path.chmod(0o600)
    return RecruitmentGateway('http://testserver', path, httpx.ASGITransport(app=app))


def test_advisor_tools_discovery_calculations_and_locks(client, db, tmp_path, feasibility_setup):
    values = feasibility_setup
    seed_evidence(db, values)
    db.add(ApplicationCV(job_id=UUID(values['job']['id']), filename='synthetic.pdf', size_bytes=100, source='synthetic'))
    db.commit()
    gateway = gateway_for(client, tmp_path)
    async def exercise():
        async with Client(create_server(gateway)) as mcp:
            tools = await mcp.list_tools()
            assert {tool.name for tool in tools.tools} == ADVISOR_TOOLS
            assert all('pool' not in tool.input_schema.get('properties', {}) for tool in tools.tools)
            assert all(tool.annotations.read_only_hint for tool in tools.tools)
            result = await mcp.call_tool('describe_applicant_pool', {'job_id': values['job']['id']})
            assert not result.is_error, result
            snapshot = result.structured_content['snapshot_hash']
            assert result.structured_content['readiness']['total'] == 1
            assert result.structured_content['baseline']['explicit_gap'] == 1
            args = {'job_id': values['job']['id'], 'snapshot_hash': snapshot}
            result = await mcp.call_tool('find_requirement_bottlenecks', args)
            assert not result.is_error and result.structured_content['scenarios'][0]['additional_supported'] == 1
            result = await mcp.call_tool('simulate_requirement_changes', {**args, 'changes': [
                {'criterion_id': 'aws', 'action': 'make_desirable'},
                {'criterion_id': 'years', 'action': 'lower_experience', 'minimum_years': 3}]})
            assert not result.is_error and result.structured_content['counts']['evidence_supported'] == 1
            result = await mcp.call_tool('simulate_requirement_changes', {**args, 'changes': [{'criterion_id': 'python', 'action': 'make_desirable'}]})
            assert result.is_error
            result = await mcp.call_tool('get_requirement_evidence', {**args, 'criterion_id': 'python'})
            assert not result.is_error and result.structured_content['total'] == 1
            assert any(entry['cell'].get('quote') == 'Python backend development.' for entry in result.structured_content['entries'])
            result = await mcp.call_tool('get_requirement_evidence', {**args, 'criterion_id': '../auth', 'limit': 100})
            assert result.is_error
    asyncio.run(exercise())
    assert client.get(values['path']).json()['configuration']['revision'] == 1


def test_mcp_ownership_expiry_and_candidate_access_are_rechecked(client, db, tmp_path, feasibility_setup):
    path = feasibility_setup['path'] + '/context'
    gateway = gateway_for(client, tmp_path)
    token = read_session(gateway.session_file)
    db.add(User(email='other@example.com', full_name='Other', role='interviewer', password_hash=hash_password('sample-password-123')))
    db.commit()
    client.post('/api/v1/auth/login', json={'email': 'other@example.com', 'password': 'sample-password-123'})
    other = gateway_for(client, tmp_path)
    with pytest.raises(ToolError, match='not found'):
        asyncio.run(other.get(path.removeprefix('/api/v1')))
    login(client, 'candidate')
    candidate = gateway_for(client, tmp_path)
    with pytest.raises(ToolError, match='Interviewer access'):
        asyncio.run(candidate.get(path.removeprefix('/api/v1')))
    client.post('/api/v1/auth/logout')
    with pytest.raises(ToolError, match='expired or revoked'):
        asyncio.run(candidate.get(path.removeprefix('/api/v1')))


def test_web_simulation_runs_nine_changes_through_mcp_and_preserves_confirmed_requirements(client, db, tmp_path, monkeypatch, feasibility_setup):
    from app.modules.jobs.feasibility.client import AdvisorClient
    values = feasibility_setup
    configuration = db.scalar(select(FeasibilityConfiguration))
    configuration.criteria = [*configuration.criteria, *[
        {'id': f'extra{index}', 'label': f'Additional skill {index}', 'source_text': 'Python backend development.',
            'kind': 'skill', 'required': True, 'locked': False, 'minimum_years': None} for index in range(7)]]
    db.commit()
    original = configuration.criteria
    seed_evidence(db, values)
    gateway = gateway_for(client, tmp_path)
    monkeypatch.setattr('app.modules.jobs.feasibility.router.AdvisorClient', lambda token: AdvisorClient(token, create_server(gateway)))
    context = client.get(values['path'] + '/context').json()
    changes = [{'criterion_id': row['id'], 'action': 'make_desirable'} for row in original[1:]]
    response = client.post(values['path'] + '/analyze', json={'changes': changes, 'snapshot_hash': context['snapshot_hash']})
    assert response.status_code == 200, response.text
    report = response.json()['history'][0]['result']
    assert len(report['simulation']['changes']) == 9
    assert report['simulation']['counts']['evidence_supported'] == 1
    assert report['simulation']['mandatory_retained'] == report['simulation']['locked_retained'] == ['python']
    assert report['simulation']['snapshot_hash'] == context['snapshot_hash']
    assert response.json()['configuration']['criteria'] == original
    async def check_tool_schema():
        async with Client(create_server(gateway)) as mcp:
            tools = await mcp.list_tools()
            tool = next(row for row in tools.tools if row.name == 'simulate_requirement_changes')
            assert tool.input_schema['properties']['changes']['maxItems'] == 10
            result = await mcp.call_tool(tool.name, {'job_id': values['job']['id'], 'snapshot_hash': context['snapshot_hash'],
                'changes': [*changes, {'criterion_id': 'python', 'action': 'make_desirable'}]})
            assert result.is_error
    asyncio.run(check_tool_schema())


def test_stale_snapshot_fails_without_reextracting_evidence(client, db, tmp_path, feasibility_setup):
    values = feasibility_setup
    row = seed_evidence(db, values)
    gateway = gateway_for(client, tmp_path)
    async def exercise():
        async with Client(create_server(gateway)) as mcp:
            first = await mcp.call_tool('describe_applicant_pool', {'job_id': values['job']['id']})
            values['cv'].screening_revision += 1; db.commit()
            result = await mcp.call_tool('find_requirement_bottlenecks', {'job_id': values['job']['id'], 'snapshot_hash': first.structured_content['snapshot_hash']})
            assert result.is_error
    asyncio.run(exercise())
    db.refresh(row)
    assert row.status == 'ready'


def test_child_environment_does_not_forward_provider_keys(monkeypatch):
    monkeypatch.setenv('GEMINI_API_KEY', 'fictional-private-key')
    monkeypatch.setenv('POSTGRES_PASSWORD', 'fictional-database-secret')
    parameters = server_parameters('x' * 40)
    assert 'GEMINI_API_KEY' not in parameters.env and 'POSTGRES_PASSWORD' not in parameters.env
    assert parameters.env['NIYOGAYNA_MCP_SESSION'] == 'x' * 40
    assert parameters.args == ['-m', 'app.integrations.recruitment_mcp']


def test_identity_redaction_and_missing_secret_files(tmp_path):
    value = redact({'quote': 'Alex Example alex@example.com +8801712345678', 'cv_id': 'record-id', 'snapshot_hash': '1234567890' + 'a' * 54}, ['Alex Example'])
    assert value['snapshot_hash'] == '1234567890' + 'a' * 54
    assert 'Alex Example' not in value['quote'] and 'alex@example.com' not in value['quote']
    assert value['cv_id'] == 'record-id'


def test_mcp_rejects_missing_private_sessions_and_oversized_output(tmp_path):
    with pytest.raises(ToolError):
        read_session(tmp_path / "missing")
    file = tmp_path / "session"
    file.write_text("not a token", encoding="utf-8")
    with pytest.raises(ToolError):
        read_session(file)
    with pytest.raises(ToolError, match="output limit"):
        bounded({"data": "x" * 160001})



def test_mcp_login_rotation_private_file_and_logout(client, db, tmp_path, monkeypatch, capsys):
    gateway = RecruitmentGateway("http://testserver", tmp_path / "private" / "session.token")
    original_client = httpx.Client

    def handle(request):
        response = client.post(request.url.path, content=request.content, headers={
            "Content-Type": "application/json", "X-Requested-With": "NiyogAyna",
            "Cookie": request.headers.get("cookie", "")})
        return httpx.Response(response.status_code, headers=response.headers, content=response.content)

    monkeypatch.setattr(httpx, "Client", lambda **kwargs: original_client(**kwargs, transport=httpx.MockTransport(handle)))
    monkeypatch.setattr("builtins.input", lambda prompt: "interviewer@example.com")
    monkeypatch.setattr("getpass.getpass", lambda prompt: "sample-password-123")
    login_session(gateway)
    first = read_session(gateway.session_file)
    login_session(gateway)
    second = read_session(gateway.session_file)
    assert first != second
    from app.shared.auth.models import AuthSession
    from app.shared.auth.security import hash_token
    db.expire_all()
    assert db.get(AuthSession, hash_token(first)) is None
    assert db.get(AuthSession, hash_token(second)) is not None
    assert first not in capsys.readouterr().out
    logout_session(gateway)
    db.expire_all()
    assert not gateway.session_file.exists() and db.get(AuthSession, hash_token(second)) is None
