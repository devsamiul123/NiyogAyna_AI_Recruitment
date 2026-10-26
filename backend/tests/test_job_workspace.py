import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import UUID

import pytest
from sqlalchemy import inspect, select

from app.modules.jobs.workspace.client import WorkspaceClient, WorkspaceUnavailable, server_parameters
from app.modules.jobs.workspace.models import JobWorkspaceEvent
from app.modules.jobs.workspace.router import explicit_chat_sequence, explicit_weight_targets, parse_decision, provided_links
from app.modules.jobs.workspace.service import adjusted_weight_targets, adjusted_weights


def create_job(client):
    response = client.post("/api/v1/jobs", json={"title": "Developer", "description": "Build and maintain applications."})
    assert response.status_code == 201
    return response.json()


def test_single_weight_adjustment_preserves_relative_balance_and_exact_total():
    assert adjusted_weights(None, "technical_skills", 60) == {
        "technical_skills": 60, "relevant_experience": 24, "qualifications": 16}
    assert adjusted_weights({"technical_skills": 0, "relevant_experience": 0, "qualifications": 100}, "qualifications", 0) == {
        "qualifications": 0, "technical_skills": 50, "relevant_experience": 50}
    with pytest.raises(ValueError):
        adjusted_weights(None, "technical_skills", True)


def test_one_two_and_three_explicit_weights_keep_the_total_at_100():
    assert adjusted_weight_targets(None, {"technical_skills": 65}) == {
        "technical_skills": 65, "relevant_experience": 21, "qualifications": 14}
    assert adjusted_weight_targets(None, {"technical_skills": 65, "relevant_experience": 25}) == {
        "technical_skills": 65, "relevant_experience": 25, "qualifications": 10}
    assert adjusted_weight_targets(None, {"technical_skills": 60, "relevant_experience": 25, "qualifications": 15}) == {
        "technical_skills": 60, "relevant_experience": 25, "qualifications": 15}
    with pytest.raises(ValueError, match="must total 100"):
        adjusted_weight_targets(None, {"technical_skills": 60, "relevant_experience": 25, "qualifications": 10})
    with pytest.raises(ValueError, match="exceed 100"):
        adjusted_weight_targets(None, {"technical_skills": 80, "relevant_experience": 25})
    assert explicit_weight_targets("make technical score weight 65% and expereince score weight 25%") == {
        "technical_skills": 65, "relevant_experience": 25}
    assert explicit_weight_targets("set technical 60%, experience 25%, qualifications 15%") == {
        "technical_skills": 60, "relevant_experience": 25, "qualifications": 15}


def test_weight_change_is_versioned_and_history_records_approval_and_intake(client, db):
    job = create_job(client)
    job_id = job["id"]
    assert "job_workspace_events" in inspect(db.get_bind()).get_table_names()
    response = client.post(f"/api/v1/jobs/{job_id}/workspace/weights",
        json={"base_version": job["current_version"], "dimension": "technical_skills", "percentage": 60})
    assert response.status_code == 200
    changed = response.json()
    assert changed["score_weights"] == {"technical_skills": 60, "relevant_experience": 24, "qualifications": 16}
    assert changed["current_version"] > job["current_version"]
    stale = client.post(f"/api/v1/jobs/{job_id}/workspace/weights",
        json={"base_version": job["current_version"], "dimension": "qualifications", "percentage": 15})
    assert stale.status_code == 409
    approval = client.post(f"/api/v1/jobs/{job_id}/approve", json={"base_version": changed["current_version"]})
    assert approval.status_code == 200
    opened = client.put(f"/api/v1/jobs/{job_id}/intake", json={"base_version": changed["current_version"], "status": "open"})
    assert opened.status_code == 200
    timeline = client.get(f"/api/v1/jobs/{job_id}/workspace")
    assert timeline.status_code == 200
    assert {row["kind"] for row in timeline.json()["history"]} >= {"weights", "approval", "intake"}
    first = client.get(f"/api/v1/jobs/{job_id}/workspace?limit=2").json()
    older = client.get(f"/api/v1/jobs/{job_id}/workspace?offset=2&limit=2").json()
    assert first["history_has_more"] and older["history"]
    assert {item["id"] for item in first["history"]}.isdisjoint(item["id"] for item in older["history"])
    assert db.scalar(select(JobWorkspaceEvent).where(JobWorkspaceEvent.job_id == UUID(job_id))) is not None


