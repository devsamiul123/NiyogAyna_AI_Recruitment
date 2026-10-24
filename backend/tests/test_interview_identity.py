from datetime import datetime, timedelta, timezone
from uuid import UUID
import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker
from app.core.config import get_settings
from app.modules.interviews.models import Interview, InterviewIdentityReference
from app.modules.interviews.room.identity_retention import IdentityRetentionWorker
from app.shared.applications.models import ApplicationCV
from test_interview_sessions import session_setup
from test_auth import login


@pytest.fixture(autouse=True)
def private_identity_storage(client, tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "interview_identity_dir", str(tmp_path / "private_identity"))


def vector(index=0):
    return [1.0 if position == index else 0.0 for position in range(256)]


def enrollment(client, path):
    return client.post(path + "/identity/reference", json={"descriptor": vector(), "consent": True})


def setup_identity(client, db):
    value = session_setup(client, db)
    path = "/api/v1/interviews/sessions/" + value["id"]
    login(client, "candidate")
    assert client.post(path + "/join").status_code == 200
    return value, path


def test_explicit_consent_encrypted_reference_and_unknown_states(client, db):
    value, path = setup_identity(client, db)
    assert client.post(path + "/identity/check", json={"descriptor": vector()}).status_code == 409
    assert client.post(path + "/identity/reference", json={"descriptor": vector(), "consent": False}).status_code == 422
    assert enrollment(client, path).status_code == 201
    row = db.scalar(select(InterviewIdentityReference))
    assert b"[1.0" not in row.encrypted_descriptor
    from app.modules.interviews.room.identity_store import decrypt_descriptor
    assert decrypt_descriptor(row.encrypted_descriptor) == vector()
    matched = client.post(path + "/identity/check", json={"descriptor": vector()}).json()
    assert matched["state"] == "matched" and matched["similarity"] == 1
    assert matched["profile"] is None
    unknown = client.post(path + "/identity/check", json={"descriptor": vector(1)}).json()
    assert unknown["state"] == "unknown" and unknown["reason"] == "low_similarity"
    for reason in ["no_face", "multiple_faces", "camera_off", "model_unavailable"]:
        response = client.post(path + "/identity/unknown", json={"reason": reason})
        assert response.json()["state"] == "unknown" and response.json()["reason"] == reason
    assert client.get(path + "/identity").headers["cache-control"] == "no-store"


