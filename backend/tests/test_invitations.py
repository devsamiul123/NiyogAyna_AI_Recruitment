import asyncio
import smtplib
from datetime import datetime, timedelta, timezone
from uuid import UUID
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import delete, func, select
from sqlalchemy.orm import sessionmaker
from app.core.config import Settings, get_settings
from app.integrations.mail import Mailer, MailError, invitation_message
from app.shared.applications.models import ApplicationCV
from app.modules.interviews.schedule.invitations.models import InterviewInvitation
from app.modules.interviews.models import Interview
from app.modules.candidates.models import Candidate
from app.shared.applications.models import JobApplication
from app.shared.auth.models import User
from app.modules.interviews.schedule.invitations.worker import InvitationWorker
from test_auth import login
from test_screening import setup_job, search, score_payload, drain, worker, scoring_provider


@pytest.fixture
def smtp_settings(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "mail.example.com")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "recruiting@example.com")
    get_settings.cache_clear()
    return get_settings()


@pytest.fixture
def ranked(client, db, scoring_provider, smtp_settings):
    job_id, ids = setup_job(client, db)
    workspace = search(client, db, job_id, scoring_provider)
    prefix = f"/api/v1/cv-workspace/screening/jobs/{job_id}"
    assert client.post(prefix + "/score", json=score_payload(workspace["search"]["id"], ids[:2])).status_code == 202
    asyncio.run(drain(worker(db, scoring_provider)))
    for cv_id, email in zip(ids[:2], ["alex@example.com", "morgan@example.com"]):
        assert client.patch(prefix + f"/files/{cv_id}/contact", json={"name": "Reviewed Candidate", "email": email}).status_code == 200
    rows = client.get(prefix + "/ranking").json()["candidates"]
    return job_id, ids, rows


def payload(rows, **extra):
    return {
        "score_ids": [row["id"] for row in rows],
        "scheduled_at": (datetime.now(timezone.utc) + timedelta(days=7)).isoformat(),
        "meeting_url": "https://meet.example.com/interview",
        "message": "Please bring your portfolio.",
        "contacts_reviewed": True,
        **extra,
    }


def test_invitation_batch_uses_office_slots_for_email_and_sessions(client, db, ranked):
    from app.shared.scheduling.models import OfficeCalendar
    from test_office_reviews import policy
    job_id, _, rows = ranked
    calendar = db.get(OfficeCalendar, 1)
    calendar.settings, calendar.version = policy(), 1
    db.commit()
    response = client.post(f"/api/v1/interviews/invitations/jobs/{job_id}", json=payload(rows,
        scheduled_at="2030-01-01T10:45:00Z", interval_minutes=30, calendar_version=1))
    assert response.status_code == 202, response.text
    for index, invitation in enumerate(response.json()):
        expected = datetime(2030, 1, 3, 3, index * 30, tzinfo=timezone.utc)
        assert datetime.fromisoformat(invitation["scheduled_at"]) == expected
        interview = db.get(Interview, UUID(invitation["interview_id"]))
        assert interview.scheduled_at.replace(tzinfo=timezone.utc) == expected


class FakeMailer:
    def __init__(self, error=None):
        self.sent, self.error = [], error

    def send(self, state):
        if self.error:
            raise self.error
        self.sent.append(state)


@pytest.mark.parametrize("legacy_link", [False, True])
def test_invitation_defaults_and_legacy_loopback_use_wifi_origin(client, db, ranked, monkeypatch, legacy_link):
    job_id, _, rows = ranked
    monkeypatch.setattr(get_settings(), "application_base_url", "http://192.168.1.20:8080")
    values = payload(rows)
    if legacy_link:
        values["meeting_url"] = "http://localhost:8080/candidate/interviews"
    else:
        values.pop("meeting_url")
    path = f"/api/v1/interviews/invitations/jobs/{job_id}"
    assert client.get(path).json()["default_meeting_url"] == "http://192.168.1.20:8080/candidate/interviews"
    response = client.post(path, json=values)
    assert response.status_code == 202, response.text
    mailer = FakeMailer()
    asyncio.run(drain(processor(db, mailer)))
    assert len(mailer.sent) == len(rows)
    assert all(row["meeting_url"].startswith("http://192.168.1.20:8080/interviews/") and "#invite=" in row["meeting_url"] for row in mailer.sent)


