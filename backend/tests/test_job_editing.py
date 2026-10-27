import asyncio
from datetime import datetime, timedelta, timezone
from uuid import UUID
import pytest
from sqlalchemy import func, select
from app.integrations.ai import get_providers
from app.main import app
from app.shared.ai.models import AIJob, AIJobEvent
from app.shared.auth.models import User
from app.shared.auth.security import hash_password
from app.modules.candidates.models import Candidate
from app.modules.interviews.models import Interview
from app.modules.jobs.models import Job, JobVersion, JobManualUpdate
from app.modules.admin.company_documents.models import CompanyDocument
from test_ai import FakeProviders, worker
from test_auth import login
from test_foundation import make_candidate, make_job
from test_job_generation import create, evidence, output

URL = "/api/v1/jobs"
WEIGHTS = {"technical_skills": 50, "relevant_experience": 30, "qualifications": 20}


def generated(client, db):
    _, chunk = evidence(db)
    job_id = create(client).json()["id"]
    asyncio.run(worker(db, FakeProviders([output(chunk)])).run_one())
    return job_id, chunk


def detail(client, job_id):
    response = client.get(URL + "/" + job_id + "/detail")
    assert response.status_code == 200, response.text
    return response.json()


def revise(client, job_id, base_version, **values):
    app.dependency_overrides[get_providers] = lambda: FakeProviders()
    return client.post(URL + "/" + job_id + "/revise", json={"base_version": base_version,
        "prompt": "Improve the responsibilities", "provider": "ollama", "model": "sample-model", **values})


def test_generated_edit_updates_latest_content_without_snapshots_and_blocks_stale_writes(client, db):
    job_id, _ = generated(client, db)
    response = client.patch(URL + "/" + job_id, json={"title": "Edited title", "description": "User edited body", "base_version": 1})
    assert response.status_code == 200, response.text
    edited = detail(client, job_id)
    assert edited["current_version"] == 2 and edited["sections"] is None
    assert edited["missing_information"] == [] and not edited["recommendations_generated"]
    assert edited["title"] == "Edited title" and edited["description"] == "User edited body"
    assert "versions" not in edited and "version_count" not in edited
    assert db.scalar(select(func.count()).select_from(JobVersion)) == 0
    assert edited["generation_history"][0]["version"] == 2
    assert edited["generation_history"][0]["workflow"] == "manual_update"
    assert edited["generation_history"][0]["prompt"] == "Manual update"
    assert edited["generation_history"][0]["provider"] is None
    assert edited["generation_history"][1]["version"] == 1
    assert client.patch(URL + "/" + job_id, json={"title": "Stale", "description": "Old", "base_version": 1}).status_code == 409
    assert client.patch(URL + "/" + job_id, json={"title": "Blank", "description": " ", "base_version": 2}).status_code == 422
    assert client.patch(URL + "/" + job_id, json={"title": "Extra", "description": "Body", "base_version": 2, "sections": {}}).status_code == 422
    assert detail(client, job_id)["description"] == "User edited body"
    assert db.scalar(select(func.count()).select_from(JobManualUpdate)) == 1
    assert client.patch(URL + "/" + job_id, json={"title": "Edited title", "description": "User edited body", "base_version": 2}).status_code == 200
    assert db.scalar(select(func.count()).select_from(JobManualUpdate)) == 1


