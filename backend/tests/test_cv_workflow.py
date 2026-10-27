import asyncio
from uuid import UUID, uuid4
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker
from app.shared.applications.models import ApplicationCV
from app.modules.cv_workspace.collection.models import CVExtractionBatch, CVExtractionItem
from app.modules.cv_workspace.workflow.models import CVWorkflowRun
from app.modules.cv_workspace.collection.service import sync_status
from app.modules.cv_workspace.workflow.worker import CVWorkflowWorker
from app.modules.jobs.models import Job
from app.modules.cv_workspace.screening.models import ScoringItem, SemanticMatch, SemanticSearch
from test_auth import login
from test_cvs import upload
from test_documents import pdf
from test_screening import scoring_provider, setup_job, worker as screening_worker, drain

SETTINGS = {"provider": "ollama", "model": "test-model"}


def coordinator(db):
    return CVWorkflowWorker(sessionmaker(bind=db.get_bind(), expire_on_commit=False))


def finish_extraction(db, *, operation=None, failed=(), only=None):
    rows = db.execute(select(CVExtractionItem, CVExtractionBatch).join(CVExtractionBatch)
        .where(CVExtractionItem.status.in_(["queued", "running"]))).all()
    for item, batch in rows:
        if operation and batch.operation != operation or only and item.cv_id not in only:
            continue
        cv = db.get(ApplicationCV, item.cv_id)
        item.status, item.progress = ("failed" if item.cv_id in failed else "ready"), 100
        sync_status(cv, batch.operation, item.status, progress=100)
        if item.status == "ready" and batch.operation == "analysis":
            cv.profile = {key: None for key in ["personal_info", "skills", "education", "experience", "projects", "certifications", "extracurricular", "others"]}
            cv.screening_revision += 1
    for batch in db.scalars(select(CVExtractionBatch)):
        items = db.scalars(select(CVExtractionItem).where(CVExtractionItem.batch_id == batch.id)).all()
        if all(item.status not in {"queued", "running"} for item in items):
            batch.status = "completed"
    db.commit()


def run_to(db, scorer, identifier, stage=None):
    for _ in range(30):
        coordinator(db).run_one()
        db.expire_all()
        run = db.get(CVWorkflowRun, identifier)
        if run.stage == stage or run.status not in {"queued", "running"}:
            return run
        finish_extraction(db)
        asyncio.run(drain(screening_worker(db, scorer)))
    raise AssertionError("CV workflow did not finish")


def start(client, db):
    job_id, ids = setup_job(client, db)
    for cv in db.scalars(select(ApplicationCV)):
        cv.text_status, cv.status = "stored", "stored"
    db.commit()
    endpoint = f"/api/v1/cv-workspace/workflows/jobs/{job_id}"
    response = client.post(endpoint, json=SETTINGS)
    assert response.status_code == 202, response.text
    return endpoint, UUID(response.json()["id"]), ids


def test_stage_barriers_snapshot_late_upload_and_completion_after_logout(client, db, scoring_provider):
    endpoint, identifier, ids = start(client, db)
    assert client.post(endpoint, json=SETTINGS).status_code == 409
    job_id = endpoint.rsplit("/", 1)[1]
    assert client.post(f"/api/v1/cv-workspace/jobs/{job_id}/extract", json={}).status_code == 409
    late = upload(client, job_id, [("files", ("late.pdf", pdf("Late candidate"), "application/pdf"))])
    assert late.status_code == 201
    coordinator(db).run_one()
    db.expire_all()
    finish_extraction(db, only=[ids[0]])
    coordinator(db).run_one()
    db.expire_all()
    assert db.get(CVWorkflowRun, identifier).stage == "text"
    assert not db.scalar(select(CVExtractionBatch.id).where(CVExtractionBatch.operation == "analysis"))
    finish_extraction(db)
    coordinator(db).run_one()
    coordinator(db).run_one()
    db.expire_all()
    assert db.get(CVWorkflowRun, identifier).stage == "analysis"
    finish_extraction(db, operation="analysis", only=[ids[0]])
    coordinator(db).run_one()
    assert not db.scalar(select(SemanticSearch.id))
    client.post("/api/v1/auth/logout")
    run = run_to(db, scoring_provider, identifier)
    assert run.status == "completed", run.error_message
    assert run.steps["text"]["passed"] == 3 and run.steps["analysis"]["passed"] == 3
    assert run.steps["semantic"]["passed"] == 2 and run.steps["scoring"]["passed"] == 2
    assert len(run.sources) == 3
    assert db.scalar(select(func.count()).select_from(ScoringItem)) == 2
    late_cv = db.get(ApplicationCV, UUID(late.json()["results"][0]["cv_id"]))
    assert late_cv.text_status == "stored"
    login(client)
    assert client.get(endpoint).json()[0]["status"] == "completed"


def test_failed_files_do_not_pass_to_later_stages_and_retry_uses_new_run(client, db, scoring_provider):
    endpoint, identifier, ids = start(client, db)
    coordinator(db).run_one()
    finish_extraction(db, failed=[ids[1]])
    coordinator(db).run_one(); coordinator(db).run_one()
    finish_extraction(db, operation="analysis", failed=[ids[2]])
    run = run_to(db, scoring_provider, identifier)
    assert run.status == "completed_with_errors"
    assert run.steps["text"]["passed"] == 2 and run.steps["analysis"]["passed"] == 1
    assert run.steps["semantic"]["total"] == 1 and run.steps["scoring"]["passed"] == 1
    previous_score = db.scalar(select(ScoringItem.id))
    response = client.post(endpoint, json=SETTINGS)
    assert response.status_code == 202, response.text
    resumed = run_to(db, scoring_provider, UUID(response.json()["id"]))
    assert resumed.status == "completed"
    assert db.get(ScoringItem, previous_score).status == "ready"
    assert db.scalar(select(func.count()).select_from(ScoringItem)) == 2