def processor(db, mailer):
    return InvitationWorker(sessionmaker(bind=db.get_bind(), expire_on_commit=False), mailer)


def test_reviewed_body_template_is_saved_and_rendered_separately_for_each_recipient(client, db, ranked):
    job_id, _, rows = ranked
    template = "Welcome {{candidate_name}},\nYour {{job_title}} interview: {{interview_time}}\n{{meeting_url}}"
    response = client.post(f"/api/v1/interviews/invitations/jobs/{job_id}", json=payload(rows, body_template=template))
    assert response.status_code == 202, response.text
    assert all(row.body_template == template for row in db.scalars(select(InterviewInvitation)))
    mailer = FakeMailer()
    asyncio.run(drain(processor(db, mailer)))
    assert len(mailer.sent) == 2
    for state in mailer.sent:
        body = invitation_message(state, get_settings()).get_content()
        assert f"Welcome {state['candidate_name']}" in body
        assert state["meeting_url"] in body and "{{candidate_name}}" not in body


@pytest.mark.parametrize("meeting_url", ["http://localhost:8080/candidate", "https://meet.example.com/interview"])
def test_selected_invitations_persist_send_individually_and_prevent_duplicates(client, db, ranked, meeting_url):
    job_id, ids, rows = ranked
    path = f"/api/v1/interviews/invitations/jobs/{job_id}"
    values = payload(rows, meeting_url=meeting_url)
    response = client.post(path, json=values)
    assert response.status_code == 202, response.text
    assert all(row["status"] == "queued" and row["meeting_url"] == "http://localhost:8080/interviews/" + row["interview_id"] for row in response.json())
    assert client.post(path, json=values).status_code == 409
    assert client.get(path).json()["total"] == 2
    login(client, "candidate")
    mailer = FakeMailer()
    asyncio.run(drain(processor(db, mailer)))
    assert len(mailer.sent) == 2 and len({row["recipient"] for row in mailer.sent}) == 2
    assert all(row["meeting_url"].startswith("http://localhost:8080/interviews/") and "#invite=" in row["meeting_url"] for row in mailer.sent)
    login(client, "interviewer")
    history = client.get(path).json()
    assert all(row["status"] == "sent" and row["sent_at"] and row["meeting_url"] == "http://localhost:8080/interviews/" + row["interview_id"] and "#invite=" not in row["meeting_url"] for row in history["invitations"])
    assert client.post(path + "/" + response.json()[0]["id"] + "/retry").status_code == 409
    assert client.get(path + "?offset=1&limit=1").json()["total"] == 2


@pytest.mark.parametrize("change", [
    {"contacts_reviewed": False},
    {"scheduled_at": "2020-01-01T10:00:00Z"},
    {"scheduled_at": "2030-01-01T10:00:00"},
    {"meeting_url": "javascript:alert(1)"},
    {"meeting_url": "ftp://localhost:8080/candidate"},
    {"meeting_url": "http://user:password@localhost:8080/candidate"},
    {"meeting_url": "http://localhost:0/candidate"},
    {"meeting_url": "http://localhost:8080/candidate with spaces"},
    {"meeting_url": "https://user:password@meet.example.com/room"},
    {"meeting_url": "https://meet.example.com/\nBCC:other@example.com"},
])
def test_invitation_input_rejections_are_atomic(client, db, ranked, change):
    job_id, ids, rows = ranked
    assert client.post(f"/api/v1/interviews/invitations/jobs/{job_id}", json=payload(rows, **change)).status_code == 422
    assert db.scalar(select(func.count()).select_from(InterviewInvitation)) == 0
    assert db.scalar(select(func.count()).select_from(Interview)) == 0


def test_missing_contact_and_stale_score_reject_entire_selection(client, db, ranked):
    job_id, ids, rows = ranked
    path = f"/api/v1/interviews/invitations/jobs/{job_id}"
    cv = db.get(ApplicationCV, UUID(rows[1]["cv_id"]))
    cv.screening_contact = {"email": None}
    db.commit()
    assert client.post(path, json=payload(rows)).status_code == 422
    assert db.scalar(select(func.count()).select_from(InterviewInvitation)) == 0
    cv.screening_contact = {"email": "morgan@example.com"}
    cv.screening_revision += 1
    db.commit()
    assert client.post(path, json=payload(rows)).status_code == 409
    assert db.scalar(select(func.count()).select_from(InterviewInvitation)) == 0