def test_regeneration_uses_latest_edits_and_selected_model_and_saves_repeated_updates(client, db):
    job_id, chunk = generated(client, db)
    assert client.patch(URL + "/" + job_id, json={"title": "Python Developer", "description": "Build Python services. Location: Dhaka.", "base_version": 1}).status_code == 200
    response = revise(client, job_id, 2, provider="gemini", prompt="Location: Sylhet. Improve Python responsibilities.")
    assert response.status_code == 202, response.text
    assert revise(client, job_id, 2).status_code == 409
    assert detail(client, job_id)["description"] == "Build Python services. Location: Dhaka."
    class Provider(FakeProviders):
        async def generate(self, provider, model, prompt):
            assert provider == "gemini" and model == "sample-model"
            assert "Python Developer" in prompt and "Build Python services. Location: Dhaka." in prompt
            assert "ADDITIONAL INFORMATION AND CORRECTIONS" in prompt and "Location: Sylhet." in prompt
            return output(chunk, "## Role\nBuild Python services in Sylhet.", "- Missing: Confirm salary.")
    asyncio.run(worker(db, Provider()).run_one())
    revised = detail(client, job_id)
    assert revised["current_version"] == 3 and "Sylhet" in revised["description"]
    assert revised["pending_revision"] is None and revised["generation_history"][0]["status"] == "succeeded"
    assert revised["generation_history"][0]["prompt"] == "Location: Sylhet. Improve Python responsibilities."
    assert revised["generation_history"][0]["version"] == 3 and revised["generation_history"][0]["provider"] == "gemini"
    assert revised["missing_information"] == [{"kind": "missing", "message": "Confirm salary."}]
    assert revise(client, job_id, 3, prompt="Salary: BDT 80,000 per month.").status_code == 202
    class SecondProvider(FakeProviders):
        async def generate(self, provider, model, prompt):
            if prompt.startswith("Review missing job information."):
                return "None"
            assert "Build Python services in Sylhet." in prompt and "Salary: BDT 80,000" in prompt
            return output(chunk, "## Role\nBuild Python services in Sylhet.\n\n## Salary\nBDT 80,000 per month.", "None")
    asyncio.run(worker(db, SecondProvider()).run_one())
    second = detail(client, job_id)
    assert second["current_version"] == 4 and second["missing_information"] == []
    assert [row["version"] for row in second["generation_history"]] == [4, 3, 2, 1]
    assert db.scalar(select(JobVersion)) is None
    requests = db.scalars(select(AIJob).where(AIJob.target_job_id == UUID(job_id))).all()
    assert all(request.input_description is None and request.input_title is None and request.result is None for request in requests)
    events = client.get(URL + "/" + job_id + "/events", params={"generation_id": second["generation"]["id"]}).json()
    assert events and all(event["job_id"] == second["generation"]["id"] for event in events)
    from uuid import uuid4
    assert client.get(URL + "/" + job_id + "/events", params={"generation_id": str(uuid4())}).json() == []


def test_edit_during_regeneration_preserves_edits_and_prevents_overwrite(client, db):
    job_id, chunk = generated(client, db)
    saved = detail(client, job_id)
    assert revise(client, job_id, 1).status_code == 202
    class Provider(FakeProviders):
        async def generate(self, provider, model, prompt):
            assert saved["description"] in prompt.replace("\\n", "\n")
            assert client.patch(URL + "/" + job_id, json={"title": "New human title", "description": "New human body", "base_version": 1}).status_code == 200
            return output(chunk)
    asyncio.run(worker(db, Provider()).run_one())
    current = detail(client, job_id)
    assert current["description"] == "New human body" and current["current_version"] == 2
    assert current["pending_revision"] is None and current["generation_status"] == "failed"
    assert current["generation"]["error_code"] == "save_conflict"
    assert "versions" not in current and db.scalar(select(JobVersion)) is None


def test_failed_regeneration_retains_jd_recommendations_approval_and_weights_and_retries(client, db):
    job_id, chunk = generated(client, db)
    client.put(URL + "/" + job_id + "/weights", json={"base_version": 1, "score_weights": WEIGHTS})
    client.post(URL + "/" + job_id + "/approve", json={"base_version": 2})
    before = detail(client, job_id)
    response = revise(client, job_id, 2)
    request_id = response.json()["id"]
    from app.integrations.ai import ProviderError
    asyncio.run(worker(db, FakeProviders([ProviderError("rate_limit", "Provider quota reached", True)] * 3)).run_one())
    failed = detail(client, job_id)
    for field in ["title", "description", "current_version", "missing_information", "score_weights", "approved_version", "approved_at"]:
        assert failed[field] == before[field]
    assert failed["pending_revision"] is None and failed["generation_status"] == "failed"
    db.expire_all()
    assert db.get(AIJob, UUID(request_id)).input_description is None
    events = client.get(URL + "/" + job_id + "/events").json()
    assert events[0]["stage"] == "failed" and "quota" in events[0]["error_message"]
    assert [event["created_at"] for event in events] == sorted([event["created_at"] for event in events], reverse=True)
    assert client.post(URL + "/" + job_id + "/retry").status_code == 202
    db.expire_all()
    assert db.get(AIJob, UUID(request_id)).input_description == before["description"]
    asyncio.run(worker(db, FakeProviders([output(chunk)])).run_one())
    assert detail(client, job_id)["current_version"] == 3 and detail(client, job_id)["approved_version"] is None
    assert client.post("/api/v1/ai/jobs/" + request_id + "/retry").status_code == 409


def test_execution_numbers_remain_stable_across_newest_first_pages(client, db):
    from datetime import timedelta
    job_id, _ = generated(client, db)
    request_id = UUID(detail(client, job_id)["generation"]["id"])
    last = db.scalar(select(func.max(AIJobEvent.created_at)).where(AIJobEvent.job_id == request_id))
    db.add_all([AIJobEvent(job_id=request_id, status="running", stage="generate", progress=35, attempt=1,
                           message="Received more text", created_at=last + timedelta(seconds=index + 1)) for index in range(110)])
    db.commit()
    latest = client.get(URL + "/" + job_id + "/events", params={"generation_id": str(request_id)}).json()
    older = client.get(URL + "/" + job_id + "/events", params={"generation_id": str(request_id), "offset": 100}).json()
    count = db.scalar(select(func.count()).select_from(AIJobEvent).where(AIJobEvent.job_id == request_id))
    assert [row["sequence"] for row in latest] == list(range(count, count - 100, -1))
    assert [row["sequence"] for row in older] == list(range(count - 100, 0, -1))