@pytest.mark.parametrize("stage", ["text", "analysis", "semantic", "scoring"])
def test_cancellation_stops_current_child_and_never_dispatches_next_stage(client, db, scoring_provider, stage):
    endpoint, identifier, ids = start(client, db)
    run_to(db, scoring_provider, identifier, stage)
    coordinator(db).run_one()
    response = client.post(endpoint + f"/{identifier}/cancel")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "cancelled"
    coordinator(db).run_one()
    db.expire_all()
    assert db.get(CVWorkflowRun, identifier).status == "cancelled"
    assert not db.scalar(select(CVExtractionItem.id).where(CVExtractionItem.status.in_(["queued", "running"])))
    assert not db.scalar(select(ScoringItem.id).where(ScoringItem.status.in_(["queued", "running"])))


def test_changed_sources_cancel_pending_child_and_end_run(client, db, scoring_provider):
    endpoint, identifier, ids = start(client, db)
    coordinator(db).run_one()
    job = db.get(Job, db.get(CVWorkflowRun, identifier).job_id)
    job.description += " Changed requirement"
    db.commit()
    coordinator(db).run_one()
    db.expire_all()
    assert db.get(CVWorkflowRun, identifier).status == "failed"
    assert not db.scalar(select(CVExtractionItem.id).where(CVExtractionItem.status.in_(["queued", "running"])))


def test_workflow_authorization_and_server_owned_limits(client, db, scoring_provider):
    endpoint, identifier, ids = start(client, db)
    assert client.post(endpoint, json={**SETTINGS, "timeout_seconds": 600}).status_code == 422
    assert client.get(f"/api/v1/cv-workspace/workflows/jobs/{uuid4()}").status_code == 404
    assert client.post(endpoint + f"/{uuid4()}/cancel").status_code == 404
    login(client, "candidate")
    assert client.get(endpoint).status_code == 403
    assert client.post(endpoint, json=SETTINGS).status_code == 403


def test_large_stage_finishes_all_sub_batches_before_advancing(client, db, scoring_provider):
    job_id, ids = setup_job(client, db)
    for cv in db.scalars(select(ApplicationCV)):
        cv.analysis_status, cv.profile = "ready", {"skills": None}
    for index in range(102):
        db.add(ApplicationCV(job_id=UUID(job_id), filename=f"extra-{index}.pdf", size_bytes=10,
            sections=[{"location": "Page 1", "text": "Python engineering"}], text_status="ready", analysis_status="ready", profile={"skills": None}))
    db.commit()
    response = client.post(f"/api/v1/cv-workspace/workflows/jobs/{job_id}", json=SETTINGS)
    assert response.status_code == 202, response.text
    identifier = UUID(response.json()["id"])
    for _ in range(3):
        coordinator(db).run_one()
    db.expire_all()
    run = db.get(CVWorkflowRun, identifier)
    assert run.stage == "semantic" and len(run.steps["semantic"]["attempted"]) == 100
    assert not db.scalar(select(ScoringItem.id))
    for match in db.scalars(select(SemanticMatch)):
        match.status, match.label = "ready", "matching"
    for search in db.scalars(select(SemanticSearch)):
        search.status = "completed"
    db.commit()
    coordinator(db).run_one()
    db.expire_all()
    run = db.get(CVWorkflowRun, identifier)
    assert run.stage == "semantic" and len(run.steps["semantic"]["attempted"]) == 105
    assert not db.scalar(select(ScoringItem.id))
    for match in db.scalars(select(SemanticMatch)):
        match.status, match.label = "ready", "matching"
    db.commit()
    coordinator(db).run_one(); coordinator(db).run_one()
    db.expire_all()
    run = db.get(CVWorkflowRun, identifier)
    assert run.stage == "scoring" and run.steps["semantic"]["passed"] == 105
    assert db.scalar(select(func.count()).select_from(ScoringItem)) == 100
    for item in db.scalars(select(ScoringItem)):
        item.status = "ready"
    db.commit()
    coordinator(db).run_one()
    assert db.scalar(select(func.count()).select_from(ScoringItem)) == 105


def test_later_submissions_keep_the_original_admin_policy(client, db, scoring_provider, processing_policy):
    processing_policy(timeout_seconds=45, max_attempts=2)
    endpoint, identifier, ids = start(client, db)
    processing_policy(timeout_seconds=90, max_attempts=4)
    coordinator(db).run_one()
    db.expire_all()
    batch = db.scalar(select(CVExtractionBatch))
    assert batch.timeout_seconds == 45 and batch.max_attempts == 2
    finish_extraction(db)
    coordinator(db).run_one(); coordinator(db).run_one()
    db.expire_all()
    batch = db.scalar(select(CVExtractionBatch).where(CVExtractionBatch.operation == "analysis"))
    assert batch.timeout_seconds == 45 and batch.max_attempts == 2