def test_changed_contact_or_job_cancels_before_delivery(client, db, ranked):
    job_id, ids, rows = ranked
    path = f"/api/v1/interviews/invitations/jobs/{job_id}"
    assert client.post(path, json=payload(rows)).status_code == 202
    cv = db.get(ApplicationCV, UUID(rows[0]["cv_id"]))
    cv.screening_contact = {"email": "different@example.com"}
    db.commit()
    mailer = FakeMailer()
    asyncio.run(drain(processor(db, mailer)))
    assert len(mailer.sent) == 1
    history = client.get(path).json()["invitations"]
    assert {row["status"] for row in history} == {"sent", "cancelled"}


def test_failed_delivery_has_bounded_manual_retry_and_uncertain_never_retries(client, db, ranked):
    job_id, ids, rows = ranked
    path = f"/api/v1/interviews/invitations/jobs/{job_id}"
    records = client.post(path, json=payload(rows)).json()
    asyncio.run(drain(processor(db, FakeMailer(MailError("Safe failure")))))
    for _ in range(2):
        for record in records:
            assert client.post(path + "/" + record["id"] + "/retry").status_code == 202
        asyncio.run(drain(processor(db, FakeMailer(MailError("Safe failure")))))
    assert client.post(path + "/" + records[0]["id"] + "/retry").status_code == 409
    row = db.get(InterviewInvitation, UUID(records[0]["id"]))
    row.status, row.attempts = "sending", 1
    db.commit()
    processor(db, FakeMailer()).recover()
    assert client.get(path).json()["invitations"]
    assert client.post(path + "/" + records[0]["id"] + "/retry").status_code == 409
    db.expire_all()
    assert db.get(InterviewInvitation, row.id).status == "uncertain"


def test_cancel_privacy_missing_smtp_and_job_cleanup(client, db, ranked, monkeypatch):
    job_id, ids, rows = ranked
    path = f"/api/v1/interviews/invitations/jobs/{job_id}"
    record = client.post(path, json=payload(rows[:1])).json()[0]
    assert client.post(path + "/" + record["id"] + "/cancel").status_code == 200
    mailer = FakeMailer()
    asyncio.run(drain(processor(db, mailer)))
    assert not mailer.sent
    login(client, "candidate")
    assert client.get(path).status_code == 403
    assert client.post(path, json=payload(rows)).status_code == 403
    login(client, "interviewer")
    monkeypatch.setenv("SMTP_HOST", "")
    get_settings.cache_clear()
    assert client.post(path, json=payload(rows[1:])).status_code == 503
    assert client.request("DELETE", "/api/v1/jobs/" + job_id, json={"base_version": 3}).status_code == 204
    assert db.scalar(select(func.count()).select_from(InterviewInvitation)) == 0


class SMTPStub:
    def __init__(self, *args, **kwargs):
        self.events = []
        self.closed = False
        self.fail_data = False

    def ehlo(self):
        self.events.append("ehlo")

    def starttls(self, context):
        self.events.append("tls")

    def login(self, username, password):
        self.events.append("login")

    def mail(self, sender):
        self.sender = sender
        return 250, b"ok"

    def rcpt(self, recipient):
        self.recipient = recipient
        return 250, b"ok"

    def data(self, content):
        if self.fail_data:
            raise OSError("PRIVATE SMTP DETAILS")
        self.content = content
        return 250, b"ok"

    def close(self):
        self.closed = True


def test_smtp_uses_tls_one_recipient_stable_id_and_private_errors(smtp_settings):
    smtp = SMTPStub()
    state = {"id": "test-id", "recipient": "candidate@example.com", "candidate_name": "Candidate",
             "job_title": "Engineer\nBCC:other@example.com", "scheduled_at": datetime.now(timezone.utc),
             "meeting_url": "https://meet.example.com/interview", "message": "Bring a portfolio"}
    Mailer(smtp_settings, lambda *args, **kwargs: smtp).send(state)
    assert smtp.events == ["ehlo", "tls", "ehlo"] and smtp.closed
    assert smtp.recipient == "candidate@example.com"
    assert b"Message-ID: <invitation-test-id@example.com>" in smtp.content
    assert b"\r\nBCC:" not in smtp.content.split(b"\r\n\r\n", 1)[0] and b"UTC" in smtp.content
    smtp.fail_data = True
    with pytest.raises(MailError) as error:
        Mailer(smtp_settings, lambda *args, **kwargs: smtp).send(state)
    assert error.value.uncertain and "PRIVATE" not in str(error.value)
    smtp.fail_data = False
    smtp.rcpt = lambda value: (550, b"PRIVATE REJECTION")
    with pytest.raises(MailError) as error:
        Mailer(smtp_settings, lambda *args, **kwargs: smtp).send(state)
    assert not error.value.uncertain and "PRIVATE" not in str(error.value)


