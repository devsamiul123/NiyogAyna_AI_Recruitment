import asyncio
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4
import pytest
from sqlalchemy import select
from app.modules.ai.models import AIJob, AIJobEvent, WorkerHeartbeat
from app.modules.auth.models import AuthSession, User
from app.modules.auth.security import hash_password
from app.modules.candidates.models import Candidate
from app.modules.interviews.models import Interview
from app.modules.jobs.models import Job, JobManualUpdate
from test_ai import new_job, worker
from test_auth import login
from test_foundation import make_candidate, make_job

def candidate_user(db):
    return db.scalar(select(User).where(User.email == "candidate@example.com"))

def attach_application(client, db, account):
    job = make_job(client)
    record = make_candidate(client, job["id"])
    candidate = db.get(Candidate, UUID(record["id"]))
    candidate.user_id = account.id
    db.commit()
    interview = client.post("/api/v1/interviews", json={"job_id": job["id"], "candidate_id": record["id"], "scheduled_at": "2026-10-10T10:00:00Z"}).json()
    return job, record, interview

def test_standalone_worker_executes_without_api_import(client):
    job = new_job(client)
    script = """
import asyncio
from app.db.session import SessionLocal, engine
from app.workflows.worker import Worker

class Provider:
    async def generate(self, provider, model, prompt):
        return 'Standalone worker result'

assert asyncio.run(Worker(SessionLocal, Provider()).run_one())
engine.dispose()
"""
    process = subprocess.run([sys.executable, "-c", script], env=os.environ.copy(), capture_output=True, text=True, timeout=20)
    assert process.returncode == 0, process.stderr
    result = client.get(f"/api/v1/ai/jobs/{job['id']}").json()
    assert result["status"] == "succeeded" and result["progress"] == 100
    assert result["result"] == "Standalone worker result"
    assert client.get("/api/v1/ai/worker-status").json()["online"] is True

def test_worker_heartbeat_expiry(client, db):
    assert client.get("/api/v1/ai/worker-status").json() == {"online": False, "last_seen": None}
    db.add(WorkerHeartbeat(name="ai", last_seen=datetime.now(timezone.utc) - timedelta(seconds=60)))
    db.commit()
    assert client.get("/api/v1/ai/worker-status").json()["online"] is False

def test_deleted_account_during_generation_discards_worker_result(admin_client, db):
    login(admin_client, "interviewer")
    job = new_job(admin_client)
    account_id = admin_client.get("/api/v1/auth/me").json()["id"]
    class Provider:
        async def generate(self, provider, model, prompt):
            login(admin_client, "admin")
            assert admin_client.delete(f"/api/v1/admin/users/{account_id}").status_code == 204
            return "Discard this response"
    assert asyncio.run(worker(db, Provider()).run_one()) is True
    db.expire_all()
    assert db.get(AIJob, UUID(job["id"])) is None
    assert db.scalar(select(AIJobEvent).where(AIJobEvent.job_id == UUID(job["id"]))) is None

def test_candidate_self_deletion_removes_only_linked_data(client, db):
    account = candidate_user(db)
    account_id = account.id
    job, record, interview = attach_application(client, db, account)
    unrelated = make_candidate(client, job["id"])
    assert login(client, "candidate").status_code == 200
    assert client.request("DELETE", "/api/v1/auth/me", json={"password": "wrong"}).status_code == 403
    response = client.request("DELETE", "/api/v1/auth/me", json={"password": "sample-password-123"})
    assert response.status_code == 204
    db.expire_all()
    assert db.get(User, account_id) is None
    assert db.get(Candidate, UUID(record["id"])) is None
    assert db.get(Interview, UUID(interview["id"])) is None
    assert db.get(Job, UUID(job["id"])) and db.get(Candidate, UUID(unrelated["id"]))
    assert db.scalar(select(AuthSession).where(AuthSession.user_id == account_id)) is None
    assert client.get("/api/v1/auth/me").status_code == 401

def test_candidate_profile_edit_updates_linked_records_and_prevents_role_changes(client, db):
    account = candidate_user(db)
    _, record, _ = attach_application(client, db, account)
    login(client, "candidate")
    payload = {"email": " UPDATED@EXAMPLE.COM ", "full_name": " Updated Candidate "}
    response = client.patch("/api/v1/auth/me", json=payload)
    assert response.status_code == 200 and response.json()["role"] == "candidate"
    assert response.json()["email"] == "updated@example.com"
    db.expire_all()
    linked = db.get(Candidate, UUID(record["id"]))
    assert linked.email == "updated@example.com" and linked.full_name == "Updated Candidate"
    assert client.patch("/api/v1/auth/me", json={**payload, "role": "admin"}).status_code == 422
    assert client.patch("/api/v1/auth/me", json={**payload, "email": "interviewer@example.com"}).status_code == 409
    assert client.get("/api/v1/auth/me").json()["email"] == "updated@example.com"

