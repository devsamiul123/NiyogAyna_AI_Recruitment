import asyncio
import json
from pathlib import Path
from uuid import uuid4
import httpx
import pytest
from mcp import Client
from mcp.server.mcpserver.exceptions import ToolError
from app.main import app
from app.integrations.recruitment_mcp import RecruitmentGateway, bounded, create_server, evidence_projection, login_session, logout_session, read_session
from app.modules.auth.models import User
from app.modules.auth.security import hash_password
from test_assessments import assessment_sources, save, another_candidate
from test_auth import login


def gateway_for(client, tmp_path):
    path = tmp_path / "interviewer.token"
    path.write_text(client.cookies.get("niyogayna_session"), encoding="utf-8")
    path.chmod(0o600)
    return RecruitmentGateway("http://testserver", path, httpx.ASGITransport(app=app))


def test_mcp_discovery_evidence_ranking_and_comparison_are_read_only(client, db, tmp_path, assessment_sources):
    values = assessment_sources
    saved = save(client, values)
    other = another_candidate(db, values)
    save(client, other)
    gateway = gateway_for(client, tmp_path)

    async def exercise():
        async with Client(create_server(gateway), raise_exceptions=True) as mcp:
            tools = await mcp.list_tools()
            assert {tool.name for tool in tools.tools} == {"list_completed_candidates", "get_candidate_evidence", "get_job_ranking", "compare_candidates"}
            assert all(tool.annotations.read_only_hint for tool in tools.tools)
            evidence = await mcp.call_tool("get_candidate_evidence", {"interview_id": str(values["interview"].id)})
            assert not evidence.is_error, evidence
            data = evidence.structured_content
            assert data["source_hash"] == saved["source_hash"] and not data["stale"]
            assert "name" not in data and "email" not in data and "profile" not in data["cv_score"]
            rounds = await mcp.call_tool("list_completed_candidates", {"job_id": str(values["job"].id)})
            assert not rounds.is_error and len(rounds.structured_content["candidates"]) == 2
            assert "name" not in rounds.structured_content["candidates"][0]
            ranking = await mcp.call_tool("get_job_ranking", {"job_id": str(values["job"].id)})
            assert not ranking.is_error, ranking
            assert "contact" not in ranking.structured_content["candidates"][0]
            compared = await mcp.call_tool("compare_candidates", {"job_id": str(values["job"].id),
                "interview_ids": [str(values["interview"].id), str(other["interview"].id)]})
            assert not compared.is_error and len(compared.structured_content["candidates"]) == 2
            invalid = await mcp.call_tool("get_job_ranking", {"job_id": str(values["job"].id), "limit": 1000})
            assert invalid.is_error
    asyncio.run(exercise())
    assert client.get(values["path"]).json()["saved"]["source_hash"] == saved["source_hash"]


def test_mcp_owner_scope_expiry_and_candidate_rejection(client, db, tmp_path, assessment_sources):
    values = assessment_sources
    save(client, values)
    db.add(User(email="other@example.com", full_name="Other", role="interviewer", password_hash=hash_password("sample-password-123")))
    db.commit()
    login(client, email="other@example.com")
    gateway = gateway_for(client, tmp_path)

    async def rejected():
        async with Client(create_server(gateway)) as mcp:
            result = await mcp.call_tool("get_candidate_evidence", {"interview_id": str(values["interview"].id)})
            assert result.is_error and "not found" in result.content[0].text
            assert values["cv"].filename not in result.content[0].text
    asyncio.run(rejected())
    login(client, "candidate")
    candidate_gateway = gateway_for(client, tmp_path)
    with pytest.raises(ToolError, match="Interviewer access"):
        asyncio.run(candidate_gateway.get(f"/assessments/interviews/{values['interview'].id}"))
    client.post("/api/v1/auth/logout")
    with pytest.raises(ToolError, match="expired or revoked"):
        asyncio.run(candidate_gateway.get(f"/assessments/interviews/{values['interview'].id}"))


def test_mcp_rejects_missing_private_sessions_and_oversized_output(tmp_path):
    with pytest.raises(ToolError):
        read_session(tmp_path / "missing")
    file = tmp_path / "session"
    file.write_text("not a token", encoding="utf-8")
    with pytest.raises(ToolError):
        read_session(file)
    with pytest.raises(ToolError, match="output limit"):
        bounded({"data": "x" * 160001})


def test_mcp_projection_removes_identity_contacts_and_profile(client, db, assessment_sources):
    saved = save(client, assessment_sources)
    result = saved["result"]
    result["qa_summary"] = result["candidate"]["name"] + " alex@example.com +8801712345678"
    result["cv_score"]["profile"] = {"personal_info": "secret address"}
    projected = evidence_projection(saved)
    text = json.dumps(projected)
    assert result["candidate"]["name"] not in text
    assert "alex@example.com" not in text and "+8801712345678" not in text and "secret address" not in text


def test_mcp_returns_stale_metadata_without_starting_new_work(client, db, tmp_path, assessment_sources):
    values = assessment_sources
    save(client, values)
    values["cv"].screening_revision += 1
    db.commit()
    gateway = gateway_for(client, tmp_path)

    async def exercise():
        async with Client(create_server(gateway)) as mcp:
            response = await mcp.call_tool("get_candidate_evidence", {"interview_id": str(values["interview"].id)})
            assert not response.is_error and response.structured_content["stale"]
    asyncio.run(exercise())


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
    from app.modules.auth.models import AuthSession
    from app.modules.auth.security import hash_token
    db.expire_all()
    assert db.get(AuthSession, hash_token(first)) is None
    assert db.get(AuthSession, hash_token(second)) is not None
    assert first not in capsys.readouterr().out
    logout_session(gateway)
    db.expire_all()
    assert not gateway.session_file.exists() and db.get(AuthSession, hash_token(second)) is None


def test_mcp_expired_session_is_rechecked_on_each_read(client, db, tmp_path, assessment_sources):
    from datetime import datetime, timedelta, timezone
    from app.modules.auth.models import AuthSession
    from app.modules.auth.security import hash_token
    gateway = gateway_for(client, tmp_path)
    session = db.get(AuthSession, hash_token(read_session(gateway.session_file)))
    session.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db.commit()
    with pytest.raises(ToolError, match="expired or revoked"):
        asyncio.run(gateway.get(f"/assessments/interviews/{assessment_sources['interview'].id}"))
