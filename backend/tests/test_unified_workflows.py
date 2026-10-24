import asyncio
from uuid import UUID, uuid4
from sqlalchemy import delete, select
from sqlalchemy.orm import sessionmaker
from app.shared.applications.models import ApplicationCV
from app.modules.interviews.models import Interview
from app.modules.analysis_reports.analysis.models import InterviewAnalysis
from app.modules.analysis_reports.analysis.worker import AnalysisWorker
from app.modules.analysis_reports.batches.models import ReviewBatch, ReviewItem
from app.modules.analysis_reports.batches.worker import InterviewReviewWorker
from test_assessments import another_candidate, assessment_sources
from test_auth import login
from test_interview_analysis import analysis_provider, claims_result, completed, qa_result, quality_result, review, scores_result
from test_screening import scoring_provider, setup_job, search, score_payload, worker as screening_worker, drain

SETTINGS = {"provider": "ollama", "model": "text-model"}


def cv_claims(source):
    result = claims_result(source)
    claim = result["claims"][0]
    claim["claim"] = source["cv"]["sections"][0]["text"]
    claim["cv_evidence"]["quote"] = claim["claim"]
    result["claims"] = [claim]
    return result


OUTPUTS = {"qa": qa_result, "claims": cv_claims, "scores": scores_result, "quality": quality_result}


def run_workflow(db, provider, identifier):
    factory = sessionmaker(bind=db.get_bind(), expire_on_commit=False)
    for _ in range(40):
        InterviewReviewWorker(factory).run_one()
        db.expire_all()
        batch = db.get(ReviewBatch, identifier)
        if batch.status not in {"queued", "running"}:
            return batch
        row = db.scalar(select(InterviewAnalysis).where(InterviewAnalysis.status == "queued"))
        if row:
            provider.output = OUTPUTS[row.kind](row.source)
            asyncio.run(AnalysisWorker(factory, provider).run_one())
    raise AssertionError("Workflow did not reach a terminal state")


def test_one_click_runs_all_steps_reuses_saved_results_and_survives_logout(client, db, assessment_sources, analysis_provider):
    values = assessment_sources
    path = f'/api/v1/reviews/jobs/{values["job"].id}/interview'
    listed = client.get(path).json()
    assert listed["ready"] == 1 and listed["step_counts"]["qa"] == 1
    previous = values["qa"].run_id
    response = client.post(path, json={"settings": SETTINGS})
    assert response.status_code == 202, response.text
    assert client.post(path, json={"settings": SETTINGS}).status_code == 409
    assert client.post(f'/api/v1/post-interview/{values["interview"].id}/quality', json=SETTINGS).status_code == 409
    client.post("/api/v1/auth/logout")
    batch = run_workflow(db, analysis_provider, UUID(response.json()["id"]))
    assert batch.status == "succeeded", [row.steps for row in db.scalars(select(ReviewItem).where(ReviewItem.batch_id == batch.id))]
    assert db.get(InterviewAnalysis, values["qa"].id).run_id == previous
    item = db.scalar(select(ReviewItem).where(ReviewItem.batch_id == batch.id))
    assert set(item.steps) == {*OUTPUTS, "assessment"} and all(step["status"] == "succeeded" for step in item.steps.values())
    login(client)
    listed = client.get(path + "?status=all").json()
    assert listed["ready"] == 0 and listed["counts"]["analyzed"] == 1
    assert listed["entries"][0]["completed_steps"] == 5
    assert client.post(path, json={"settings": SETTINGS}).status_code == 409