def test_interviewer_edits_own_profile_and_job_but_cannot_self_delete(client, db):
    job = make_job(client)
    assert client.patch(f"/api/v1/jobs/{job['id']}", json={"title": "Updated", "description": "Updated description"}).status_code == 200
    assert client.patch("/api/v1/auth/me", json={"full_name": "Updated Interviewer", "email": "updated@example.com"}).status_code == 200
    assert client.request("DELETE", "/api/v1/auth/me", json={"password": "sample-password-123"}).status_code == 403
    db.add(User(full_name="Other", email="other@example.com", role="interviewer", password_hash=hash_password("sample-password-123")))
    db.commit()
    login(client, email="other@example.com")
    assert client.patch(f"/api/v1/jobs/{job['id']}", json={"title": "Tampered", "description": "Other"}).status_code == 403
    assert client.get(f"/api/v1/jobs/{job['id']}").json()["description"] == "Updated description"

def test_admin_deletes_interviewer_and_related_content(admin_client, db):
    login(admin_client, "interviewer")
    account = db.scalar(select(User).where(User.role == "interviewer"))
    account_id = account.id
    job, record, interview = attach_application(admin_client, db, candidate_user(db))
    assert admin_client.patch(f"/api/v1/jobs/{job['id']}", json={"title": "Updated", "description": "Updated body"}).status_code == 200
    manual_id = db.scalar(select(JobManualUpdate.id).where(JobManualUpdate.job_id == UUID(job["id"])))
    assert manual_id is not None
    ai = new_job(admin_client)
    unrelated = Job(title="Legacy", description="Keep this", owner_id=None)
    db.add(unrelated)
    db.commit()
    unrelated_id = unrelated.id
    login(admin_client, "admin")
    assert {user["role"] for user in admin_client.get("/api/v1/admin/users").json()} == {"admin", "candidate", "interviewer"}
    assert admin_client.delete(f"/api/v1/admin/users/{account_id}").status_code == 204
    db.expire_all()
    assert db.get(User, account_id) is None
    assert db.get(JobManualUpdate, manual_id) is None
    for model, record_id in [(Job, job["id"]), (Candidate, record["id"]), (Interview, interview["id"]), (AIJob, ai["id"])]:
        assert db.get(model, UUID(record_id)) is None
    assert db.get(Job, unrelated_id)
    assert candidate_user(db)
    assert db.scalar(select(AIJobEvent).where(AIJobEvent.job_id == UUID(ai["id"]))) is None
    assert db.scalar(select(AuthSession).where(AuthSession.user_id == account_id)) is None
    me = admin_client.get("/api/v1/auth/me").json()
    assert admin_client.delete(f"/api/v1/admin/users/{me['id']}").status_code == 409

def test_admin_links_legacy_records_with_role_checks(admin_client, db):
    interviewer = db.scalar(select(User).where(User.role == "interviewer"))
    candidate = candidate_user(db)
    job = Job(title="Legacy", description="Legacy description")
    db.add(job)
    db.commit()
    record = Candidate(job_id=job.id, full_name="Legacy Candidate", email="legacy@example.com")
    db.add(record)
    db.commit()
    assert admin_client.patch(f"/api/v1/admin/jobs/{job.id}/owner", json={"owner_id": str(candidate.id)}).status_code == 422
    assert admin_client.patch(f"/api/v1/admin/jobs/{job.id}/owner", json={"owner_id": str(interviewer.id)}).json()["owner_id"] == str(interviewer.id)
    assert admin_client.patch(f"/api/v1/admin/candidates/{record.id}/account", json={"user_id": str(interviewer.id)}).status_code == 422
    linked = admin_client.patch(f"/api/v1/admin/candidates/{record.id}/account", json={"user_id": str(candidate.id)})
    assert linked.status_code == 200 and linked.json()["email"] == candidate.email
    assert len(admin_client.get("/api/v1/admin/jobs").json()) == 1
    assert len(admin_client.get("/api/v1/admin/candidates").json()) == 1
    login(admin_client, "interviewer")
    assert admin_client.patch(f"/api/v1/jobs/{job.id}", json={"title": "Updated", "description": "Owned now"}).status_code == 200
    assert admin_client.delete(f"/api/v1/admin/users/{candidate.id}").status_code == 403

def test_candidate_cannot_edit_jobs_or_admin_links(client, db):
    job = make_job(client)
    login(client, "candidate")
    assert client.patch(f"/api/v1/jobs/{job['id']}", json={"title": "No", "description": "No"}).status_code == 403
    assert client.patch(f"/api/v1/admin/jobs/{job['id']}/owner", json={"owner_id": None}).status_code == 403
    assert client.delete(f"/api/v1/admin/users/{uuid4()}").status_code == 403
