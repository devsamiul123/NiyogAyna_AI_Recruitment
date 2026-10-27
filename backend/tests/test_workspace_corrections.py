import asyncio
import json
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4
import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker
from app.shared.auth.models import User
from app.shared.auth.security import verify_password
from app.shared.applications.models import ApplicationCV, JobApplication
from app.modules.candidates.models import Candidate
from app.modules.interviews.models import Interview, InterviewAudioChunk
from app.modules.analysis_reports.analysis.models import InterviewAnalysis
from app.modules.analysis_reports.analysis.worker import AnalysisWorker
from app.modules.analysis_reports.analysis.analysis import validate_output
from test_foundation import make_job
from test_auth import login
from test_interview_analysis import completed, review, qa_result, analysis_provider
from test_interview_transcripts import setup_capture, audio


def test_host_can_upload_labelled_remote_track_but_candidate_cannot_claim_roles(client, db):
    _, path = setup_capture(client, db)
    payload = {"transcription_provider": "assemblyai", "client_id": str(uuid4()), "offset_ms": "0", "speaker_label": "candidate"}
    response = client.post(path + "/audio", data=payload, files={"file": ("audio.wav", audio(), "audio/wav")})
    assert response.status_code == 202, response.text
    assert db.get(InterviewAudioChunk, UUID(response.json()["id"])).speaker == "candidate"
    login(client, "candidate")
    payload["client_id"] = str(uuid4())
    assert client.post(path + "/audio", data=payload, files={"file": ("audio.wav", audio(), "audio/wav")}).status_code == 403


def test_saved_room_labels_enable_analysis_and_invalidate_saved_sources(client, db, analysis_provider):
    path, interview = completed(client, db)
    rows = client.get(path).json()["turns"]
    room = "/api/v1/interviews/sessions/" + str(interview.id)
    for row, speaker in zip(rows, ["interviewer", "candidate"]):
        chunk, index = row["id"].split(":")
        assert client.patch(room + "/transcript/" + chunk + "/" + index, json={"speaker": speaker}).status_code == 200
    value = client.get(path).json()
    assert not value["review_required"] and value["review"] is None
    assert [row["speaker"] for row in value["turns"]] == ["interviewer", "candidate"]
    assert client.post(path + "/qa", json={"provider": "ollama", "model": "text-model"}).status_code == 202
    login(client, "candidate")
    assert client.patch(room + "/transcript/" + chunk + "/" + index, json={"speaker": "interviewer"}).status_code == 403