def test_blocked_claim_step_does_not_prevent_other_analysis_and_resumes_only_missing_step(client, db, analysis_provider):
    path, interview = completed(client, db)
    review(client, path)
    endpoint = f"/api/v1/analysis-reports/jobs/{interview.job_id}/reviews/interview"
    entry = client.get(endpoint).json()["entries"][0]
    assert entry["completed_steps"] == 0
    assert entry["steps"]["assessment"]["status"] == "not_analyzed"
    assert entry["steps"]["assessment"]["source_hash"] is None
    response = client.post(endpoint, json={"settings": SETTINGS})
    assert response.status_code == 202, response.text
    assert client.get(endpoint + "?status=all").json()["entries"][0]["steps"]["assessment"]["status"] == "not_analyzed"
    batch = run_workflow(db, analysis_provider, UUID(response.json()["id"]))
    assert batch.status == "failed"
    item = db.scalar(select(ReviewItem).where(ReviewItem.batch_id == batch.id))
    assert item.steps["claims"]["status"] == "blocked"
    assert item.steps["assessment"]["status"] == "blocked"
    assert client.get(endpoint + "?status=all").json()["entries"][0]["steps"]["assessment"]["status"] == "attention"
    assert all(item.steps[kind]["status"] == "succeeded" for kind in ["qa", "scores", "quality"])
    previous = {row.kind: row.run_id for row in db.scalars(select(InterviewAnalysis))}
    cv = ApplicationCV(job_id=interview.job_id, filename="fictional.pdf", size_bytes=100,
        sections=[{"location": "Page 1", "text": "Python API engineering."}], text_status="ready")
    db.add(cv); db.flush()
    interview.cv_id = cv.id
    db.commit()
    response = client.post(endpoint, json={"settings": SETTINGS})
    assert response.status_code == 202, response.text
    assert run_workflow(db, analysis_provider, UUID(response.json()["id"])).status == "failed"
    assert db.scalar(select(InterviewAnalysis).where(InterviewAnalysis.kind == "claims")).status == "succeeded"
    assert all(row.run_id == previous[row.kind] for row in db.scalars(select(InterviewAnalysis)) if row.kind != "claims")


def test_workflow_cancellation_targets_dispatched_run_and_blocks_late_output(client, db, assessment_sources, analysis_provider):
    values = assessment_sources
    endpoint = f'/api/v1/reviews/jobs/{values["job"].id}/interview'
    response = client.post(endpoint, json={"settings": SETTINGS})
    assert response.status_code == 202, response.text
    identifier = UUID(response.json()["id"])
    factory = sessionmaker(bind=db.get_bind(), expire_on_commit=False)
    InterviewReviewWorker(factory).run_one()
    InterviewReviewWorker(factory).run_one()
    db.expire_all()
    row = db.scalar(select(InterviewAnalysis).where(InterviewAnalysis.kind == "claims"))
    assert row.status == "queued"
    assert client.post(f"/api/v1/analysis-reports/batches/{identifier}/cancel").status_code == 200
    db.expire_all()
    assert db.get(InterviewAnalysis, row.id).status == "cancelled"
    assert not asyncio.run(AnalysisWorker(factory, analysis_provider).run_one())
    assert db.get(ReviewBatch, identifier).status == "cancelled"


def test_failed_step_continues_remaining_steps_and_can_resume_without_repeating_successes(client, db, assessment_sources, analysis_provider):
    values = assessment_sources
    endpoint = f'/api/v1/reviews/jobs/{values["job"].id}/interview'
    response = client.post(endpoint, json={"settings": SETTINGS})
    assert response.status_code == 202, response.text
    identifier = UUID(response.json()["id"])
    InterviewReviewWorker(sessionmaker(bind=db.get_bind(), expire_on_commit=False)).run_one()
    InterviewReviewWorker(sessionmaker(bind=db.get_bind(), expire_on_commit=False)).run_one()
    db.expire_all()
    failed = db.scalar(select(InterviewAnalysis).where(InterviewAnalysis.kind == "claims"))
    failed.status, failed.error_message = "failed", "Provider deadline exceeded"
    db.commit()
    assert run_workflow(db, analysis_provider, identifier).status == "failed"
    previous = {row.kind: row.run_id for row in db.scalars(select(InterviewAnalysis))}
    assert all(row.status == "succeeded" for row in db.scalars(select(InterviewAnalysis)) if row.kind != "claims")
    response = client.post(endpoint, json={"settings": SETTINGS})
    assert response.status_code == 202, response.text
    assert run_workflow(db, analysis_provider, UUID(response.json()["id"])).status == "succeeded"
    assert all(row.run_id == previous[row.kind] for row in db.scalars(select(InterviewAnalysis)) if row.kind != "claims")
    assert db.get(InterviewAnalysis, failed.id).run_id != previous["claims"]


