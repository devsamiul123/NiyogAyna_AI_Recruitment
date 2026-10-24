from uuid import UUID, uuid4
import json
import pytest
from sqlalchemy import func, select
from app.shared.applications.models import ApplicationCV
from app.modules.analysis_reports.assessments.models import CandidateAssessment
from app.shared.auth.models import User
from app.shared.auth.security import hash_password
from app.modules.jobs.models import Job
from app.modules.candidates.models import Candidate
from app.modules.interviews.models import Interview, InterviewAudioChunk
from app.modules.analysis_reports.analysis.analysis import validate_output
from app.modules.analysis_reports.analysis.models import InterviewAnalysis
from app.modules.analysis_reports.analysis.service import fingerprint, snapshot
from app.modules.cv_workspace.screening.analysis import validate_score
from app.modules.cv_workspace.screening.models import ScoringBatch, ScoringItem, SemanticMatch, SemanticSearch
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
    return {"path": f"/api/v1/analysis-reports/assessments/interviews/{interview.id}", "interview": interview, "cv": cv, "job": job, "qa": qa, "item": item}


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


def another_candidate(db, values, same_candidate=False):
    candidate = db.get(Candidate, values["interview"].candidate_id) if same_candidate else Candidate(
        job_id=values["job"].id, full_name="Another fictional candidate", email="another@example.com")
    db.add(candidate)
    db.flush()
    interview = Interview(job_id=values["job"].id, candidate_id=candidate.id, cv_id=values["cv"].id,
                          scheduled_at=values["interview"].scheduled_at, status="completed")
    db.add(interview)
    db.flush()
    db.add(InterviewAudioChunk(interview_id=interview.id, client_id=uuid4(), speaker="interviewer", offset_ms=0,
        duration_ms=3000, status="ready", result=[
            {"text": "How do you build Python APIs?", "speaker": "interviewer", "start_ms": 0, "end_ms": 1000},
            {"text": "I use FastAPI and automated tests.", "speaker": "candidate", "start_ms": 1000, "end_ms": 3000}]))
    db.flush()
    source = snapshot(db, interview)
    db.add(InterviewAnalysis(interview_id=interview.id, kind="qa", provider="ollama", model="test", max_attempts=1,
        timeout_seconds=120, status="succeeded", source_hash=fingerprint(source), source=source,
        result=validate_output("qa", json.dumps(qa_result(source)), source)))
    db.commit()
    return {**values, "interview": interview, "path": f"/api/v1/analysis-reports/assessments/interviews/{interview.id}"}


def compare_path(values, ids):
    return f"/api/v1/assessments/jobs/{values['job'].id}/compare?" + "&".join(f"interview_ids={value}" for value in ids)


def test_comparison_preserves_separate_scores_and_source_evidence(client, db, assessment_sources):
    first = save(client, assessment_sources)
    other = another_candidate(db, assessment_sources)
    second = save(client, other)
    response = client.get(compare_path(other, [other["interview"].id, assessment_sources["interview"].id]))
    assert response.status_code == 200, response.text
    values = response.json()
    assert [item["id"] for item in values["candidates"]] == [second["id"], first["id"]]
    assert values["model_warning"] is None
    assert values["candidates"][0]["result"]["strengths"][0]["evidence"]
    assert client.get(compare_path(other, [other["interview"].id] * 2)).status_code == 422
    assert client.get(compare_path(other, [other["interview"].id, uuid4()])).status_code == 404
    other["cv"].screening_revision += 1
    db.commit()
    assert client.get(compare_path(other, [other["interview"].id, assessment_sources["interview"].id])).status_code == 409


def test_comparison_rejects_duplicate_rounds_and_allows_labelled_mixed_dummy_data(client, db, assessment_sources):
    save(client, assessment_sources)
    duplicate = another_candidate(db, assessment_sources, True)
    save(client, duplicate)
    assert client.get(compare_path(duplicate, [duplicate["interview"].id, assessment_sources["interview"].id])).status_code == 422
    other = another_candidate(db, assessment_sources)
    other["interview"].synthetic = True
    db.commit()
    save(client, other)
    response = client.get(compare_path(other, [other["interview"].id, assessment_sources["interview"].id]))
    assert response.status_code == 200, response.text
    assert response.json()["synthetic_warning"]
    assert [row["result"]["interview"]["synthetic"] for row in response.json()["candidates"]] == [True, False]