def test_only_interviewer_sees_profile_before_enrollment_and_after_stale_checks(client, db):
    value, path = setup_identity(client, db)
    record = db.get(Interview, UUID(value["id"]))
    cv = ApplicationCV(job_id=record.job_id, filename="fictional.pdf", size_bytes=5, profile={"experience": "Fictional developer", "skills": "Python"})
    db.add(cv); db.flush()
    record.cv_id = cv.id
    db.commit()
    login(client)
    initial = client.get(path + "/identity").json()
    assert initial["state"] == "unknown" and initial["profile"]["summary"]["skills"] == "Python"
    login(client, "candidate")
    enrollment(client, path)
    assert client.post(path + "/identity/check", json={"descriptor": vector()}).json()["profile"] is None
    login(client)
    result = client.get(path + "/identity").json()
    assert result["profile"]["experience"] == "Fictional developer"
    assert result["profile"]["skills"] == "Python"
    assert result["profile"]["pre_interview_score"] is None
    assert client.post(path + "/identity/reference", json={"descriptor": vector(), "consent": True}).status_code == 403
    assert client.delete(path + "/identity/reference").status_code == 403
    db.expire_all()
    record = db.get(Interview, record.id)
    record.identity_result = {**record.identity_result, "at": (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat()}
    db.commit()
    stale = client.get(path + "/identity").json()
    assert stale["state"] == "unknown" and stale["profile"]["skills"] == "Python"


def test_withdrawal_expiry_and_corrupted_reference_never_disclose_profile(client, db):
    value, path = setup_identity(client, db)
    enrollment(client, path)
    row = db.scalar(select(InterviewIdentityReference))
    row.encrypted_descriptor = b"invalid"
    db.commit()
    assert client.post(path + "/identity/check", json={"descriptor": vector()}).json()["reason"] == "reference_unavailable"
    enrollment(client, path)
    client.post(path + "/identity/check", json={"descriptor": vector()})
    assert client.delete(path + "/identity/reference").status_code == 204
    db.expire_all()
    assert not db.scalar(select(InterviewIdentityReference))
    assert db.get(Interview, UUID(value["id"])).identity_result is None
    enrollment(client, path)
    row = db.scalar(select(InterviewIdentityReference))
    row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db.commit()
    assert not client.get(path + "/identity").json()["enrolled"]
    assert client.post(path + "/identity/check", json={"descriptor": vector()}).status_code == 409
    IdentityRetentionWorker(sessionmaker(bind=db.get_bind())).purge()
    db.expire_all()
    assert not db.scalar(select(InterviewIdentityReference))


@pytest.mark.parametrize("descriptor", [[], [0.0] * 256, [float("inf")] * 256, [101.0] * 256], ids=["empty", "zero", "infinite", "unbounded"])
def test_invalid_descriptors_are_rejected(client, db, descriptor):
    value, path = setup_identity(client, db)
    if descriptor and not all(number != float("inf") for number in descriptor):
        response = client.post(path + "/identity/reference", content='{"descriptor":[' + ','.join(['1e999'] * 256) + '],"consent":true}', headers={"Content-Type": "application/json"})
    else:
        response = client.post(path + "/identity/reference", json={"descriptor": descriptor, "consent": True})
    assert response.status_code == 422
    assert not db.scalar(select(InterviewIdentityReference))


def test_identity_access_deletion_and_completed_room(client, db):
    value, path = setup_identity(client, db)
    enrollment(client, path)
    login(client)
    client.post(path + "/end")
    login(client, "candidate")
    assert enrollment(client, path).status_code == 409
    assert client.post(path + "/identity/check", json={"descriptor": vector()}).status_code == 409
    assert client.delete(path + "/identity/reference").status_code == 204
    login(client)
    assert client.request("DELETE", "/api/v1/jobs/" + value["job_id"], json={"base_version": 1}).status_code == 204
    db.expire_all()
    assert not db.scalar(select(InterviewIdentityReference))
    assert client.get(path + "/identity").status_code == 404


def test_profile_uses_only_current_scores_and_candidate_cannot_read_them(client, db):
    from app.modules.jobs.models import Job
    from app.modules.cv_workspace.screening.models import SemanticSearch, ScoringBatch, ScoringItem
    value, path = setup_identity(client, db)
    record = db.get(Interview, UUID(value["id"]))
    job = db.get(Job, record.job_id)
    job.approved_version = job.current_version
    cv = ApplicationCV(job_id=job.id, filename="fictional.pdf", size_bytes=1, profile={"skills": "SQL"})
    db.add(cv); db.flush()
    record.cv_id = cv.id
    search = SemanticSearch(job_id=job.id, job_version=1, embedding_model="fictional", requirements=[], match_threshold=.5, close_threshold=.4)
    db.add(search); db.flush()
    batch = ScoringBatch(job_id=job.id, search_id=search.id, job_version=1, job_snapshot={}, weights={}, provider="fictional", model="fictional", timeout_seconds=10, max_attempts=1)
    db.add(batch); db.flush()
    score = ScoringItem(batch_id=batch.id, cv_id=cv.id, cv_revision=0, status="ready", match_snapshot={}, result={"total_score": 61, "dimensions": {"technical_skills": {"score": 60, "reason": "Probe SQL experience."}, "qualifications": {"score": 90, "reason": "Strong evidence."}}})
    db.add(score); db.commit()
    enrollment(client, path)
    assert client.post(path + "/identity/check", json={"descriptor": vector()}).json()["profile"] is None
    login(client)
    profile = client.get(path + "/identity").json()["profile"]
    assert profile["pre_interview_score"] == 61
    assert profile["areas_to_probe"] == [{"area": "technical skills", "reason": "Probe SQL experience."}]
    cv.screening_revision += 1
    db.commit()
    assert client.get(path + "/identity").json()["profile"]["pre_interview_score"] is None


def test_candidate_account_deletion_removes_reference_and_session_access(client, db):
    value, path = setup_identity(client, db)
    enrollment(client, path)
    assert client.request("DELETE", "/api/v1/auth/me", json={"password": "sample-password-123"}).status_code == 204
    db.expire_all()
    assert not db.scalar(select(InterviewIdentityReference))
    assert client.get(path + "/identity").status_code == 401
    login(client)
    assert client.get(path + "/identity").status_code == 404
    assert db.get(Interview, UUID(value["id"])) is None