def test_stale_failed_revision_cannot_retry_through_generic_ai_route(client, db):
    job_id, _ = generated(client, db)
    request_id = revise(client, job_id, 1).json()["id"]
    asyncio.run(worker(db, FakeProviders([""] * 3)).run_one())
    assert client.patch(URL + "/" + job_id, json={"title": "Edited", "description": "Updated body", "base_version": 1}).status_code == 200
    assert client.post("/api/v1/ai/jobs/" + request_id + "/retry").status_code == 409
    assert client.post(URL + "/" + job_id + "/retry").status_code == 409


@pytest.mark.parametrize("weights", [
    {**WEIGHTS, "technical_skills": -1}, {**WEIGHTS, "technical_skills": 51},
    {**WEIGHTS, "technical_skills": "50"}, {**WEIGHTS, "technical_skills": True},
    {**WEIGHTS, "age": 0}, {"technical_skills": 100}, {**WEIGHTS, "technical_skills": 50.5},
])
def test_score_weight_validation(client, weights):
    job = make_job(client)
    response = client.put(URL + "/" + job["id"] + "/weights", json={"base_version": 1, "score_weights": weights})
    assert response.status_code == 422


def test_weights_versioning_approval_and_invalidation(client, db):
    job_id, chunk = generated(client, db)
    assert client.post(URL + "/" + job_id + "/approve", json={"base_version": 1}).status_code == 409
    response = client.put(URL + "/" + job_id + "/weights", json={"base_version": 1, "score_weights": WEIGHTS})
    assert response.status_code == 200 and response.json()["current_version"] == 2
    assert detail(client, job_id)["missing_information"] and detail(client, job_id)["sections"] is None
    assert detail(client, job_id)["recommendations_generated"]
    assert client.post(URL + "/" + job_id + "/approve", json={"base_version": 1}).status_code == 409
    assert client.post(URL + "/" + job_id + "/approve", json={"base_version": 2}).json()["approved_version"] == 2
    assert client.patch(URL + "/" + job_id, json={"title": "Edited", "description": "Human edit", "base_version": 2}).status_code == 200
    assert detail(client, job_id)["approved_version"] is None
    assert client.post(URL + "/" + job_id + "/approve", json={"base_version": 3}).status_code == 200
    assert revise(client, job_id, 3).status_code == 202
    assert client.post(URL + "/" + job_id + "/approve", json={"base_version": 3}).status_code == 409
    asyncio.run(worker(db, FakeProviders([output(chunk)])).run_one())
    assert detail(client, job_id)["current_version"] == 4
    assert detail(client, job_id)["approved_version"] is None
    assert detail(client, job_id)["score_weights"] == WEIGHTS


