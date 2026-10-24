from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4
import pytest
from sqlalchemy import select
from app.shared.auth.models import User
from app.modules.candidates.models import Candidate
from app.shared.auth.security import hash_password
from app.modules.interviews.models import Interview
from test_foundation import make_job
from test_auth import login


def session_setup(client, db):
    job = make_job(client)
    account = db.scalar(select(User).where(User.role == "candidate"))
    record = Candidate(job_id=UUID(job["id"]), user_id=account.id, full_name=account.full_name, email=account.email)
    db.add(record)
    db.commit()
    candidate = {"id": str(record.id)}
    response = client.post("/api/v1/interviews/sessions", json={"job_id": job["id"], "candidate_id": candidate["id"], "scheduled_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()})
    assert response.status_code == 201, response.text
    return response.json()


def test_both_participants_join_start_end_and_reopen(client, db):
    value = session_setup(client, db)
    path = "/api/v1/interviews/sessions/" + value["id"]
    assert client.post(path + "/start").status_code == 409
    host = client.post(path + "/join").json()
    assert host["interviewer_joined_at"]
    login(client, "candidate")
    assert len(client.get("/api/v1/interviews/sessions").json()) == 1
    assert client.post(path + "/start").status_code == 403
    assert client.post(path + "/end").status_code == 403
    assert client.post(path + "/join").json()["candidate_joined_at"]
    assert "score" not in client.get(path).text
    login(client)
    started = client.post(path + "/start").json()
    assert started["status"] == "in_progress" and started["started_at"]
    assert client.post(path + "/start").json()["started_at"] == started["started_at"]
    ended = client.post(path + "/end").json()
    assert ended["status"] == "completed" and ended["ended_at"]
    assert client.post(path + "/end").json()["ended_at"] == ended["ended_at"]
    assert client.post(path + "/join").status_code == 409
    assert client.post(path + "/start").status_code == 409
    login(client, "candidate")
    assert client.get(path).json()["status"] == "completed"


def test_session_is_private_to_explicit_participants(client, db):
    value = session_setup(client, db)
    path = "/api/v1/interviews/sessions/" + value["id"]
    db.add(User(email="other@example.com", full_name="Other", role="interviewer", password_hash=hash_password("sample-password-123")))
    db.commit()
    login(client, email="other@example.com")
    assert client.get("/api/v1/interviews/sessions").json() == []
    assert client.get(path).status_code == 404
    assert client.get(path + "/identity").status_code == 404
    assert client.get(path + "/transcript").status_code == 404
    assert client.post(path + "/join").status_code == 404
    assert client.get("/api/v1/interviews/" + value["id"]).status_code == 404
    login(client, "candidate")
    assert client.post(path + "/join", headers={"X-Requested-With": ""}).status_code == 403
    assert client.post("/api/v1/interviews/sessions", json={}).status_code == 422
    client.cookies.clear()
    assert client.get(path).status_code == 401


@pytest.mark.parametrize("time", ["2000-01-01T00:00:00Z", "2030-01-01T00:00:00"])
def test_session_time_validation(client, db, time):
    value = session_setup(client, db)
    response = client.post("/api/v1/interviews/sessions", json={"job_id": value["job_id"], "candidate_id": value["candidate_id"], "scheduled_at": time})
    assert response.status_code == 422


def test_session_schema_and_linked_deletion(client, db):
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from app.db.base import Base
    value = session_setup(client, db)
    with db.get_bind().connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []
    assert client.request("DELETE", "/api/v1/jobs/" + value["job_id"], json={"base_version": 1}).status_code == 204
    db.expire_all()
    assert db.get(Interview, UUID(value["id"])) is None


def test_linking_candidate_account_after_scheduling_does_not_use_email_matching(client, db):
    from app.modules.candidates.models import Candidate
    value = session_setup(client, db)
    record = db.get(Interview, UUID(value["id"]))
    candidate = db.get(Candidate, UUID(value["candidate_id"]))
    account_id = candidate.user_id
    record.candidate_user_id, candidate.user_id = None, None
    db.commit()
    login(client, "candidate")
    path = "/api/v1/interviews/sessions/" + value["id"]
    assert client.get(path).status_code == 404
    assert client.get("/api/v1/interviews/sessions").json() == []
    candidate.user_id = account_id
    db.commit()
    assert client.get(path).json()["candidate_account_linked"]
    assert len(client.get("/api/v1/interviews/sessions").json()) == 1
    assert client.post(path + "/join").status_code == 200
    db.expire_all()
    assert db.get(Interview, UUID(value["id"])).candidate_user_id == account_id


def test_scheduling_rejects_another_candidates_application_cv(client, db):
    from app.shared.applications.models import ApplicationCV, JobApplication
    from app.modules.candidates.models import Candidate
    from app.shared.auth.models import User
    value = session_setup(client, db)
    guest = db.scalar(select(User).where(User.role == "candidate"))
    other = Candidate(job_id=UUID(value["job_id"]), full_name="Different candidate", email="different@example.com")
    db.add(other); db.flush()
    application = JobApplication(job_id=other.job_id, user_id=guest.id, candidate_id=other.id, job_version=1)
    db.add(application); db.flush()
    cv = ApplicationCV(job_id=other.job_id, application_id=application.id, filename="different.pdf", size_bytes=1)
    db.add(cv); db.commit()
    payload = {"job_id": value["job_id"], "candidate_id": value["candidate_id"], "cv_id": str(cv.id),
               "scheduled_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()}
    assert client.post("/api/v1/interviews/sessions", json=payload).status_code == 422
    cv.application_id = None
    db.commit()
    assert client.post("/api/v1/interviews/sessions", json=payload).json()["cv_id"] == str(cv.id)


def test_candidate_selection_automatically_links_application_cv(client, db):
    from app.shared.applications.models import ApplicationCV, JobApplication
    from app.modules.candidates.models import Candidate
    value = session_setup(client, db)
    candidate = db.get(Candidate, UUID(value["candidate_id"]))
    application = JobApplication(job_id=candidate.job_id, candidate_id=candidate.id, user_id=candidate.user_id, job_version=1)
    db.add(application); db.flush()
    cv = ApplicationCV(job_id=candidate.job_id, application_id=application.id, filename="linked.pdf", size_bytes=1)
    db.add(cv); db.commit()
    endpoint = "/api/v1/interviews/sessions/candidate-cv/" + str(candidate.id)
    assert client.get(endpoint).json() == {"cv_id": str(cv.id), "filename": "linked.pdf"}
    payload = {"job_id": str(candidate.job_id), "candidate_id": str(candidate.id),
               "scheduled_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()}
    assert client.post("/api/v1/interviews/sessions", json=payload).json()["cv_id"] == str(cv.id)
    login(client, "candidate")
    assert client.get(endpoint).status_code == 403


def test_imported_cv_lookup_uses_unique_reviewed_contact_without_linking_accounts(client, db):
    from app.shared.applications.models import ApplicationCV
    from app.modules.candidates.models import Candidate
    value = session_setup(client, db)
    candidate = db.get(Candidate, UUID(value["candidate_id"]))
    candidate.user_id = None
    record = db.get(Interview, UUID(value["id"]))
    record.candidate_user_id = None
    cv = ApplicationCV(job_id=candidate.job_id, filename="reviewed.pdf", size_bytes=1, screening_contact={"email": candidate.email.upper()})
    db.add(cv); db.commit()
    endpoint = "/api/v1/interviews/sessions/candidate-cv/" + str(candidate.id)
    assert client.get(endpoint).json()["cv_id"] == str(cv.id)
    db.add(ApplicationCV(job_id=candidate.job_id, filename="ambiguous.pdf", size_bytes=1, screening_contact={"email": candidate.email}))
    db.commit()
    assert client.get(endpoint).json()["cv_id"] is None
    assert client.get("/api/v1/interviews/sessions/" + value["id"]).json()["candidate_account_linked"] is False
    db.add(User(email="unrelated@example.com", full_name="Unrelated", role="interviewer", password_hash=hash_password("sample-password-123")))
    db.commit()
    login(client, email="unrelated@example.com")
    assert client.get(endpoint).status_code == 404


def test_multiple_sessions_for_same_candidate_job_allow_separate_times(client, db):
    value = session_setup(client, db)
    time = datetime.fromisoformat(value["scheduled_at"]).replace(tzinfo=timezone.utc) + timedelta(days=1)
    payload = {"job_id": value["job_id"], "candidate_id": value["candidate_id"], "scheduled_at": time.isoformat()}
    second = client.post("/api/v1/interviews/sessions", json=payload)
    assert second.status_code == 201, second.text
    assert second.json()["id"] != value["id"]
    assert client.post("/api/v1/interviews/sessions", json=payload).status_code == 409
    assert len(db.scalars(select(Interview)).all()) == 2


def test_only_owning_interviewer_can_delete_a_session(client, db):
    value = session_setup(client, db)
    path = '/api/v1/interviews/sessions/' + value['id']
    login(client, 'candidate')
    assert client.delete(path).status_code == 403
    other = User(email='other-delete@example.com', role='interviewer', full_name='Other owner', password_hash=hash_password('sample-password-123'))
    db.add(other)
    db.commit()
    login(client, email=other.email)
    assert client.delete(path).status_code == 404
    assert db.get(Interview, UUID(value['id']))
    login(client)
    assert client.delete(path).status_code == 204
    assert client.get(path).status_code == 404
    assert client.delete(path).status_code == 404


def test_deleting_session_revokes_signal_tickets_and_closes_its_connections(client, db):
    from app.modules.interviews.room.signaling import rooms, signal_tickets
    from uuid import uuid4
    value = session_setup(client, db)
    identifier = UUID(value['id'])
    unrelated = uuid4()
    closed = []
    class Socket:
        async def close(self, code, reason=''):
            closed.append((code, reason))
    rooms[identifier] = {'interviewer': Socket(), 'candidate': Socket()}
    signal_tickets['deleted-ticket'] = {'session_id': identifier}
    signal_tickets['keep-ticket'] = {'session_id': unrelated}
    try:
        assert client.delete('/api/v1/interviews/sessions/' + value['id']).status_code == 204
        assert identifier not in rooms and 'deleted-ticket' not in signal_tickets
        assert 'keep-ticket' in signal_tickets
        assert closed == [(1008, 'Interview session deleted'), (1008, 'Interview session deleted')]
    finally:
        rooms.pop(identifier, None)
        signal_tickets.pop('deleted-ticket', None)
        signal_tickets.pop('keep-ticket', None)


def test_batch_delete_validates_all_sessions_and_owner_before_deleting(client, db):
    value = session_setup(client, db)
    payload = {"job_id": str(value["job_id"]), "session_ids": [value["id"], str(uuid4())]}
    path = "/api/v1/interviews/sessions/bulk"
    assert client.request("DELETE", path, json=payload).status_code == 404
    assert db.get(Interview, UUID(value["id"]))
    payload["session_ids"] = [value["id"]] * 2
    assert client.request("DELETE", path, json=payload).status_code == 422
    payload["session_ids"] = [value["id"]]
    payload["job_id"] = str(uuid4())
    assert client.request("DELETE", path, json=payload).status_code == 404
    payload["job_id"] = str(value["job_id"])
    login(client, "candidate")
    assert client.request("DELETE", path, json=payload).status_code == 403
    other = User(email='batch-other@example.com', role='interviewer', full_name='Other', password_hash=hash_password('sample-password-123'))
    db.add(other); db.commit()
    login(client, email=other.email)
    assert client.request("DELETE", path, json=payload).status_code == 404
    assert db.get(Interview, UUID(value["id"]))


def test_batch_delete_disconnects_all_selected_rooms(client, db):
    from app.modules.interviews.room.signaling import rooms, signal_tickets
    value = session_setup(client, db)
    first = db.get(Interview, UUID(value['id']))
    second = Interview(job_id=first.job_id, candidate_id=first.candidate_id, scheduled_at=first.scheduled_at + timedelta(days=1))
    db.add(second); db.commit()
    selected = [first.id, second.id]
    closed = []
    class Socket:
        async def close(self, code, reason=''):
            closed.append(code)
    for identifier in selected:
        rooms[identifier] = {'interviewer': Socket()}
        signal_tickets[str(identifier)] = {'session_id': identifier}
    try:
        response = client.request('DELETE', '/api/v1/interviews/sessions/bulk', json={'job_id': str(first.job_id), 'session_ids': [str(identifier) for identifier in selected]})
        assert response.status_code == 204, response.text
        assert closed == [1008, 1008]
        assert all(identifier not in rooms and str(identifier) not in signal_tickets for identifier in selected)
    finally:
        for identifier in selected:
            rooms.pop(identifier, None)
            signal_tickets.pop(str(identifier), None)


def test_select_all_schedules_more_than_fifty_and_uses_the_same_preview_limit(client, db):
    from pydantic import ValidationError
    from app.modules.interviews.schedule.invitations.schemas import InvitationRequest
    job = make_job(client)
    candidates = [Candidate(job_id=UUID(job["id"]), full_name=f"Fictional applicant {index}",
        email=f"applicant{index}@example.com") for index in range(51)]
    db.add_all(candidates)
    db.commit()
    start = datetime(2030, 1, 1, 10, tzinfo=timezone.utc).isoformat()
    preview = client.post('/api/v1/office-calendar/preview', json={"scheduled_at": start, "count": 51})
    assert preview.status_code == 200, preview.text
    assert len(preview.json()["appointments"]) == 51
    payload = {"job_id": job["id"], "candidate_ids": [str(row.id) for row in candidates], "scheduled_at": start}
    response = client.post('/api/v1/interviews/sessions/bulk', json=payload)
    assert response.status_code == 201, response.text
    assert len(response.json()) == 51
    assert len({row["candidate_id"] for row in response.json()}) == 51
    assert datetime.fromisoformat(response.json()[-1]["scheduled_at"]).replace(tzinfo=timezone.utc) == datetime.fromisoformat(preview.json()["appointments"][-1]["start"])
    invitation = {"score_ids": payload["candidate_ids"], "scheduled_at": start, "contacts_reviewed": True}
    assert len(InvitationRequest(**invitation).score_ids) == 51
    invitation["score_ids"] = [uuid4() for _ in range(501)]
    with pytest.raises(ValidationError):
        InvitationRequest(**invitation)
    assert client.post('/api/v1/office-calendar/preview', json={"scheduled_at": start, "count": 501}).status_code == 422
    payload["candidate_ids"] = [str(value) for value in invitation["score_ids"]]
    assert client.post('/api/v1/interviews/sessions/bulk', json=payload).status_code == 422