def test_bulk_scheduling_is_atomic_staggered_and_rejects_duplicate_slots(client, db):
    job = make_job(client)
    candidates = [Candidate(job_id=UUID(job["id"]), full_name="Batch " + str(index), email="batch@example.invalid") for index in range(2)]
    db.add_all(candidates); db.commit()
    payload = {"job_id": job["id"], "candidate_ids": [str(row.id) for row in candidates], "scheduled_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(), "interval_minutes": 45}
    invalid = {**payload, "candidate_ids": [str(candidates[0].id), str(uuid4())]}
    assert client.post("/api/v1/interviews/sessions/bulk", json=invalid).status_code == 422
    assert not db.scalars(select(Interview)).all()
    response = client.post("/api/v1/interviews/sessions/bulk", json=payload)
    assert response.status_code == 201, response.text
    rows = response.json()
    assert (datetime.fromisoformat(rows[1]["scheduled_at"]) - datetime.fromisoformat(rows[0]["scheduled_at"])).total_seconds() == 2700
    assert client.post("/api/v1/interviews/sessions/bulk", json=payload).status_code == 409
    later = {**payload, "scheduled_at": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()}
    assert client.post("/api/v1/interviews/sessions/bulk", json=later).status_code == 201
    assert len(db.scalars(select(Interview)).all()) == 4
    assert client.post("/api/v1/interviews/sessions/bulk", json={**payload, "scheduled_at": "2000-01-01T00:00:00Z"}).status_code == 422
    login(client, "candidate")
    assert client.post("/api/v1/interviews/sessions/bulk", json=payload).status_code == 403


def test_directory_groups_explicit_accounts_and_counts_applications_and_participation(client, db):
    account = db.scalar(select(User).where(User.role == "candidate"))
    jobs = [make_job(client, title="Role " + str(index)) for index in range(2)]
    for job in jobs:
        candidate = Candidate(job_id=UUID(job["id"]), user_id=account.id, full_name=account.full_name, email=account.email)
        db.add(candidate); db.flush()
        db.add(JobApplication(job_id=candidate.job_id, user_id=account.id, candidate_id=candidate.id, job_version=1))
        db.add(Interview(job_id=candidate.job_id, candidate_id=candidate.id, scheduled_at=datetime.now(timezone.utc), candidate_joined_at=datetime.now(timezone.utc)))
    db.commit()
    response = client.get("/api/v1/candidates/directory").json()
    assert response["total"] == 1
    row = response["candidates"][0]
    assert row["applications"] == 2 and row["appointed"] == 2 and row["participated"] == 2 and row["score"] is None
    assert client.get("/api/v1/candidates/directory?job_id=" + jobs[0]["id"]).json()["total"] == 1
    assert client.get("/api/v1/candidates/directory?job_id=" + str(uuid4())).status_code == 404
    login(client, "candidate")
    assert client.get("/api/v1/candidates/directory").status_code == 403


def test_dummy_accounts_password_hashes_and_queued_marked_transcripts(client, db, monkeypatch, analysis_provider):
    job = make_job(client)
    path = "/api/v1/cv-workspace/jobs/" + job["id"]
    response = client.post(path + "/synthetic", json={"count": 1, "create_accounts": True, "sections": ["skills"]})
    assert response.status_code == 201, response.text
    data = response.json(); credential = data["credentials"][0]
    account = db.scalar(select(User).where(User.email == credential["username"]))
    assert account.role == "candidate" and verify_password(credential["password"], account.password_hash)
    candidate_response = client.get("/api/v1/candidates")
    assert candidate_response.status_code == 200, candidate_response.text
    assert any(row["email"] == credential["username"] for row in candidate_response.json())
    assert client.get("/api/v1/interviews/sessions").status_code == 200
    cv = db.get(ApplicationCV, UUID(data["files"][0]["id"]))
    assert cv.application_id and credential["password"] not in str(cv.synthetic_details)
    cv.sections = [{"text": "Build Python APIs", "location": "Page 1"}]; db.commit()
    application = db.get(JobApplication, cv.application_id)
    session = client.post("/api/v1/interviews/sessions", json={"job_id": job["id"], "candidate_id": str(application.candidate_id),
        "cv_id": str(cv.id), "scheduled_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()})
    assert session.status_code == 201, session.text
    payload = {"interview_ids": [session.json()["id"]], "questions": 2, "provider": "ollama", "model": "text-model"}
    assert client.post(path.replace("/cv-workspace/", "/interviews/synthetic/") + "/transcripts", json=payload).status_code == 409
    monkeypatch.setattr("app.modules.interviews.synthetic.service.eligible_cvs", lambda db, job: [{"cv_id": cv.id, "filename": cv.filename, "result": {"total_score": 80}}])
    result = client.post(path.replace("/cv-workspace/", "/interviews/synthetic/") + "/transcripts", json=payload)
    assert result.status_code == 202, result.text
    from app.modules.interviews.synthetic.worker import TranscriptGenerationWorker
    analysis_provider.output = {"exchanges": [{"question": "Explain Python APIs.", "answer": "I use FastAPI."},
        {"question": "How do you test?", "answer": "I use pytest."}]}
    asyncio.run(TranscriptGenerationWorker(sessionmaker(bind=db.get_bind()), analysis_provider).run_one())
    db.expire_all()
    interview_id = client.get(path.replace("/cv-workspace/", "/interviews/synthetic/") + "/transcripts").json()[0]["items"][0]["interview_id"]
    interview = db.get(Interview, UUID(interview_id))
    assert interview.synthetic and interview.status == "completed" and interview.cv_id == cv.id
    assert len(db.scalars(select(InterviewAudioChunk).where(InterviewAudioChunk.interview_id == interview.id)).all()) == 4
    assert interview_id == session.json()["id"]
    assert client.post(path.replace("/cv-workspace/", "/interviews/synthetic/") + "/transcripts", json=payload).status_code == 409
    assert login(client, email=credential["username"], password=credential["password"]).status_code == 200
    assert client.get("/api/v1/auth/me").json()["email"] == credential["username"]
    login(client, "candidate")
    assert client.get("/api/v1/analysis-reports/interviews/" + interview_id).status_code == 403


def test_unique_exact_quote_repairs_id_and_fabricated_answer_is_left_unassessed(client, db):
    path, interview = completed(client, db)
    review(client, path)
    from app.modules.analysis_reports.analysis.service import snapshot
    source = snapshot(db, interview)
    result = qa_result(source)
    result["pairs"][0]["answer_evidence"][0]["turn_id"] = "shortened-wrong-id"
    repaired = validate_output("qa", json.dumps(result), source)
    assert repaired["pairs"][0]["answer_evidence"][0]["turn_id"] == source["turns"][1]["id"]
    result["pairs"][0]["answer_evidence"][0]["quote"] = "Invented evidence"
    repaired = validate_output("qa", json.dumps(result), source)
    assert repaired["pairs"][0]["answer"] is None
    assert all(repaired["pairs"][0][key]["score"] is None for key in ["relevance", "accuracy", "completeness", "clarity"])


def test_invalid_grounding_retry_includes_validation_feedback(client, db, analysis_provider, processing_policy):
    processing_policy(max_attempts=2)
    path, interview = completed(client, db)
    review(client, path)
    response = client.post(path + "/qa", json={"provider": "ollama", "model": "text-model"})
    identifier = UUID(response.json()["id"])
    source = db.get(InterviewAnalysis, identifier).source
    valid = qa_result(source)
    prompts = []
    async def generate(provider, model, prompt, **kwargs):
        prompts.append(prompt)
        result = json.loads(json.dumps(valid))
        if len(prompts) == 1:
            result["pairs"][0]["question_evidence"][0]["quote"] = "Invented question"
            result["coverage"] = []
        yield json.dumps(result)
    analysis_provider.stream_text = generate
    asyncio.run(AnalysisWorker(sessionmaker(bind=db.get_bind()), analysis_provider).run_one())
    db.expire_all()
    assert db.get(InterviewAnalysis, identifier).status == "succeeded"
    assert len(prompts) == 2 and "Validation problem:" in prompts[1]