def test_multiple_weight_targets_update_once_and_validate_total(client):
    job = create_job(client)
    path = f"/api/v1/jobs/{job['id']}/workspace/weights"
    two = client.post(path, json={"base_version": job["current_version"],
        "weights": {"technical_skills": 65, "relevant_experience": 25}})
    assert two.status_code == 200
    assert two.json()["score_weights"] == {"technical_skills": 65, "relevant_experience": 25, "qualifications": 10}
    three = client.post(path, json={"base_version": two.json()["current_version"],
        "weights": {"technical_skills": 60, "relevant_experience": 25, "qualifications": 15}})
    assert three.status_code == 200
    assert three.json()["score_weights"] == {"technical_skills": 60, "relevant_experience": 25, "qualifications": 15}
    invalid = client.post(path, json={"base_version": three.json()["current_version"],
        "weights": {"technical_skills": 60, "relevant_experience": 25, "qualifications": 10}})
    assert invalid.status_code == 422


def test_workspace_blocks_other_interviewers_and_candidates(client, db):
    from app.shared.auth.models import User
    from app.shared.auth.security import hash_password

    job = create_job(client)
    other = User(email="other@example.com", full_name="Other Interviewer", role="interviewer",
        password_hash=hash_password("sample-password-123"))
    db.add(other)
    db.commit()
    login = client.post("/api/v1/auth/login", json={"email": "other@example.com", "password": "sample-password-123"})
    assert login.status_code == 200
    assert client.get(f"/api/v1/jobs/{job['id']}/workspace").status_code == 404
    assert client.post(f"/api/v1/jobs/{job['id']}/workspace/tunnel", json={"base_version": job["current_version"]}).status_code == 404
    client.post("/api/v1/auth/login", json={"email": "candidate@example.com", "password": "sample-password-123"})
    assert client.get(f"/api/v1/jobs/{job['id']}/workspace").status_code == 403


def test_chat_uses_selected_model_then_calls_scoped_mcp_tool(client, monkeypatch):
    from app.integrations.ai import Providers
    from app.modules.jobs.workspace import router as workspace_router

    job = create_job(client)
    observed = {}

    async def generated(self, provider, model, prompt):
        observed["model"] = (provider, model)
        return '{"action":"open_applications"}'

    class FakeWorkspaceClient:
        def __init__(self, token):
            assert token

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def call(self, name, arguments):
            observed["tool"] = (name, arguments)
            return {"intake_status": "open"}

    monkeypatch.setattr(Providers, "generate", generated)
    monkeypatch.setattr(workspace_router, "WorkspaceClient", FakeWorkspaceClient)
    monkeypatch.setattr(workspace_router, "owned_job", lambda *_: pytest.fail("chat must not hold a job row lock during MCP dispatch"))
    response = client.post(f"/api/v1/jobs/{job['id']}/workspace/chat", json={
        "message": "Open applications", "provider": "gemini", "model": "gemini-test", "base_version": job["current_version"]})
    assert response.status_code == 200
    assert observed["model"] == ("gemini", "gemini-test")
    assert observed["tool"] == ("open_applications", {"job_id": job["id"], "base_version": job["current_version"]})


def test_chat_dispatches_all_requested_weights_in_one_mcp_call(client, monkeypatch):
    from app.integrations.ai import Providers
    from app.modules.jobs.workspace import router as workspace_router

    job = create_job(client)
    observed = []

    async def generated(self, provider, model, prompt):
        return '{"action":"edit_score_weights","dimension":"technical_skills","percentage":65}'

    class FakeWorkspaceClient:
        def __init__(self, token):
            assert token

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def call(self, name, arguments):
            observed.append((name, arguments))
            return {"score_weights": {"technical_skills": 65, "relevant_experience": 25, "qualifications": 10}}

    monkeypatch.setattr(Providers, "generate", generated)
    monkeypatch.setattr(workspace_router, "WorkspaceClient", FakeWorkspaceClient)
    response = client.post(f"/api/v1/jobs/{job['id']}/workspace/chat", json={
        "message": "make technical score weight 65% and expereince score weight 25%",
        "provider": "gemini", "model": "gemini-test", "base_version": job["current_version"]})
    assert response.status_code == 200
    assert observed == [("edit_score_weights", {"job_id": job["id"], "base_version": job["current_version"],
        "weights": {"technical_skills": 65, "relevant_experience": 25}})]


