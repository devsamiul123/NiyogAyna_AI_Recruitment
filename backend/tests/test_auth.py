from datetime import datetime, timedelta, timezone
from copy import copy
from uuid import uuid4
import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker
from app.main import app
from app.api.router import interviewer_router as hiring_router
from app.db.session import get_db
from app.shared.auth import create_admin
from app.shared.auth.dependencies import COOKIE_NAME
from app.shared.auth.models import AuthSession, User
from app.shared.auth.schemas import UserCreate
from app.shared.auth.security import hash_password, hash_token, verify_password
from test_foundation import make_candidate, make_job

def login(client, account_role="interviewer", **payload):
    return client.post("/api/v1/auth/login", json={"email": f"{account_role}@example.com", "password": "sample-password-123", **payload})

def test_login_restore_logout_and_replay(anonymous_client, db):
    client = anonymous_client
    assert client.get("/api/v1/auth/me").status_code == 401
    response = login(client, email=" INTERVIEWER@EXAMPLE.COM ")
    assert response.status_code == 200
    assert set(response.json()) == {"id", "email", "full_name", "role"}
    assert response.json()["role"] == "interviewer"
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie and "Path=/api" in cookie and "Max-Age=28800" in cookie
    token = client.cookies.get(COOKIE_NAME)
    session = db.get(AuthSession, hash_token(token))
    assert session and session.token_hash != token
    with TestClient(app) as restarted:
        restarted.cookies.update(client.cookies)
        assert restarted.get("/api/v1/auth/me").json() == response.json()
    assert client.get("/api/v1/auth/me").headers["cache-control"] == "no-store"
    assert client.post("/api/v1/auth/logout").status_code == 204
    assert client.cookies.get(COOKIE_NAME) is None
    with TestClient(app) as replay:
        replay.cookies.set(COOKIE_NAME, token, path="/api")
        assert replay.get("/api/v1/jobs").status_code == 401
    assert client.post("/api/v1/auth/logout").status_code == 204

@pytest.mark.parametrize("payload", [{"password": "wrong"}, {"email": "missing@example.com"}])
def test_invalid_credentials_are_generic(anonymous_client, db, payload):
    response = login(anonymous_client, **payload)
    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid email or password"}
    assert COOKIE_NAME not in response.cookies
    assert db.scalar(select(func.count()).select_from(AuthSession)) == 0

@pytest.mark.parametrize("payload", [{"role": "interviewer"}, {"password": "x" * 129}, {"email": "invalid"}, {"password": ""}])
def test_login_validation(anonymous_client, payload):
    response = login(anonymous_client, **payload)
    assert response.status_code == 422
    assert "sample-password-123" not in response.text

def test_reserved_dummy_login_exception_does_not_allow_public_registration(anonymous_client):
    username = "dummy-" + "a" * 32 + "-0@example.invalid"
    assert login(anonymous_client, email=username).status_code == 401
    assert login(anonymous_client, email="someone@example.invalid").status_code == 422
    response = anonymous_client.post("/api/v1/auth/register", json={
        "email": username, "password": "sample-password-123", "full_name": "Dummy Applicant",
    })
    assert response.status_code == 422

@pytest.mark.parametrize("resource", ["jobs", "candidates", "interviews"])
def test_anonymous_cannot_read_or_create(anonymous_client, resource):
    assert anonymous_client.get(f"/api/v1/{resource}").status_code == 401
    assert anonymous_client.get(f"/api/v1/{resource}/{uuid4()}").status_code == 401
    assert anonymous_client.post(f"/api/v1/{resource}", json={}).status_code == (405 if resource == "candidates" else 401)

