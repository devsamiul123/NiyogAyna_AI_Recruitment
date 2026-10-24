import asyncio
from app.integrations.ai import ProviderError
from test_cvs import Profiles, profiles, queue_batch, upload, worker, drain
from test_foundation import make_job


def test_model_deadline_respects_configured_attempt_count(client, db, profiles, processing_policy):
    processing_policy(timeout_seconds=45, max_attempts=2)
    class Slow(Profiles):
        calls = 0
        async def stream_text(self, *args, **kwargs):
            self.calls += 1
            raise TimeoutError()
            yield ""
    job = make_job(client)
    cv_id = upload(client, job["id"]).json()["results"][0]["cv_id"]
    queue_batch(client, job["id"])
    asyncio.run(drain(worker(db, profiles)))
    queue_batch(client, job["id"], operation="analysis")
    provider = Slow()
    asyncio.run(worker(db, provider).run_one())
    detail = client.get(f"/api/v1/cvs/jobs/{job['id']}/files/{cv_id}").json()
    assert provider.calls == 2 and detail["attempts"] == 3
    assert "45 seconds" in detail["error_message"] and detail["sections"]


def test_rate_limit_is_specific_private_and_respects_retry_after(client, db, profiles, monkeypatch):
    class Limited(Profiles):
        async def stream_text(self, *args, **kwargs):
            raise ProviderError("rate_limit", "PRIVATE provider body", True, 42)
            yield ""
    waits = []
    async def sleep(delay):
        waits.append(delay)
    monkeypatch.setattr("app.modules.cv_workspace.collection.worker.asyncio.sleep", sleep)
    job = make_job(client)
    cv_id = upload(client, job["id"]).json()["results"][0]["cv_id"]
    queue_batch(client, job["id"])
    asyncio.run(drain(worker(db, profiles)))
    queue_batch(client, job["id"], operation="analysis")
    asyncio.run(worker(db, Limited()).run_one())
    detail = client.get(f"/api/v1/cvs/jobs/{job['id']}/files/{cv_id}").json()
    assert waits == [42, 42] and detail["attempts"] == 4
    assert "quota" in detail["error_message"] and "PRIVATE" not in detail["error_message"]
