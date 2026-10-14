from uuid import UUID, uuid4
import json
import pytest
from sqlalchemy import select
from app.modules.applications.models import ApplicationCV
from app.modules.assessments.models import CandidateAssessment
from app.modules.auth.models import User
from app.modules.auth.security import hash_password
from app.modules.jobs.models import Job
from app.modules.post_interview.analysis import validate_output
from app.modules.post_interview.models import InterviewAnalysis
from app.modules.post_interview.service import fingerprint, snapshot
from app.modules.screening.analysis import validate_score
from app.modules.screening.models import ScoringBatch, ScoringItem, SemanticMatch, SemanticSearch
from test_auth import login
from test_interview_analysis import completed, review, qa_result

WEIGHTS = {"technical_skills": 50, "relevant_experience": 30, "qualifications": 20}


@pytest.fixture
def assessment_sources(client, db):
    path, interview = completed(client, db)
    review(client, path)
    job = db.get(Job, interview.job_id)
    job.approved_version, job.score_weights = job.current_version, WEIGHTS
    cv = ApplicationCV(job_id=job.id, filename="fictional.pdf", size_bytes=100, sections=[{"location": "page 1", "text": "Python API engineering."}], text_status="ready")
    db.add(cv)
    db.flush()
    interview.cv_id = cv.id
    search = SemanticSearch(job_id=job.id, job_version=job.current_version, embedding_model="test", requirements=[],
                            focus="", match_threshold=72, close_threshold=60, status="ready")
    db.add(search)
    db.flush()
    match = SemanticMatch(search_id=search.id, cv_id=cv.id, cv_revision=cv.screening_revision, status="ready", label="matching", similarity=85, coverage=[])
    batch = ScoringBatch(job_id=job.id, search_id=search.id, job_version=job.current_version,
        job_snapshot={"title": job.title}, weights=WEIGHTS, provider="ollama", model="test", timeout_seconds=120, max_attempts=1, status="ready")
    db.add_all([match, batch])
    db.flush()
    output = {f"{key}_{suffix}": value for key in WEIGHTS for suffix, value in
              [("score", 80), ("reason", "Relevant API work."), ("evidence", "Python API engineering.")]}
    output.update(exceptional_highlight="API engineering", exceptional_evidence="Python API engineering.")
    item = ScoringItem(batch_id=batch.id, cv_id=cv.id, cv_revision=cv.screening_revision, status="ready",
                       match_snapshot={}, result=validate_score(json.dumps(output), cv.sections, WEIGHTS))
    source = snapshot(db, interview)
    qa = InterviewAnalysis(interview_id=interview.id, kind="qa", provider="ollama", model="test", max_attempts=1,
                           timeout_seconds=120, status="succeeded", source_hash=fingerprint(source), source=source,
                           result=validate_output("qa", json.dumps(qa_result(source)), source))
    db.add_all([item, qa])
    db.commit()
    return {"path": f"/api/v1/assessments/interviews/{interview.id}", "interview": interview, "cv": cv, "job": job, "qa": qa, "item": item}


def save(client, values):
    preview = client.get(values["path"])
    assert preview.status_code == 200, preview.text
    assert preview.json()["preview"], preview.text
    response = client.post(values["path"], json={"source_hash": preview.json()["source_hash"]})
    assert response.status_code == 200, response.text
    return response.json()


def test_assessment_combines_scores_evidence_and_explicit_gaps(client, db, assessment_sources):
    saved = save(client, assessment_sources)
    assert not saved["stale"]
    result = saved["result"]
    assert result["cv_score"]["total_score"] == 80
    assert result["qa_dimensions"]["accuracy"] == 80
    assert result["position"] == "Further verification needed"
    assert any(item["title"] == "Unexplored requirement" for item in result["gaps"])
    assert any(e["turn"]["speaker"] == "candidate" for item in result["strengths"] for e in item["evidence"] if e["type"] == "transcript")
    assert result["interview_scores"] is None and len(result["warnings"]) == 3
    assert len(db.scalars(select(CandidateAssessment)).all()) == 1
    assert save(client, assessment_sources)["id"] == saved["id"]


def test_source_change_marks_saved_snapshot_stale_and_blocks_old_preview(client, db, assessment_sources):
    values = assessment_sources
    saved = save(client, values)
    values["cv"].screening_revision += 1
    db.commit()
    result = client.get(values["path"]).json()
    assert result["saved"]["stale"] and result["preview"] is None
    assert client.post(values["path"], json={"source_hash": saved["source_hash"]}).status_code == 409


def test_changed_result_requires_reload_before_save(client, db, assessment_sources):
    values = assessment_sources
    old = client.get(values["path"]).json()["source_hash"]
    values["qa"].result = {**values["qa"].result, "summary": "Updated grounded summary"}
    db.commit()
    assert client.post(values["path"], json={"source_hash": old}).status_code == 409


@pytest.mark.parametrize("field", ["approval", "qa", "score"])
def test_missing_or_outdated_prerequisites_cannot_save(client, db, assessment_sources, field):
    values = assessment_sources
    if field == "approval":
        values["job"].approved_version = None
    elif field == "qa":
        values["qa"].source_hash = "0" * 64
    else:
        values["item"].status = "failed"
    db.commit()
    assert client.get(values["path"]).json()["preview"] is None
    assert client.post(values["path"], json={"source_hash": "0" * 64}).status_code == 409


def test_assessment_is_private_and_cascades_with_its_round(client, db, assessment_sources):
    values = assessment_sources
    saved = save(client, values)
    db.add(User(email="other@example.com", full_name="Other", role="interviewer", password_hash=hash_password("sample-password-123")))
    db.commit()
    login(client, email="other@example.com")
    assert client.get(values["path"]).status_code == 404
    assert client.get(f"/api/v1/assessments/jobs/{values['job'].id}/interviews").status_code == 404
    login(client, "candidate")
    assert client.get(values["path"]).status_code == 403
    login(client)
    assert client.delete(f"/api/v1/interview-sessions/{values['interview'].id}").status_code == 204
    db.expire_all()
    assert db.get(CandidateAssessment, UUID(saved["id"])) is None
    assert db.get(ApplicationCV, values["cv"].id) is not None