def test_candidate_cannot_access_hiring_data(client):
    job = make_job(client)
    candidate = make_candidate(client, job["id"])
    response = client.post("/api/v1/interviews", json={"job_id": job["id"], "candidate_id": candidate["id"], "scheduled_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()})
    assert response.status_code == 201
    interview = response.json()
    assert login(client, "candidate").json()["role"] == "candidate"
    assert client.get("/api/v1/auth/me").json()["email"] == "candidate@example.com"
    for resource, record in [("jobs", job), ("candidates", candidate), ("interviews", interview)]:
        for path in [f"/api/v1/{resource}", f"/api/v1/{resource}/{record['id']}"]:
            response = client.get(path)
            assert response.status_code == 403
            assert response.json() == {"detail": "Interviewer access required"}
        assert client.post(f"/api/v1/{resource}", json={}).status_code == (405 if resource == "candidates" else 403)

def test_sensitive_routes_inherit_interviewer_policy(client):
    protected = copy(hiring_router)
    protected.routes = list(hiring_router.routes)
    resources = ["scores", "rankings", "reports", "assessments"]
    for resource in resources:
        protected.add_api_route(f"/{resource}", lambda: {"private": True}, methods=["GET"])
    test_app = FastAPI()
    test_app.include_router(protected, prefix="/api/v1")
    test_app.dependency_overrides[get_db] = app.dependency_overrides[get_db]
    with TestClient(test_app) as boundary:
        for resource in resources:
            assert boundary.get(f"/api/v1/{resource}").status_code == 401
        boundary.cookies.update(client.cookies)
        for resource in resources:
            assert boundary.get(f"/api/v1/{resource}").json() == {"private": True}
        login(client, "candidate")
        boundary.cookies.clear()
        boundary.cookies.update(client.cookies)
        for resource in resources:
            assert boundary.get(f"/api/v1/{resource}", headers={"X-Role": "interviewer"}).status_code == 403

def test_expired_tampered_and_rotated_sessions(client, db):
    old_token = client.cookies.get(COOKIE_NAME)
    assert login(client).status_code == 200
    token = client.cookies.get(COOKIE_NAME)
    assert old_token != token and db.get(AuthSession, hash_token(old_token)) is None
    with TestClient(app) as replay:
        replay.cookies.set(COOKIE_NAME, old_token, path="/api")
        assert replay.get("/api/v1/auth/me").status_code == 401
        replay.cookies.set(COOKIE_NAME, "tampered", path="/api")
        assert replay.get("/api/v1/auth/me").status_code == 401
    session = db.get(AuthSession, hash_token(token))
    session.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db.commit()
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/jobs").status_code == 401
    assert login(client).status_code == 200
    assert db.get(AuthSession, hash_token(token)) is None

def test_csrf_guard_does_not_change_session(client):
    with TestClient(app) as cross_site:
        cross_site.cookies.update(client.cookies)
        assert cross_site.post("/api/v1/auth/logout").status_code == 403
        assert cross_site.post("/api/v1/jobs", json={"title": "Role", "description": "Details"}).status_code == 403
        assert login(cross_site).status_code == 403
    assert client.post("/api/v1/auth/logout", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert client.get("/api/v1/auth/me").status_code == 200

def test_secure_cookie_configuration(anonymous_client, monkeypatch):
    from app.core.config import get_settings
    monkeypatch.setenv("SESSION_COOKIE_SECURE", "true")
    get_settings.cache_clear()
    response = login(anonymous_client)
    assert "Secure" in response.headers["set-cookie"]
    assert "Secure" in anonymous_client.post("/api/v1/auth/logout").headers["set-cookie"]

def test_password_hashing_and_account_validation():
    first = hash_password(" password with spaces ")
    second = hash_password(" password with spaces ")
    assert first != second and verify_password(" password with spaces ", first)
    assert not verify_password("password with spaces", first)
    assert not verify_password("anything", "invalid")
    for values in [{"password": "short"}, {"role": "owner"}, {"full_name": " "}]:
        with pytest.raises(ValueError):
            UserCreate(**({"email": "sample@example.com", "full_name": "Sample", "role": "candidate", "password": "sample-password-123"} | values))

def test_provisioning_command(db, monkeypatch, capsys):
    monkeypatch.setattr(create_admin, "SessionLocal", sessionmaker(bind=db.bind))
    monkeypatch.setattr("sys.argv", ["create_admin", "--email", " NEW@EXAMPLE.COM ", "--name", " Sample User "])
    monkeypatch.setattr(create_admin, "getpass", lambda prompt: "sample-password-123")
    create_admin.main()
    user = db.scalar(select(User).where(User.email == "new@example.com"))
    assert user.full_name == "Sample User" and user.role == "admin"
    assert verify_password("sample-password-123", user.password_hash)
    with pytest.raises(SystemExit) as exc:
        create_admin.main()
    assert exc.value.code == 1
    output = capsys.readouterr()
    assert "already exists" in output.err and "sample-password-123" not in output.out + output.err

def test_migration_matches_models(anonymous_client):
    command.check(Config("alembic.ini"))