def test_migration_matches_orm_and_blocks_loss_of_invitations(client, db, ranked):
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from app.db.base import Base
    job_id, ids, rows = ranked
    assert client.post(f"/api/v1/interviews/invitations/jobs/{job_id}", json=payload(rows[:1])).status_code == 202
    with db.get_bind().connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []
    with pytest.raises(RuntimeError, match="invitations exist"):
        command.downgrade(Config("alembic.ini"), "0015_semantic_screening")


def test_default_meeting_link_is_saved_and_used_in_delivery(client, db, ranked):
    job_id, ids, rows = ranked
    values = payload(rows)
    del values["meeting_url"]
    response = client.post(f"/api/v1/interviews/invitations/jobs/{job_id}", json=values)
    assert response.status_code == 202, response.text
    expected = "http://localhost:8080/interviews/"
    assert all(row["meeting_url"] == expected + row["interview_id"] for row in response.json())
    mailer = FakeMailer()
    asyncio.run(drain(processor(db, mailer)))
    assert len(mailer.sent) == len(rows)
    assert all(state["meeting_url"].startswith(expected) and "#invite=" in state["meeting_url"] for state in mailer.sent)


def test_inviting_creates_staggered_sessions_with_exact_cv_and_delivery_links(client, db, ranked):
    job_id, ids, rows = ranked
    response = client.post(f"/api/v1/interviews/invitations/jobs/{job_id}", json=payload(rows, interval_minutes=45))
    assert response.status_code == 202, response.text
    records = response.json()
    sessions = [db.get(Interview, UUID(row["interview_id"])) for row in records]
    assert len(set(row.id for row in sessions)) == len(rows)
    assert (sessions[1].scheduled_at - sessions[0].scheduled_at).total_seconds() == 2700
    for invitation, session in zip(records, sessions):
        assert str(session.cv_id) == invitation["cv_id"] and session.status == "scheduled"
        assert session.scheduled_at.isoformat() in invitation["scheduled_at"]
    history = client.get(f"/api/v1/interviews/invitations/jobs/{job_id}").json()
    assert {row["interview_id"] for row in history["invitations"]} == {row["interview_id"] for row in records}
    assert len(client.get("/api/v1/interviews/sessions").json()) == len(rows)


def link_scored_application(db, job_id, row):
    account = db.scalar(select(User).where(User.role == "candidate"))
    candidate = Candidate(job_id=UUID(job_id), user_id=account.id, full_name=account.full_name, email=account.email)
    db.add(candidate)
    db.flush()
    application = JobApplication(job_id=UUID(job_id), user_id=account.id, candidate_id=candidate.id, job_version=1, status="submitted")
    db.add(application)
    db.flush()
    db.get(ApplicationCV, UUID(row["cv_id"])).application_id = application.id
    db.commit()
    return candidate


@pytest.mark.parametrize("legacy", [False, True])
def test_explicit_application_identity_is_used_and_existing_appointment_reused(client, db, ranked, legacy):
    job_id, ids, rows = ranked
    candidate = link_scored_application(db, job_id, rows[0])
    refreshed = client.get(f"/api/v1/cv-workspace/screening/jobs/{job_id}/ranking").json()["candidates"]
    assert next(row for row in refreshed if row["id"] == rows[0]["id"])["candidate_id"] == str(candidate.id)
    if legacy:
        candidate.user_id = None
        db.commit()
    values = payload(rows[:1])
    response = client.post("/api/v1/interviews/sessions/bulk", json={
        "job_id": job_id, "candidate_ids": [str(candidate.id)], "scheduled_at": values["scheduled_at"],
    })
    assert response.status_code == 201, response.text
    identifier = response.json()[0]["id"]
    result = client.post(f"/api/v1/interviews/invitations/jobs/{job_id}", json=values)
    assert result.status_code == 202, result.text
    assert result.json()[0]["interview_id"] == identifier
    assert db.scalar(select(func.count()).select_from(Interview)) == 1
    login(client, "candidate")
    sessions = client.get("/api/v1/interviews/sessions").json()
    assert len(sessions) == 1 and sessions[0]["id"] == identifier
    assert client.post(f"/api/v1/interviews/sessions/{identifier}/join").status_code == 200