def test_delete_cleans_linked_records_and_discards_late_worker_output(client, db):
    job_id, chunk = generated(client, db)
    unrelated = make_job(client, "Unrelated")
    candidate = make_candidate(client, job_id)
    assert client.post("/api/v1/interviews", json={"job_id": job_id, "candidate_id": candidate["id"], "scheduled_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()}).status_code == 201
    assert revise(client, job_id, 1).status_code == 202
    class Provider(FakeProviders):
        async def generate(self, provider, model, prompt):
            response = client.request("DELETE", URL + "/" + job_id, json={"base_version": 1})
            assert response.status_code == 204, response.text
            return output(chunk)
    asyncio.run(worker(db, Provider()).run_one())
    db.expire_all()
    assert db.get(Job, UUID(job_id)) is None and db.get(Job, UUID(unrelated["id"])) is not None
    assert db.scalar(select(func.count()).select_from(JobVersion).where(JobVersion.job_id == UUID(job_id))) == 0
    assert db.scalar(select(func.count()).select_from(JobManualUpdate).where(JobManualUpdate.job_id == UUID(job_id))) == 0
    assert db.scalar(select(func.count()).select_from(AIJob)) == 0
    assert db.scalar(select(func.count()).select_from(AIJobEvent)) == 0
    assert db.scalar(select(func.count()).select_from(Candidate)) == 0
    assert db.scalar(select(func.count()).select_from(Interview)) == 0
    assert client.get(URL + "/" + job_id + "/detail").status_code == 404


def test_revision_actions_and_history_are_owner_scoped_and_interviewer_only(client, db):
    job_id, chunk = generated(client, db)
    assert revise(client, job_id, 1).status_code == 202
    asyncio.run(worker(db, FakeProviders([output(chunk)])).run_one())
    from uuid import uuid4
    preview_id = str(uuid4())
    db.add(User(full_name="Other", email="other@example.com", role="interviewer", password_hash=hash_password("sample-password-123")))
    db.commit()
    login(client, email="other@example.com")
    for path in ["/detail", "/history", "/events"]:
        assert client.get(URL + "/" + job_id + path).status_code == 404
    assert revise(client, job_id, 1).status_code == 404
    assert client.put(URL + "/" + job_id + "/weights", json={"base_version": 1, "score_weights": WEIGHTS}).status_code == 404
    assert client.post(URL + "/" + job_id + "/approve", json={"base_version": 1}).status_code == 404
    assert client.post(URL + "/" + job_id + "/revisions/" + preview_id + "/accept", json={"base_version": 1}).status_code == 404
    assert client.post(URL + "/" + job_id + "/revisions/" + preview_id + "/reject").status_code == 404
    assert client.request("DELETE", URL + "/" + job_id, json={"base_version": 1}).status_code == 404
    login(client, "candidate")
    assert client.get(URL + "/" + job_id + "/history").status_code == 403
    assert client.request("DELETE", URL + "/" + job_id, json={"base_version": 1}).status_code == 403


def test_history_and_events_pagination_are_descending(client, db):
    job_id, _ = generated(client, db)
    for version in range(1, 4):
        assert revise(client, job_id, version, prompt="Correction " + str(version)).status_code == 202
        asyncio.run(worker(db, FakeProviders([output(None)])).run_one())
    history = client.get(URL + "/" + job_id + "/history?limit=2").json()
    assert [row["version"] for row in history["generation_history"]] == [4, 3] and history["generation_count"] == 4
    assert all("description" not in row for row in history["generation_history"])
    assert "versions" not in history
    older = client.get(URL + "/" + job_id + "/history?offset=2&limit=2").json()
    assert [row["version"] for row in older["generation_history"]] == [2, 1]
    first = client.get(URL + "/" + job_id + "/events?limit=2").json()
    second = client.get(URL + "/" + job_id + "/events?offset=2&limit=2").json()
    assert not {row["id"] for row in first} & {row["id"] for row in second}
    assert first[0]["created_at"] >= second[0]["created_at"]
    assert client.get(URL + "/" + job_id + "/history?limit=101").status_code == 422


def test_deleted_company_evidence_during_regeneration_preserves_saved_jd(client, db):
    job_id, chunk = generated(client, db)
    before = detail(client, job_id)
    assert revise(client, job_id, 1).status_code == 202
    class Provider(FakeProviders):
        async def generate(self, provider, model, prompt):
            if prompt.startswith("Review missing job information."):
                return "None"
            from sqlalchemy import delete
            from app.modules.admin.company_documents.models import DocumentChunk
            db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == chunk.document_id))
            db.delete(db.get(CompanyDocument, chunk.document_id))
            db.commit()
            return output(chunk)
    asyncio.run(worker(db, Provider()).run_one())
    after = detail(client, job_id)
    assert after["description"] == before["description"] and after["missing_information"] == before["missing_information"]
    assert after["current_version"] == 1 and after["generation"]["error_code"] == "save_conflict"


def test_changing_weights_clears_approval_without_saving_history_snapshots(client, db):
    job = make_job(client)
    job_id = job["id"]
    assert client.put(URL + "/" + job_id + "/weights", json={"base_version": 1, "score_weights": WEIGHTS}).status_code == 200
    assert client.post(URL + "/" + job_id + "/approve", json={"base_version": 2}).status_code == 200
    changed = {"technical_skills": 60, "relevant_experience": 20, "qualifications": 20}
    response = client.put(URL + "/" + job_id + "/weights", json={"base_version": 2, "score_weights": changed})
    assert response.status_code == 200 and response.json()["approved_version"] is None
    assert detail(client, job_id)["score_weights"] == changed
    assert db.scalar(select(JobVersion)) is None
    assert detail(client, job_id)["generation_history"] == []


def test_manual_history_merges_with_generation_history_across_pages(client, db):
    job_id, _ = generated(client, db)
    for version in range(1, 4):
        assert client.patch(URL + "/" + job_id, json={"title": "Manual " + str(version), "description": "Current body " + str(version), "base_version": version}).status_code == 200
    first = client.get(URL + "/" + job_id + "/history?limit=2").json()
    older = client.get(URL + "/" + job_id + "/history?offset=2&limit=2").json()
    assert first["generation_count"] == 4
    assert [row["version"] for row in first["generation_history"] + older["generation_history"]] == [4, 3, 2, 1]
    assert all(row["prompt"] == "Manual update" and row["provider"] is None and "description" not in row for row in first["generation_history"])
    assert db.scalar(select(JobVersion)) is None
