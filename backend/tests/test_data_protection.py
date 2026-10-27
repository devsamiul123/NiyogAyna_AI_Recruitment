import os
import time
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4
import pytest
from sqlalchemy import select
from app.shared.applications.models import ApplicationCV, CVFileCleanup, JobApplication
from app.shared.applications.service import cv_path
from app.shared.applications.worker import ApplicationWorker
from app.shared.auth.models import User
from app.shared.auth.security import hash_password
from app.modules.candidates.models import Candidate
from app.modules.cv_workspace.collection.temporary import purge_temporary_media, scratch_directory
from app.modules.interviews.models import Interview, InterviewAudioChunk
from test_assessments import assessment_sources, save
from test_auth import login
from test_interview_sessions import session_setup
from test_interview_transcripts import worker
from sqlalchemy.orm import sessionmaker


def test_candidate_erasure_removes_linked_results_and_files_but_keeps_account(client, db, assessment_sources):
    values = assessment_sources
    saved = save(client, values)
    interview, cv = values["interview"], values["cv"]
    candidate = db.get(Candidate, interview.candidate_id)
    account_id, candidate_id, interview_id, cv_id = candidate.user_id, candidate.id, interview.id, cv.id
    application = JobApplication(job_id=interview.job_id, user_id=account_id, candidate_id=candidate.id, job_version=1)
    db.add(application)
    db.flush()
    cv.application_id = application.id
    db.commit()
    path = cv_path(cv_id, "pdf")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"FICTIONAL TEST FILE")
    directory = client.get("/api/v1/candidates/directory").json()
    assert directory["candidates"][0]["candidate_ids"] == [str(candidate_id)]
    response = client.request("DELETE", "/api/v1/candidates", json={"candidate_ids": [str(candidate_id)]})
    assert response.status_code == 204, response.text
    db.expire_all()
    assert db.get(Candidate, candidate_id) is None
    assert db.get(Interview, interview_id) is None
    assert db.get(ApplicationCV, cv_id) is None
    assert db.get(User, account_id) is not None
    assert client.get(values["path"]).status_code == 404
    assert db.scalar(select(CVFileCleanup.file_id)) == cv_id
    ApplicationWorker(sessionmaker(bind=db.get_bind())).cleanup()
    assert not path.exists()
    assert db.scalar(select(CVFileCleanup.id)) is None


def test_candidate_erasure_enforces_owner_role_and_atomic_selection(client, db):
    session = session_setup(client, db)
    identifier = session["candidate_id"]
    payload = {"candidate_ids": [identifier]}
    assert client.request("DELETE", "/api/v1/candidates", json={"candidate_ids": [identifier, str(uuid4())]}).status_code == 404
    assert db.get(Candidate, UUID(identifier)) is not None
    db.add(User(email="other@example.com", full_name="Other", role="interviewer", password_hash=hash_password("sample-password-123")))
    db.commit()
    login(client, email="other@example.com")
    assert client.request("DELETE", "/api/v1/candidates", json=payload).status_code == 404
    login(client, "candidate")
    assert client.request("DELETE", "/api/v1/candidates", json=payload).status_code == 403
    login(client)
    assert client.request("DELETE", "/api/v1/candidates", json={"candidate_ids": [identifier, identifier]}).status_code == 422
    assert client.request("DELETE", "/api/v1/candidates", json={"candidate_ids": []}).status_code == 422
    assert client.request("DELETE", "/api/v1/candidates", json=payload, headers={"X-Requested-With": ""}).status_code == 403


def test_erasure_rejects_shared_cv_without_deleting_other_candidate(client, db, assessment_sources):
    values = assessment_sources
    candidate = Candidate(job_id=values["job"].id, full_name="Fictional second", email="second@example.invalid")
    db.add(candidate)
    db.flush()
    db.add(Interview(job_id=values["job"].id, candidate_id=candidate.id, cv_id=values["cv"].id,
        scheduled_at=values["interview"].scheduled_at, status="scheduled"))
    db.commit()
    response = client.request("DELETE", "/api/v1/candidates", json={"candidate_ids": [str(values["interview"].candidate_id)]})
    assert response.status_code == 409
    assert db.get(ApplicationCV, values["cv"].id) is not None
    assert db.get(Candidate, candidate.id) is not None


def test_raw_audio_expiry_keeps_saved_text_and_blocks_late_recognition(client, db):
    session = session_setup(client, db)
    old = datetime.now(timezone.utc) - timedelta(days=2)
    chunks = [InterviewAudioChunk(interview_id=UUID(session["id"]), client_id=uuid4(), speaker="candidate", offset_ms=i * 1000,
        duration_ms=1000, audio=b"FICTIONAL", status=status, created_at=old,
        result=[{"text": "Saved fictional answer", "start_ms": 0, "end_ms": 900}] if status == "ready" else [])
        for i, status in enumerate(["queued", "running", "ready"])]
    db.add_all(chunks)
    db.commit()
    ids = [chunk.id for chunk in chunks]
    processor = worker(db)
    assert processor.claim() is None
    processor.process({"id": ids[1], "provider": "local", "audio": b"FICTIONAL", "duration": 1000})
    db.expire_all()
    assert [db.get(InterviewAudioChunk, key).status for key in ids] == ["discarded", "discarded", "ready"]
    assert all(db.get(InterviewAudioChunk, key).audio is None for key in ids)
    assert db.get(InterviewAudioChunk, ids[1]).result == []
    assert db.get(InterviewAudioChunk, ids[2]).result[0]["text"] == "Saved fictional answer"


def test_only_stale_owned_ocr_directories_are_purged(anonymous_client):
    directory = scratch_directory()
    old, recent, unrelated = [directory / name for name in ["cv-ocr-old", "cv-ocr-recent", "another-directory"]]
    for path in [old, recent, unrelated]:
        path.mkdir()
        (path / "fictional.png").write_bytes(b"FICTIONAL")
    timestamp = time.time() - 7200
    for path in [old, unrelated]:
        os.utime(path, (timestamp, timestamp))
    purge_temporary_media()
    assert not old.exists()
    assert recent.exists() and unrelated.exists()