def test_same_time_in_progress_appointment_rejects_entire_invitation_batch(client, db, ranked):
    job_id, ids, rows = ranked
    candidate = link_scored_application(db, job_id, rows[1])
    values = payload(rows)
    earlier = datetime.fromisoformat(values["scheduled_at"]) + timedelta(minutes=30)
    assert client.post("/api/v1/interviews/sessions/bulk", json={
        "job_id": job_id, "candidate_ids": [str(candidate.id)], "scheduled_at": earlier.isoformat(),
    }).status_code == 201
    db.scalar(select(Interview).where(Interview.candidate_id == candidate.id)).status = "in_progress"
    db.commit()
    result = client.post(f"/api/v1/interviews/invitations/jobs/{job_id}", json=values)
    assert result.status_code == 409, result.text
    assert db.scalar(select(func.count()).select_from(Interview)) == 1
    assert db.scalar(select(func.count()).select_from(InterviewInvitation)) == 0
    assert db.scalar(select(func.count()).select_from(Candidate)) == 1


def test_imported_cv_email_does_not_grant_an_existing_account_session_access(client, db, ranked):
    job_id, ids, rows = ranked
    cv = db.get(ApplicationCV, UUID(rows[0]["cv_id"]))
    cv.screening_contact = {"email": "candidate@example.com", "name": "Separate imported candidate"}
    db.commit()
    result = client.post(f"/api/v1/interviews/invitations/jobs/{job_id}", json=payload(rows[:1]))
    assert result.status_code == 202, result.text
    identifier = result.json()[0]["interview_id"]
    session = db.get(Interview, UUID(identifier))
    assert session.candidate_user_id is None and db.get(Candidate, session.candidate_id).user_id is None
    login(client, "candidate")
    assert client.get("/api/v1/interviews/sessions").json() == []
    assert client.get(f"/api/v1/interviews/sessions/{identifier}").status_code == 404


def test_retry_and_email_cancellation_keep_the_session_and_changed_session_blocks_delivery(client, db, ranked):
    job_id, ids, rows = ranked
    path = f"/api/v1/interviews/invitations/jobs/{job_id}"
    values = payload(rows[:1])
    record = client.post(path, json=values).json()[0]
    identifier = UUID(record["interview_id"])
    asyncio.run(drain(processor(db, FakeMailer(MailError("Safe failure")))))
    assert client.post(path + '/' + record["id"] + '/retry').status_code == 202
    assert db.scalar(select(func.count()).select_from(Interview)) == 1
    assert client.post(path + '/' + record["id"] + '/cancel').status_code == 200
    assert db.get(Interview, identifier).status == "scheduled"
    result = client.post(path, json=values)
    assert result.status_code == 202 and result.json()[0]["interview_id"] == str(identifier)
    db.expire_all()
    session = db.get(Interview, identifier)
    session.scheduled_at += timedelta(minutes=15)
    db.commit()
    mailer = FakeMailer()
    asyncio.run(drain(processor(db, mailer)))
    assert not mailer.sent
    db.expire_all()
    assert db.get(InterviewInvitation, UUID(record["id"])).status == "cancelled"
    assert db.scalar(select(func.count()).select_from(Interview)) == 1


def test_deleting_a_session_cascades_its_pending_invitation(client, db, ranked):
    job_id, ids, rows = ranked
    path = f"/api/v1/interviews/invitations/jobs/{job_id}"
    record = client.post(path, json=payload(rows[:1])).json()[0]
    db.execute(delete(Interview).where(Interview.id == UUID(record["interview_id"])))
    db.commit()
    mailer = FakeMailer()
    asyncio.run(drain(processor(db, mailer)))
    assert not mailer.sent
    db.expire_all()
    row = db.get(InterviewInvitation, UUID(record["id"]))
    assert row is None