def test_each_stage_finishes_for_every_interview_before_next_stage_after_worker_restart(client, db, assessment_sources, analysis_provider):
    other = another_candidate(db, assessment_sources)
    ids = [assessment_sources["interview"].id, other["interview"].id]
    db.execute(delete(InterviewAnalysis).where(InterviewAnalysis.interview_id.in_(ids)))
    db.commit()
    endpoint = f'/api/v1/reviews/jobs/{other["job"].id}/interview'
    response = client.post(endpoint, json={"settings": SETTINGS, "interview_ids": [str(value) for value in ids]})
    assert response.status_code == 202, response.text
    identifier = UUID(response.json()["id"])
    factory = sessionmaker(bind=db.get_bind(), expire_on_commit=False)
    dispatched = []
    for kind in OUTPUTS:
        for _ in ids:
            InterviewReviewWorker(factory).run_one()
            db.expire_all()
            row = db.scalar(select(InterviewAnalysis).where(InterviewAnalysis.status == "queued"))
            assert row is not None and row.kind == kind
            dispatched.append((row.interview_id, row.kind))
            history = client.get(f'/api/v1/reviews/jobs/{other["job"].id}/batches/history').json()
            assert history[0]["stage"] == kind
            analysis_provider.output = OUTPUTS[kind](row.source)
            assert asyncio.run(AnalysisWorker(factory, analysis_provider).run_one())
            InterviewReviewWorker(factory).run_one()
            db.expire_all()
            assert not db.scalar(select(InterviewAnalysis).where(InterviewAnalysis.status == "queued"))
        items = db.scalars(select(ReviewItem).where(ReviewItem.batch_id == identifier)).all()
        assert all(item.steps[kind]["status"] == "succeeded" for item in items)
    assert [kind for _, kind in dispatched] == [kind for kind in OUTPUTS for _ in ids]
    assert run_workflow(db, analysis_provider, identifier).status == "succeeded"


def test_workflow_rejects_changed_sources_foreign_jobs_and_candidate_access(client, db, assessment_sources, analysis_provider):
    values = assessment_sources
    endpoint = f'/api/v1/reviews/jobs/{values["job"].id}/interview'
    assert client.post(endpoint, json={"settings": SETTINGS, "interview_ids": [str(uuid4())]}).status_code == 404
    response = client.post(endpoint, json={"settings": SETTINGS})
    assert response.status_code == 202, response.text
    values["cv"].screening_revision += 1
    db.commit()
    InterviewReviewWorker(sessionmaker(bind=db.get_bind())).run_one()
    db.expire_all()
    assert db.get(ReviewBatch, UUID(response.json()["id"])).status == "failed"
    login(client, "candidate")
    assert client.get(endpoint).status_code == 403
    assert client.post(endpoint, json={"settings": SETTINGS}).status_code == 403


def test_screening_workflow_counts_passed_cvs_and_unified_score_access(client, db, scoring_provider):
    job_id, identifiers = setup_job(client, db)
    workspace = search(client, db, job_id, scoring_provider)
    prefix = f"/api/v1/cv-workspace/screening/jobs/{job_id}"
    flow = workspace["workflow"]
    assert flow["total"] == 3 and flow["text"] == 3 and flow["semantic"] == 3
    assert flow["matched"] == 2 and flow["unmatched"] == 1 and flow["scored"] == 0
    assert client.get(prefix + "?filename=not-present&label=unmatched").json()["workflow"] == flow
    assert client.get(prefix + f"/files/{identifiers[0]}/score").json() is None
    assert client.post(prefix + "/score", json=score_payload(workspace["search"]["id"], identifiers[:2])).status_code == 202
    asyncio.run(drain(screening_worker(db, scoring_provider)))
    assert client.get(prefix).json()["workflow"]["scored"] == 2
    detail = client.get(prefix + f"/files/{identifiers[0]}/score")
    assert detail.status_code == 200 and detail.json()["cv_id"] == str(identifiers[0])
    assert detail.json()["contact"]["email"] and detail.json()["result"]["profile"]
    assert client.get(prefix + f"/files/{uuid4()}/score").status_code == 404
    login(client, "candidate")
    assert client.get(prefix + f"/files/{identifiers[0]}/score").status_code == 403