def test_comparison_accepts_more_than_four_using_a_read_only_json_request(client, db, assessment_sources):
    save(client, assessment_sources)
    selected = [assessment_sources["interview"].id]
    for _ in range(5):
        other = another_candidate(db, assessment_sources)
        save(client, other)
        selected.append(other["interview"].id)
    before = db.scalar(select(func.count()).select_from(CandidateAssessment))
    path = f"/api/v1/assessments/jobs/{assessment_sources['job'].id}/compare"
    response = client.post(path, json={"interview_ids": [str(identifier) for identifier in selected]})
    assert response.status_code == 200, response.text
    assert [row["result"]["interview"]["id"] for row in response.json()["candidates"]] == [str(identifier) for identifier in selected]
    assert db.scalar(select(func.count()).select_from(CandidateAssessment)) == before
    assert client.get(compare_path(assessment_sources, selected)).status_code == 200
    assert client.post(path, json={"interview_ids": [str(selected[0])] * 2}).status_code == 422
    login(client, "candidate")
    assert client.post(path, json={"interview_ids": [str(identifier) for identifier in selected]}).status_code == 403


def test_bulk_session_delete_cascades_assessments_analysis_and_audio_preserving_other_rounds(client, db, assessment_sources):
    save(client, assessment_sources)
    second = another_candidate(db, assessment_sources)
    save(client, second)
    keep = another_candidate(db, assessment_sources)
    keep_assessment = save(client, keep)
    selected = [assessment_sources["interview"].id, second["interview"].id]
    response = client.request("DELETE", "/api/v1/interviews/sessions/bulk", json={
        "job_id": str(assessment_sources["job"].id), "session_ids": [str(identifier) for identifier in selected]})
    assert response.status_code == 204, response.text
    db.expire_all()
    for model in [Interview, InterviewAudioChunk, InterviewAnalysis, CandidateAssessment]:
        query = select(model).where(model.id.in_(selected)) if model is Interview else select(model).where(model.interview_id.in_(selected))
        assert not db.scalars(query).all()
    assert db.get(Interview, keep["interview"].id)
    assert db.get(CandidateAssessment, UUID(keep_assessment["id"]))
    assert db.get(ApplicationCV, assessment_sources["cv"].id)


def test_report_is_self_contained_escaped_private_and_read_only(client, db, assessment_sources):
    values = assessment_sources
    qa_result_value = dict(values["qa"].result)
    qa_result_value["summary"] = '<script>alert("private")</script>'
    values["qa"].result = qa_result_value
    db.commit()
    saved = save(client, values)
    response = client.get(values["path"] + "/report")
    assert response.status_code == 200, response.text
    assert "<script>" not in response.text and "&lt;script&gt;" in response.text
    assert "Evidence appendix" in response.text and 'href="#evidence-' in response.text
    assert "I use FastAPI and automated tests." in response.text
    assert "<html" in response.text and "@media print" in response.text
    assert "default-src 'none'" in response.headers["content-security-policy"]
    assert response.headers["cache-control"] == "no-store"
    assert "attachment" in client.get(values["path"] + "/report?download=true").headers["content-disposition"]
    db.expire_all()
    assert db.get(CandidateAssessment, UUID(saved["id"])).source_hash == saved["source_hash"]
    login(client, "candidate")
    assert client.get(values["path"] + "/report").status_code == 403


def test_report_requires_saved_current_assessment(client, db, assessment_sources):
    values = assessment_sources
    assert client.get(values["path"] + "/report").status_code == 409
    save(client, values)
    values["job"].current_version += 1
    db.commit()
    assert client.get(values["path"] + "/report").status_code == 409