def test_mismatched_application_account_cannot_change_session_access(client, db, ranked):
    job_id, ids, rows = ranked
    candidate = link_scored_application(db, job_id, rows[0])
    candidate.user_id = db.scalar(select(User.id).where(User.role == "interviewer"))
    db.commit()
    result = client.post(f"/api/v1/interviews/invitations/jobs/{job_id}", json=payload(rows[:1]))
    assert result.status_code == 409, result.text
    assert db.scalar(select(func.count()).select_from(Interview)) == 0
    assert db.scalar(select(func.count()).select_from(InterviewInvitation)) == 0


def test_repeat_round_creates_distinct_session_and_email_for_same_candidate_job(client, db, ranked):
    job_id, ids, rows = ranked
    path = f"/api/v1/interviews/invitations/jobs/{job_id}"
    values = payload(rows[:1])
    first = client.post(path, json=values)
    assert first.status_code == 202, first.text
    later = {**values, "scheduled_at": (datetime.fromisoformat(values["scheduled_at"]) + timedelta(days=1)).isoformat()}
    second = client.post(path, json=later)
    assert second.status_code == 202, second.text
    assert first.json()[0]["id"] != second.json()[0]["id"]
    assert first.json()[0]["interview_id"] != second.json()[0]["interview_id"]
    sessions = db.scalars(select(Interview)).all()
    assert len(sessions) == 2 and len({row.candidate_id for row in sessions}) == 1
    assert client.get(path).json()["reserved_cv_ids"] == []
    assert client.post(path, json=later).status_code == 409
    mailer = FakeMailer()
    asyncio.run(drain(processor(db, mailer)))
    assert len(mailer.sent) == 2 and len({row["scheduled_at"] for row in mailer.sent}) == 2


def test_session_delete_cascades_audio_review_analysis_and_mail_only_for_that_round(client, db, ranked):
    from uuid import uuid4
    from app.modules.interviews.models import InterviewAudioChunk, InterviewIdentityReference
    from app.modules.analysis_reports.analysis.models import TranscriptReview, InterviewAnalysis
    from app.modules.jobs.models import Job
    job_id, ids, rows = ranked
    candidate = link_scored_application(db, job_id, rows[0])
    path = f"/api/v1/interviews/invitations/jobs/{job_id}"
    values = payload(rows[:1])
    first = client.post(path, json=values).json()[0]
    later = {**values, "scheduled_at": (datetime.fromisoformat(values['scheduled_at']) + timedelta(days=1)).isoformat()}
    second = client.post(path, json=later).json()[0]
    for record in [first, second]:
        identifier = UUID(record['interview_id'])
        db.add(InterviewAudioChunk(interview_id=identifier, client_id=uuid4(), speaker='candidate', offset_ms=0, duration_ms=1000, status='ready', audio=b'fictional-audio', result=[{'text':'Fictional answer', 'start_ms':0, 'end_ms':1000}]))
        db.add(TranscriptReview(interview_id=identifier, transcript_hash='fictional', segments=[]))
        db.add(InterviewAnalysis(interview_id=identifier, kind='qa', provider='ollama', model='fictional', max_attempts=1, timeout_seconds=120, source_hash='fictional', source={}, result={'summary':'Fictional result'}))
    db.add(InterviewIdentityReference(candidate_id=candidate.id, user_id=candidate.user_id, encrypted_descriptor=b'fictional-reference', consented_at=datetime.now(timezone.utc), expires_at=datetime.now(timezone.utc)+timedelta(days=30)))
    db.commit()
    assert client.delete('/api/v1/interviews/sessions/' + first['interview_id']).status_code == 204
    db.expire_all()
    assert db.get(Interview, UUID(second['interview_id']))
    for model in [InterviewAudioChunk, TranscriptReview, InterviewAnalysis, InterviewInvitation, InterviewIdentityReference]:
        assert db.scalar(select(func.count()).select_from(model)) == 1
    assert client.delete('/api/v1/interviews/sessions/' + second['interview_id']).status_code == 204
    db.expire_all()
    for model in [Interview, InterviewAudioChunk, TranscriptReview, InterviewAnalysis, InterviewInvitation, InterviewIdentityReference]:
        assert db.scalar(select(func.count()).select_from(model)) == 0
    assert db.get(Candidate, candidate.id) and db.get(Job, UUID(job_id)) and db.get(ApplicationCV, UUID(rows[0]['cv_id']))