@pytest.mark.parametrize("model_output", [
    '{"action":"publish_application","platform":"blogger"}',
    "not valid JSON",
])
def test_chat_runs_explicit_open_tunnel_publish_sequence(client, monkeypatch, model_output):
    from app.integrations.ai import Providers
    from app.modules.jobs.workspace import router as workspace_router

    job = create_job(client)
    observed = []

    async def generated(self, provider, model, prompt):
        return model_output

    class FakeWorkspaceClient:
        def __init__(self, token):
            assert token

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def call(self, name, arguments):
            observed.append((name, arguments))
            return {"intake_status": "open"} if name == "open_applications" else {"status": "starting"} if name == "start_live_tunnel" else {"status": "queued"}

    async def ready():
        return True

    monkeypatch.setattr(Providers, "generate", generated)
    monkeypatch.setattr(workspace_router, "WorkspaceClient", FakeWorkspaceClient)
    monkeypatch.setattr(workspace_router, "live_link_ready", ready)
    response = client.post(f"/api/v1/jobs/{job['id']}/workspace/chat", json={
        "message": "open the application, start live server and publish it to blogger",
        "provider": "gemini", "model": "gemini-test", "base_version": job["current_version"]})
    assert response.status_code == 200
    assert response.json()["status"] == "complete"
    assert [name for name, _ in observed] == ["open_applications", "start_live_tunnel", "publish_application"]
    assert all(arguments["base_version"] == job["current_version"] for _, arguments in observed)
    assert observed[-1][1]["platform"] == "blogger"


def test_chat_waits_for_live_url_and_reports_partial_completion(client, monkeypatch):
    from app.integrations.ai import Providers
    from app.modules.jobs.workspace import router as workspace_router

    job = create_job(client)
    observed = []

    async def generated(self, provider, model, prompt):
        return '{"actions":["open_applications","start_live_tunnel","publish_application"],"platform":"blogger"}'

    class FakeWorkspaceClient:
        def __init__(self, token):
            assert token

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def call(self, name, arguments):
            observed.append(name)
            return {"status": "starting"}

    async def not_ready():
        return False

    monkeypatch.setattr(Providers, "generate", generated)
    monkeypatch.setattr(workspace_router, "WorkspaceClient", FakeWorkspaceClient)
    monkeypatch.setattr(workspace_router, "live_link_ready", not_ready)
    response = client.post(f"/api/v1/jobs/{job['id']}/workspace/chat", json={
        "message": "open the application, start live server and publish it to blogger",
        "provider": "gemini", "model": "gemini-test", "base_version": job["current_version"]})
    assert response.status_code == 200
    assert response.json()["status"] == "partial"
    assert "Publication was not queued" in response.json()["message"]
    assert observed == ["open_applications", "start_live_tunnel"]


def test_chat_stops_after_a_failed_tool_without_publishing(client, monkeypatch):
    from app.integrations.ai import Providers
    from app.modules.jobs.workspace import router as workspace_router

    job = create_job(client)
    observed = []

    async def generated(self, provider, model, prompt):
        return '{"actions":["open_applications","start_live_tunnel","publish_application"],"platform":"blogger"}'

    class FakeWorkspaceClient:
        def __init__(self, token):
            assert token

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def call(self, name, arguments):
            observed.append(name)
            if name == "start_live_tunnel":
                raise WorkspaceUnavailable("Enable QUICK_TUNNEL_ENABLED on the server first")
            return {"intake_status": "open"}

    monkeypatch.setattr(Providers, "generate", generated)
    monkeypatch.setattr(workspace_router, "WorkspaceClient", FakeWorkspaceClient)
    response = client.post(f"/api/v1/jobs/{job['id']}/workspace/chat", json={
        "message": "open the application, start live server and publish it to blogger",
        "provider": "gemini", "model": "gemini-test", "base_version": job["current_version"]})
    assert response.status_code == 200
    assert response.json()["status"] == "partial"
    assert "QUICK_TUNNEL_ENABLED" in response.json()["message"]
    assert observed == ["open_applications", "start_live_tunnel"]


