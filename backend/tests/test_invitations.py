import asyncio
import smtplib
from datetime import datetime, timedelta, timezone
from uuid import UUID
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker
from app.core.config import Settings, get_settings
from app.integrations.mail import Mailer, MailError, invitation_message
from app.modules.applications.models import ApplicationCV
from app.modules.invitations.models import InterviewInvitation
from app.modules.invitations.worker import InvitationWorker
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
    prefix = f"/api/v1/screening/jobs/{job_id}"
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


class FakeMailer:
    def __init__(self, error=None):
        self.sent, self.error = [], error

    def send(self, state):
        if self.error:
            raise self.error
        self.sent.append(state)


def processor(db, mailer):
    return InvitationWorker(sessionmaker(bind=db.get_bind(), expire_on_commit=False), mailer)


@pytest.mark.parametrize("meeting_url", ["http://localhost:8080/candidate", "https://meet.example.com/interview"])
def test_selected_invitations_persist_send_individually_and_prevent_duplicates(client, db, ranked, meeting_url):
    job_id, ids, rows = ranked
    path = f"/api/v1/invitations/jobs/{job_id}"
    response = client.post(path, json=payload(rows, meeting_url=meeting_url))
    assert response.status_code == 202, response.text
    assert all(row["status"] == "queued" and row["meeting_url"] == meeting_url for row in response.json())
    assert client.post(path, json=payload(rows)).status_code == 409
    assert client.get(path).json()["total"] == 2
    login(client, "candidate")
    mailer = FakeMailer()
    asyncio.run(drain(processor(db, mailer)))
    assert len(mailer.sent) == 2 and len({row["recipient"] for row in mailer.sent}) == 2
    assert all(row["meeting_url"] == meeting_url for row in mailer.sent)
    login(client, "interviewer")
    history = client.get(path).json()
    assert all(row["status"] == "sent" and row["sent_at"] and row["meeting_url"] == meeting_url for row in history["invitations"])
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
    assert client.post(f"/api/v1/invitations/jobs/{job_id}", json=payload(rows, **change)).status_code == 422
    assert db.scalar(select(func.count()).select_from(InterviewInvitation)) == 0


def test_missing_contact_and_stale_score_reject_entire_selection(client, db, ranked):
    job_id, ids, rows = ranked
    path = f"/api/v1/invitations/jobs/{job_id}"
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
    path = f"/api/v1/invitations/jobs/{job_id}"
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
    path = f"/api/v1/invitations/jobs/{job_id}"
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
    path = f"/api/v1/invitations/jobs/{job_id}"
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
    assert client.post(f"/api/v1/invitations/jobs/{job_id}", json=payload(rows[:1])).status_code == 202
    with db.get_bind().connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []
    with pytest.raises(RuntimeError, match="invitations exist"):
        command.downgrade(Config("alembic.ini"), "0015_semantic_screening")
