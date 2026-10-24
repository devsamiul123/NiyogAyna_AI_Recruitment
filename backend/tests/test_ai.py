import asyncio
import json
from uuid import UUID
import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker
from app.core.config import Settings, get_settings
from app.core.logging import log_event, setup_logging
from app.integrations.ai import ProviderError, Providers, get_providers, provider_options
from app.main import app
from app.shared.ai.models import AIJob
from app.shared.auth.models import User
from app.shared.auth.security import hash_password
from app.shared.ai.worker import TextGenerationWorker
from test_auth import login

class FakeProviders:
    def __init__(self, responses=None):
        self.responses = list(responses or [" A sample answer "])
        self.calls = 0

    async def models(self, provider, refresh=False):
        return [{"id": "sample-model", "label": "Sample model"}]

    async def generate(self, provider, model, prompt):
        self.calls += 1
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response

async def no_sleep(delay):
    return None

def new_job(client, **values):
    response = client.post("/api/v1/ai/jobs", json={"provider": "ollama", "model": "sample-model", "prompt": " Explain shared state ", **values})
    assert response.status_code == 202
    return response.json()

def worker(db, providers):
    return TextGenerationWorker(sessionmaker(bind=db.bind, expire_on_commit=False), providers, Settings(), no_sleep)

@pytest.mark.parametrize("provider", ["ollama", "gemini", "mistral", "groq", "openrouter", "cloudflare"])
def test_provider_catalog_and_generation(provider):
    settings = Settings(gemini_api_key="private-key", mistral_api_key="private-key", groq_api_key="private-key", openrouter_api_key="private-key", cloudflare_api_token="private-key", cloudflare_account_id="sampleaccount")
    calls = []
    extra_models = []
    def respond(request):
        calls.append(request)
        if request.url.path == "/api/show":
            return httpx.Response(200, json={"capabilities": ["completion"]})
        if request.method == "GET":
            data = {"ollama": {"models": [{"name": "sample-model"}, {"name": "sample-cloud:cloud", "remote_host": "https://ollama.com"}, *extra_models]}, "gemini": {"models": [{"name": "models/sample-model", "supportedGenerationMethods": ["generateContent"]}]},
                    "cloudflare": {"success": True, "result": [{"name": "@cf/sample-model", "task": {"name": "Text Generation"}}]},
                    "openrouter": {"data": [{"id": "sample-model:free", "architecture": {"output_modalities": ["text"], "input_modalities": ["text"]}, "pricing": {"prompt": "0", "completion": "0"}}, {"id": "paid-model", "pricing": {"prompt": "1", "completion": "1"}}]}}
            return httpx.Response(200, json=data.get(provider, {"data": [{"id": "sample-model", "capabilities": {"completion_chat": True}}]}))
        payload = json.loads(request.content)
        assert "max_tokens" in payload or "generationConfig" in payload or "options" in payload
        data = {"ollama": {"response": "answer"}, "gemini": {"candidates": [{"content": {"parts": [{"text": "answer"}]}}]}, "cloudflare": {"success": True, "result": {"response": "answer"}}}
        return httpx.Response(200, json=data.get(provider, {"choices": [{"message": {"content": "answer"}}]}))
    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            providers = Providers(client, settings)
            models = await providers.models(provider)
            assert len(models) == 1
            assert await providers.generate(provider, models[0]["id"], "sample prompt") == "answer"
            assert len(calls) == (3 if provider == "ollama" else 2)
            if provider == "gemini":
                assert calls[-1].headers["x-goog-api-key"] == "private-key"
                assert "private-key" not in str(calls[-1].url)
            if provider == "openrouter":
                with pytest.raises(ProviderError) as exc:
                    await providers.generate(provider, "paid-model", "prompt")
                assert exc.value.code == "model_unavailable" and len(calls) == 3
            if provider == "ollama":
                extra_models.append({"name": "new-model"})
                assert await providers.generate(provider, "new-model", "prompt") == "answer"
                assert len(calls) == 7
    asyncio.run(check())

