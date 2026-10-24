from uuid import UUID
from datetime import datetime, timedelta, timezone
import asyncio
from sqlalchemy import select, func
from app.modules.interviews.schedule.invitations.models import InterviewInvitation
from app.shared.applications.models import ApplicationCV
from app.modules.jobs.models import Job
from test_invitations import ranked, smtp_settings, payload, processor, FakeMailer
from test_screening import scoring_provider, drain
from test_auth import login
from test_foundation import make_job


def test_cancelled_invitation_can_be_requeued_for_same_appointment_without_duplicate_record(client, db, ranked):
    job_id, ids, rows = ranked
    path = f"/api/v1/interviews/invitations/jobs/{job_id}"
    initial = client.post(path, json=payload(rows[:1])).json()[0]
    assert client.post(path + "/" + initial["id"] + "/cancel").status_code == 200
    assert str(ids[0]) not in client.get(path).json()["reserved_cv_ids"]
    rescheduled = client.post(path, json=payload(rows[:1], scheduled_at=initial["scheduled_at"]))
    assert rescheduled.status_code == 202
    assert rescheduled.json()[0]["id"] == initial["id"]
    assert db.scalar(select(func.count()).select_from(InterviewInvitation)) == 1
    mailer = FakeMailer()
    asyncio.run(drain(processor(db, mailer)))
    assert len(mailer.sent) == 1


def test_shared_demo_email_sends_per_cv_and_mixed_job_selection_is_atomic(client, db, ranked):
    job_id, ids, rows = ranked
    path = f"/api/v1/interviews/invitations/jobs/{job_id}"
    cv = db.get(ApplicationCV, UUID(rows[1]["cv_id"]))
    cv.screening_contact = {"email": "alex@example.com"}
    db.commit()
    other = make_job(client, "Other job")
    assert client.post(f"/api/v1/invitations/jobs/{other['id']}", json=payload(rows)).status_code == 409
    assert client.post(path, json=payload([rows[0], rows[0]])).status_code == 422
    assert db.scalar(select(func.count()).select_from(InterviewInvitation)) == 0
    request = payload(rows)
    response = client.post(path, json=request)
    assert response.status_code == 202
    assert client.post(path, json=request).status_code == 409
    mailer = FakeMailer()
    asyncio.run(drain(processor(db, mailer)))
    assert len(mailer.sent) == 2
    assert {record["recipient"] for record in mailer.sent} == {"alex@example.com"}
    assert len({record["id"] for record in mailer.sent}) == 2


def test_job_changes_and_expired_time_cancel_pending_mail(client, db, ranked):
    job_id, ids, rows = ranked
    path = f"/api/v1/interviews/invitations/jobs/{job_id}"
    records = client.post(path, json=payload(rows)).json()
    invitation = db.get(InterviewInvitation, UUID(records[0]["id"]))
    invitation.scheduled_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db.commit()
    mailer = FakeMailer()
    p = processor(db, mailer)
    state = p.claim()
    if state[0] != invitation.id:
        job = db.get(Job, UUID(job_id))
        job.approved_version = None
        db.commit()
    p.deliver(*state)
    job = db.get(Job, UUID(job_id))
    job.approved_version = None
    db.commit()
    asyncio.run(drain(p))
    assert not mailer.sent
    assert {row["status"] for row in client.get(path).json()["invitations"]} == {"cancelled"}


def test_other_interviewer_and_cross_site_mutation_have_no_invitation_access(client, db, ranked):
    from app.shared.auth.models import User
    from app.shared.auth.security import hash_password
    job_id, ids, rows = ranked
    path = f"/api/v1/interviews/invitations/jobs/{job_id}"
    assert client.post(path, json=payload(rows), headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    db.add(User(email="other@example.com", full_name="Other owner", role="interviewer",
                password_hash=hash_password("sample-password-123")))
    db.commit()
    assert client.post("/api/v1/auth/login", json={"email": "other@example.com", "password": "sample-password-123"}).status_code == 200
    assert client.get(path).status_code == 404
    assert client.post(path, json=payload(rows)).status_code == 404


def test_worker_recording_error_becomes_uncertain_without_resending(client, db, ranked, monkeypatch):
    import pytest
    job_id, ids, rows = ranked
    path = f"/api/v1/interviews/invitations/jobs/{job_id}"
    record = client.post(path, json=payload(rows[:1])).json()[0]
    mailer = FakeMailer()
    p = processor(db, mailer)
    def broken(*args):
        raise RuntimeError("Simulated recording failure")
    monkeypatch.setattr(p, "deliver", broken)
    with pytest.raises(RuntimeError):
        asyncio.run(p.run_one())
    assert client.get(path).json()["invitations"][0]["status"] == "uncertain"
    assert client.post(path + "/" + record["id"] + "/retry").status_code == 409
    assert not mailer.sent


def test_email_only_edit_preserves_contact_and_invites_corrected_recipient(client, db, ranked):
    job_id, ids, rows = ranked
    target = rows[0]
    cv = db.get(ApplicationCV, UUID(target["cv_id"]))
    cv.screening_contact = {"name": "Reviewed Candidate", "email": "wrong@example.com", "phone": "+880123456789", "address": "Demo address"}
    db.commit()
    path = f"/api/v1/screening/jobs/{job_id}/files/{target['cv_id']}/contact"
    for email in ["not-an-email", "correct@example.com\nBCC:other@example.com"]:
        assert client.patch(path, json={"email": email}).status_code == 422
    response = client.patch(path, json={"email": "correct@example.com"})
    assert response.status_code == 200
    contact = response.json()
    assert contact["name"] == "Reviewed Candidate" and contact["phone"] == "+880123456789" and contact["address"] == "Demo address"
    assert contact["email"] == "correct@example.com" and contact["confirmed"]
    ranks = client.get(f"/api/v1/cv-workspace/screening/jobs/{job_id}/ranking").json()["candidates"]
    assert next(row for row in ranks if row["cv_id"] == target["cv_id"])["contact"]["email"] == "correct@example.com"
    assert next(row for row in ranks if row["cv_id"] != target["cv_id"])["contact"]["email"] == "morgan@example.com"
    queued = client.post(f"/api/v1/interviews/invitations/jobs/{job_id}", json=payload(ranks))
    assert queued.status_code == 202
    mailer = FakeMailer()
    asyncio.run(drain(processor(db, mailer)))
    assert {record["recipient"] for record in mailer.sent} == {"correct@example.com", "morgan@example.com"}
    login(client, "candidate")
    assert client.patch(path, json={"email": "other@example.com"}).status_code == 403