@pytest.mark.parametrize("instruction, field, value", [
    ("use Google Form https://forms.gle/sample-form and publish it to blogger",
     "google_form_url", "https://forms.gle/sample-form"),
    ("use application link https://jobs.example.com/apply?job={job_id} and publish it to blogger",
     "application_base_url", "https://jobs.example.com"),
])
def test_chat_saves_supplied_links_before_publishing_without_a_tunnel(client, monkeypatch, instruction, field, value):
    from app.integrations.ai import Providers
    from app.modules.jobs.workspace import router as workspace_router

    job = create_job(client)
    observed = []

    async def generated(self, provider, model, prompt):
        return '{"action":"publish_application","platform":"blogger"}'

    class FakeWorkspaceClient:
        def __init__(self, token):
            assert token

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def call(self, name, arguments):
            observed.append((name, arguments))
            return {"google_form_url": arguments.get("google_form_url", ""),
                "application_base_url": arguments.get("application_base_url", "")} if name == "save_application_links" else {"status": "queued"}

    monkeypatch.setattr(Providers, "generate", generated)
    monkeypatch.setattr(workspace_router, "WorkspaceClient", FakeWorkspaceClient)
    response = client.post(f"/api/v1/jobs/{job['id']}/workspace/chat", json={
        "message": instruction.format(job_id=job["id"]), "provider": "gemini", "model": "gemini-test",
        "base_version": job["current_version"]})
    assert response.status_code == 200
    assert response.json()["steps"] == ["save_application_links", "publish_application"]
    assert observed[0][0] == "save_application_links" and observed[0][1][field] == value
    assert observed[1][0] == "publish_application" and observed[1][1]["platform"] == "blogger"


def test_chat_link_update_preserves_other_saved_link(client, db, monkeypatch):
    from app.integrations.ai import Providers
    from app.modules.jobs.models import Job
    from app.modules.jobs.workspace import router as workspace_router

    job = create_job(client)
    saved = db.get(Job, UUID(job["id"]))
    saved.application_base_url = "https://existing.example.com"
    db.commit()
    observed = []

    async def generated(self, provider, model, prompt):
        return '{"action":"explain"}'

    class FakeWorkspaceClient:
        def __init__(self, token):
            assert token

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def call(self, name, arguments):
            observed.append((name, arguments))
            return {"google_form_url": arguments["google_form_url"]}

    monkeypatch.setattr(Providers, "generate", generated)
    monkeypatch.setattr(workspace_router, "WorkspaceClient", FakeWorkspaceClient)
    response = client.post(f"/api/v1/jobs/{job['id']}/workspace/chat", json={
        "message": "save Google Form https://forms.gle/another-form", "provider": "gemini", "model": "gemini-test",
        "base_version": job["current_version"]})
    assert response.status_code == 200
    assert observed[0][0] == "save_application_links"
    assert observed[0][1]["application_base_url"] == "https://existing.example.com"
    assert observed[0][1]["google_form_url"] == "https://forms.gle/another-form"
    with pytest.raises(Exception):
        provided_links("use application link https://jobs.example.com/apply?job=wrong", UUID(job["id"]))


def test_chat_carries_changed_job_version_to_the_next_tool(client, monkeypatch):
    from app.integrations.ai import Providers
    from app.modules.jobs.workspace import router as workspace_router

    job = create_job(client)
    observed = []

    async def generated(self, provider, model, prompt):
        return '{"actions":["edit_score_weights","approve_jd"],"weights":{"technical_skills":65}}'

    class FakeWorkspaceClient:
        def __init__(self, token):
            assert token

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def call(self, name, arguments):
            observed.append((name, arguments))
            return {"current_version": 7} if name == "edit_score_weights" else {"approved_version": 7}

    monkeypatch.setattr(Providers, "generate", generated)
    monkeypatch.setattr(workspace_router, "WorkspaceClient", FakeWorkspaceClient)
    response = client.post(f"/api/v1/jobs/{job['id']}/workspace/chat", json={
        "message": "set technical weight 65% and approve JD",
        "provider": "gemini", "model": "gemini-test", "base_version": job["current_version"]})
    assert response.status_code == 200
    assert observed[0][1]["base_version"] == job["current_version"]
    assert observed[1][1]["base_version"] == 7