@pytest.mark.parametrize("status,code,retryable", [(401, "provider_auth", False), (403, "provider_auth", False), (400, "provider_http", False), (429, "rate_limit", True), (503, "provider_http", True)])
def test_provider_errors_are_safe(status, code, retryable):
    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(status, json={"error": "private prompt and key"}, headers={"Retry-After": "1"}))) as client:
            with pytest.raises(ProviderError) as exc:
                await Providers(client, Settings()).request("ollama", "POST", "/api/generate")
            assert exc.value.code == code and exc.value.retryable is retryable
            assert "private" not in str(exc.value)
    asyncio.run(check())

def test_provider_timeout_bad_data_and_long_retry_after():
    def timeout(request):
        raise httpx.ReadTimeout("secret URL", request=request)
    async def check():
        for respond, code, retryable in [(timeout, "timeout", True), (lambda request: httpx.Response(200, text="private malformed data"), "provider_response", False),
                                         (lambda request: httpx.Response(429, headers={"Retry-After": "9999"}), "rate_limit", False)]:
            async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
                with pytest.raises(ProviderError) as exc:
                    await Providers(client, Settings()).request("ollama", "GET", "/api/tags")
                assert exc.value.code == code and exc.value.retryable is retryable
    asyncio.run(check())

def test_queue_success_persistence_and_events(client, db):
    fake = FakeProviders()
    app.dependency_overrides[get_providers] = lambda: fake
    assert client.get("/api/v1/ai/models?provider=ollama").json()[0]["id"] == "sample-model"
    job = new_job(client)
    assert job["status"] == "queued" and job["attempts"] == 0 and "prompt" not in job
    assert fake.calls == 0
    assert asyncio.run(worker(db, fake).run_one())
    updated = client.get(f"/api/v1/ai/jobs/{job['id']}").json()
    assert updated["status"] == "succeeded" and updated["progress"] == 100 and updated["result"] == "A sample answer"
    stages = [event["stage"] for event in client.get(f"/api/v1/ai/jobs/{job['id']}/events").json()]
    assert stages == ["queued", "prepare", "prepare", "generate", "validate", "complete"]
    with TestClient(app) as restarted:
        restarted.cookies.update(client.cookies)
        assert restarted.get(f"/api/v1/ai/jobs/{job['id']}").json()["result"] == "A sample answer"
    assert client.post(f"/api/v1/ai/jobs/{job['id']}/retry").status_code == 409

@pytest.mark.parametrize("responses,expected_calls,status", [([ProviderError("rate_limit", "Rate limited", True, 1), "ok"], 2, "succeeded"),
    ([ProviderError("provider_auth", "Credentials rejected")], 1, "failed"), ([" ", "ok"], 2, "succeeded"),
    ([ProviderError("timeout", "Timed out", True)] * 3, 3, "failed")])
def test_graph_retry_policy(client, db, responses, expected_calls, status):
    job = new_job(client)
    fake = FakeProviders(responses)
    asyncio.run(worker(db, fake).run_one())
    result = client.get(f"/api/v1/ai/jobs/{job['id']}").json()
    assert result["status"] == status and result["attempts"] == expected_calls and fake.calls == expected_calls
    events = client.get(f"/api/v1/ai/jobs/{job['id']}/events").json()
    assert any(event["status"] == "retry_wait" for event in events) is (expected_calls > 1)
    assert result["next_retry_at"] is None

def test_failure_manual_retry_and_recovery(client, db):
    job = new_job(client)
    runner = worker(db, FakeProviders([RuntimeError("private detail")]))
    asyncio.run(runner.run_one())
    failed = client.get(f"/api/v1/ai/jobs/{job['id']}").json()
    assert failed["error_code"] == "internal" and "private" not in failed["error_message"]
    assert client.post(f"/api/v1/ai/jobs/{job['id']}/retry").json()["attempts"] == 0
    assert client.post(f"/api/v1/ai/jobs/{job['id']}/retry").status_code == 409
    claimed = runner.claim()
    assert claimed and runner.claim() is None
    assert runner.recover() == 1
    assert client.get(f"/api/v1/ai/jobs/{job['id']}").json()["error_code"] == "interrupted"
    client.post(f"/api/v1/ai/jobs/{job['id']}/retry")
    asyncio.run(worker(db, FakeProviders()).run_one())
    assert client.get(f"/api/v1/ai/jobs/{job['id']}").json()["status"] == "succeeded"

