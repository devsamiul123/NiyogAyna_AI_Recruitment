from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.main import app
from app.db.session import get_db


def make_job(client, title="Frontend developer"):
    response = client.post("/api/v1/jobs", json={"title": title, "description": "Build accessible interfaces"})
    assert response.status_code == 201
    return response.json()


def make_candidate(client, job_id):
    from app.modules.candidates.models import Candidate
    database = app.dependency_overrides[get_db]()
    db = next(database)
    try:
        record = Candidate(job_id=UUID(job_id), full_name="Sample Candidate", email="sample@example.com")
        db.add(record)
        db.commit()
        return {"id": str(record.id)}
    finally:
        database.close()



def test_create_read_and_persist(client):
    job = make_job(client)
    candidate = make_candidate(client, job["id"])
    response = client.post("/api/v1/interviews", json={"job_id": job["id"], "candidate_id": candidate["id"], "scheduled_at": "2026-10-10T10:00:00+06:00"})
    assert response.status_code == 201
    interview = response.json()
    with TestClient(app) as restarted_client:
        restarted_client.cookies.update(client.cookies)
        for resource, record in [("jobs", job), ("candidates", candidate), ("interviews", interview)]:
            assert restarted_client.get(f"/api/v1/{resource}/{record['id']}").json()["id"] == record["id"]
            assert len(restarted_client.get(f"/api/v1/{resource}").json()) == 1


@pytest.mark.parametrize("payload", [{"title": " ", "description": "Role"}, {"title": "Role", "description": " "}, {"title": "Role", "description": "Details", "score": 90}])
def test_invalid_job_input(client, payload):
    response = client.post("/api/v1/jobs", json=payload)
    assert response.status_code == 422
    assert all(set(error) == {"field", "message"} for error in response.json()["detail"])


def test_manual_candidate_creation_is_removed(client):
    payload = {"job_id": str(uuid4()), "full_name": "Sample Candidate", "email": "sample@example.com"}
    assert client.post("/api/v1/candidates", json=payload).status_code == 405
    payload["email"] = "invalid"
    assert client.post("/api/v1/candidates", json=payload).status_code == 405


def test_interview_rejects_other_job_and_naive_time(client):
    first = make_job(client)
    second = make_job(client, "Backend developer")
    candidate = make_candidate(client, first["id"])
    payload = {"job_id": second["id"], "candidate_id": candidate["id"], "scheduled_at": "2026-10-10T10:00:00Z"}
    assert client.post("/api/v1/interviews", json=payload).status_code == 422
    payload.update(job_id=first["id"], scheduled_at="2026-10-10T10:00:00")
    assert client.post("/api/v1/interviews", json=payload).status_code == 422


def test_filters_pagination_and_missing_record(client):
    first = make_job(client)
    second = make_job(client, "Backend developer")
    make_candidate(client, first["id"])
    assert client.get(f"/api/v1/candidates?job_id={second['id']}").json() == []
    assert len(client.get("/api/v1/jobs?limit=1").json()) == 1
    assert len(client.get("/api/v1/jobs?offset=1&limit=1").json()) == 1
    assert client.get("/api/v1/jobs?limit=101").status_code == 422
    assert client.get(f"/api/v1/jobs/{uuid4()}").status_code == 404


def test_health_and_safe_database_failure(client):
    assert client.get("/health/live").json() == {"status": "ok"}
    assert client.get("/health/ready").json() == {"status": "ready"}

    def unavailable_database():
        raise OperationalError("SELECT private_data", {"password": "secret"}, Exception("database failure"))

    original = app.dependency_overrides[get_db]
    app.dependency_overrides[get_db] = unavailable_database
    try:
        response = client.get("/health/ready")
        assert response.status_code == 503
        assert response.json() == {"detail": "Database temporarily unavailable"}
    finally:
        app.dependency_overrides[get_db] = original