def test_chat_rejects_implicit_publication_and_invalid_model_output(client, monkeypatch):
    from app.integrations.ai import Providers

    job = create_job(client)

    async def generated(self, provider, model, prompt):
        return '{"action":"publish_application","platform":"blogger"}'

    monkeypatch.setattr(Providers, "generate", generated)
    response = client.post(f"/api/v1/jobs/{job['id']}/workspace/chat", json={
        "message": "What happens next?", "provider": "gemini", "model": "gemini-test", "base_version": job["current_version"]})
    assert response.status_code == 422
    with pytest.raises(Exception):
        parse_decision('{"action":"delete_everything"}')
    assert parse_decision('{"action":"save_application_links"}').action == "save_application_links"
    assert [item[0] for item in explicit_chat_sequence("open the application, start live server and publish it to blogger")] == [
        "open_applications", "start_live_tunnel", "publish_application"]
    assert explicit_chat_sequence("publish JD to Blogger") == [("publish_application", "blogger")]
    assert explicit_chat_sequence("do not publish it to blogger") == []


def test_job_workspace_stdio_exposes_versioned_write_tools_with_session(client):
    job = create_job(client)
    token = client.cookies.get("niyogayna_session")
    received = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            received.append(("POST", self.path, data, self.headers.get("Cookie")))
            if self.path.endswith("/approve"):
                self.reply({"detail": "Approve the current saved JD first"}, status=409)
                return
            self.reply({"score_weights": {"technical_skills": 60, "relevant_experience": 24, "qualifications": 16}})

        def do_PUT(self):
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            received.append(("PUT", self.path, data, self.headers.get("Cookie")))
            self.reply({"intake_status": "open"})

        def reply(self, value, status=200):
            raw = json.dumps(value).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *args):
            pass

    api = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=api.serve_forever, daemon=True)
    thread.start()
    parameters = server_parameters(token)
    parameters.env["NIYOGAYNA_MCP_API_URL"] = f"http://127.0.0.1:{api.server_port}"

    async def exercise():
        async with WorkspaceClient(token, parameters) as mcp:
            args = {"job_id": job["id"], "base_version": job["current_version"]}
            weights = await mcp.call("edit_score_weights", {**args, "dimension": "technical_skills", "percentage": 60})
            multiple = await mcp.call("edit_score_weights", {**args, "weights": {"technical_skills": 65, "relevant_experience": 25}})
            intake = await mcp.call("open_applications", args)
            with pytest.raises(WorkspaceUnavailable, match="Approve the current saved JD first"):
                await mcp.call("approve_job_description", args)
            assert weights["score_weights"]["technical_skills"] == 60 and multiple["score_weights"]
            assert intake["intake_status"] == "open"

    async def fail_outside_context():
        async with WorkspaceClient(token, parameters) as mcp:
            await mcp.call("approve_job_description", {"job_id": job["id"], "base_version": job["current_version"]})

    try:
        asyncio.run(exercise())
        with pytest.raises(WorkspaceUnavailable, match="Approve the current saved JD first"):
            asyncio.run(fail_outside_context())
        assert [item[1] for item in received] == [f"/api/v1/jobs/{job['id']}/workspace/weights"] * 2 + [
            f"/api/v1/jobs/{job['id']}/intake", f"/api/v1/jobs/{job['id']}/approve", f"/api/v1/jobs/{job['id']}/approve"]
        assert all(item[3] == "niyogayna_session=" + token for item in received)
        assert received[0][2]["percentage"] == 60
        assert received[1][2]["weights"] == {"technical_skills": 65, "relevant_experience": 25}
        assert received[2][2]["status"] == "open"
    finally:
        api.shutdown()
        api.server_close()
        thread.join(timeout=5)