def test_api_stays_responsive_during_model_wait(client, db):
    new_job(client)
    async def check():
        started, release = asyncio.Event(), asyncio.Event()
        class SlowProvider(FakeProviders):
            async def generate(self, provider, model, prompt):
                started.set()
                await release.wait()
                return "ok"
        task = asyncio.create_task(worker(db, SlowProvider()).run_one())
        await asyncio.wait_for(started.wait(), timeout=5)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as api:
            response = await asyncio.wait_for(api.get("/health/live"), timeout=1)
            assert response.json() == {"status": "ok"} and not task.done()
        release.set()
        await task
    asyncio.run(check())

def test_ai_authorization_and_owner_isolation(client, db):
    job = new_job(client)
    db.add(User(email="other@example.com", full_name="Other Interviewer", role="interviewer", password_hash=hash_password("sample-password-123")))
    db.commit()
    login(client, email="other@example.com")
    assert client.get("/api/v1/ai/jobs").json() == []
    for suffix, method in [("", "get"), ("/events", "get"), ("/retry", "post")]:
        assert getattr(client, method)(f"/api/v1/ai/jobs/{job['id']}{suffix}").status_code == 404
    login(client, "candidate")
    assert client.get("/api/v1/ai/providers").status_code == 403
    assert client.post("/api/v1/ai/jobs", json={}).status_code == 403
    with TestClient(app) as anonymous:
        assert anonymous.get("/api/v1/ai/jobs").status_code == 401

def test_ai_admin_is_denied(admin_client):
    assert admin_client.get("/api/v1/ai/providers").status_code == 403

def test_queue_input_limits_configuration_and_capacity(client, monkeypatch):
    assert client.post("/api/v1/ai/jobs", json={"provider": "ollama", "model": "bad?key=private", "prompt": "test"}).status_code == 422
    assert client.post("/api/v1/ai/jobs", json={"provider": "ollama", "model": "test", "prompt": " "}).status_code == 422
    assert client.post("/api/v1/ai/jobs", json={"provider": "groq", "model": "test", "prompt": "test"}).status_code == 503
    monkeypatch.setenv("AI_MAX_PENDING_JOBS", "1")
    get_settings.cache_clear()
    new_job(client)
    assert client.post("/api/v1/ai/jobs", json={"provider": "ollama", "model": "test", "prompt": "test"}).status_code == 429
    assert "private" not in client.get("/api/v1/ai/providers").text
    assert len(provider_options(Settings())) == 6

def test_structured_logs_exclude_sensitive_data(client, db, tmp_path, monkeypatch):
    monkeypatch.setenv("LOG_DIR", str(tmp_path))
    get_settings.cache_clear()
    setup_logging("test")
    job = new_job(client, prompt="personal@example.com private-prompt", model="private@example.com")
    asyncio.run(worker(db, FakeProviders(["private-output"])).run_one())
    client.get("/api/v1/jobs?private-key=secret")
    log_event("TEST", "safe_event", password="secret", prompt="private-prompt", api_key="private-key")
    text = (tmp_path / "test.jsonl").read_text()
    assert all(value not in text for value in ["personal@example.com", "private-prompt", "private-output", "private@example.com", "private-key", "secret"])
    records = [json.loads(line) for line in text.splitlines()]
    assert all({"timestamp", "tag", "event", "level"} <= record.keys() for record in records)
    assert any(record.get("job_id") == job["id"] for record in records)
    assert any(record.get("request_id") for record in records)
