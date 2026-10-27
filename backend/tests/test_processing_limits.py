import asyncio
from uuid import UUID
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker
from app.shared.processing.models import ProcessingSettings
from app.shared.ai.models import AIJob
from app.shared.ai.worker import TextGenerationWorker
from app.modules.interviews.synthetic.models import SyntheticTranscriptBatch
from app.modules.analysis_reports.analysis.models import InterviewAnalysis
from app.modules.analysis_reports.batches.worker import InterviewReviewWorker
from test_auth import login
from test_cvs import drain, profiles, queue_batch, upload, worker
from test_foundation import make_job
from test_assessments import assessment_sources
from test_followup_corrections import transcript_sources, generation_payload, endpoint
from test_interview_analysis import analysis_provider
from test_screening import scoring_provider, setup_job, search, score_payload


def test_admin_limits_persist_validate_and_reject_stale_saves(admin_client, db):
    path = "/api/v1/admin/processing-limits"
    initial = admin_client.get(path).json()
    assert initial["version"] == 0
    payload = {"version": 0, "timeout_seconds": 75, "max_attempts": 2}
    response = admin_client.put(path, json=payload)
    assert response.status_code == 200, response.text
    assert response.json() == {**payload, "version": 1}
    assert admin_client.put(path, json=payload).status_code == 409
    payload["version"] = 1
    for key, bad in [("timeout_seconds", 4), ("timeout_seconds", 601), ("timeout_seconds", 12.5),
            ("max_attempts", 0), ("max_attempts", 6), ("max_attempts", True)]:
        assert admin_client.put(path, json={**payload, key: bad}).status_code == 422
    assert admin_client.put(path, json={**payload, "timeout_seconds": 180}).json()["version"] == 2
    db.expire_all()
    assert db.get(ProcessingSettings, 1).timeout_seconds == 180
    login(admin_client)
    assert admin_client.get(path).status_code == 403
    assert admin_client.put(path, json=payload).status_code == 403
    login(admin_client, "candidate")
    assert admin_client.get(path).status_code == 403
    admin_client.post("/api/v1/auth/logout")
    assert admin_client.get(path).status_code == 401


def test_cv_limits_are_server_owned_and_snapshotted(client, db, profiles, processing_policy):
    processing_policy(timeout_seconds=45, max_attempts=2)
    job = make_job(client)
    upload(client, job["id"])
    path = f'/api/v1/cvs/jobs/{job["id"]}'
    assert client.post(path + "/extract", json={"timeout_seconds": 600}).status_code == 422
    batch = queue_batch(client, job["id"])
    assert batch["timeout_seconds"] == 45 and batch["max_attempts"] == 2
    processing_policy(timeout_seconds=80, max_attempts=4)
    asyncio.run(drain(worker(db, profiles)))
    stored = client.get(path + "/batches").json()["batches"][0]
    assert stored["timeout_seconds"] == 45 and stored["max_attempts"] == 2
    analyzed = queue_batch(client, job["id"], operation="analysis")
    assert analyzed["timeout_seconds"] == 80 and analyzed["max_attempts"] == 4


def test_ai_jobs_and_retry_snapshot_admin_limits(client, db, processing_policy):
    processing_policy(timeout_seconds=45, max_attempts=2)
    response = client.post("/api/v1/ai/jobs", json={"provider": "ollama", "model": "sample", "prompt": "Fictional test"})
    assert response.status_code == 202, response.text
    identifier = UUID(response.json()["id"])
    processing_policy(timeout_seconds=80, max_attempts=4)
    processor = TextGenerationWorker(sessionmaker(bind=db.get_bind()), None)
    state = processor.claim()
    assert state["timeout_seconds"] == 45 and state["max_attempts"] == 2
    row = db.get(AIJob, identifier)
    row.status = "failed"
    db.commit()
    assert client.post(f"/api/v1/ai/jobs/{identifier}/retry").status_code == 202
    db.expire_all()
    row = db.get(AIJob, identifier)
    assert row.timeout_seconds == 80 and row.max_attempts == 4


def test_single_and_bulk_analysis_keep_submission_limits(client, db, assessment_sources, analysis_provider, processing_policy):
    values = assessment_sources
    processing_policy(timeout_seconds=45, max_attempts=2)
    settings = {"provider": "ollama", "model": "text-model"}
    path = f'/api/v1/post-interview/{values["interview"].id}/claims'
    response = client.post(path, json=settings)
    assert response.status_code == 202, response.text
    bulk = f'/api/v1/reviews/jobs/{values["job"].id}/quality'
    response = client.post(bulk, json={"interview_ids": [str(values["interview"].id)], "settings": settings})
    assert response.status_code == 202, response.text
    processing_policy(timeout_seconds=80, max_attempts=4)
    InterviewReviewWorker(sessionmaker(bind=db.get_bind())).run_one()
    db.expire_all()
    for kind in ["claims", "quality"]:
        row = db.scalar(select(InterviewAnalysis).where(InterviewAnalysis.interview_id == values["interview"].id,
            InterviewAnalysis.kind == kind))
        assert row.timeout_seconds == 45 and row.max_attempts == 2
    assert client.post(path, json={**settings, "max_attempts": 5}).status_code == 422


def test_synthetic_generator_uses_admin_limits(client, db, transcript_sources, analysis_provider, processing_policy):
    processing_policy(timeout_seconds=45, max_attempts=2)
    response = client.post(endpoint(transcript_sources), json=generation_payload(transcript_sources))
    assert response.status_code == 202, response.text
    processing_policy(timeout_seconds=80, max_attempts=4)
    db.expire_all()
    row = db.get(SyntheticTranscriptBatch, UUID(response.json()["id"]))
    assert row.settings["timeout_seconds"] == 45 and row.settings["max_attempts"] == 2
    assert client.post(endpoint(transcript_sources), json=generation_payload(transcript_sources, max_attempts=5)).status_code == 422


def test_scoring_uses_saved_admin_limits_and_rejects_overrides(client, db, scoring_provider, processing_policy):
    processing_policy(timeout_seconds=45, max_attempts=2)
    job_id, identifiers = setup_job(client, db)
    workspace = search(client, db, job_id, scoring_provider)
    path = f"/api/v1/cv-workspace/screening/jobs/{job_id}"
    payload = score_payload(workspace["search"]["id"], identifiers[:1])
    assert client.post(path + "/score", json={**payload, "timeout_seconds": 600}).status_code == 422
    response = client.post(path + "/score", json=payload)
    assert response.status_code == 202, response.text
    processing_policy(timeout_seconds=80, max_attempts=4)
    batch = client.get(path + "/batches").json()[0]
    assert batch["timeout_seconds"] == 45 and batch["max_attempts"] == 2


def test_jd_generation_snapshots_admin_limits(client, db, processing_policy):
    from app.integrations.ai import get_providers
    from app.main import app
    from test_job_generation import create, evidence

    processing_policy(timeout_seconds=45, max_attempts=2)
    evidence(db)
    try:
        response = create(client)
        assert response.status_code == 202, response.text
        processing_policy(timeout_seconds=80, max_attempts=4)
        row = db.scalar(select(AIJob).where(AIJob.target_job_id == UUID(response.json()["id"])))
        assert row.timeout_seconds == 45 and row.max_attempts == 2
    finally:
        app.dependency_overrides.pop(get_providers, None)
