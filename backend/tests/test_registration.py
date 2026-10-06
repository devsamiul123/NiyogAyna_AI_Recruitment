from datetime import datetime, timedelta, timezone
from importlib.util import find_spec
from uuid import uuid4
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from app.core.config import get_settings
from app.main import app
from app.modules.auth import create_admin
from app.modules.auth.dependencies import COOKIE_NAME
from app.modules.auth.models import AuthSession, User
from app.modules.auth.security import hash_password, hash_token, verify_password
from test_auth import login

def account(**values):
    return {"email": "new@example.com", "full_name": "New User", "password": "sample-password-123", **values}

def test_public_candidate_registration_and_login(anonymous_client, db):
    response = anonymous_client.post("/api/v1/auth/register", json=account(email=" NEW@EXAMPLE.COM ", full_name=" New Candidate "))
    assert response.status_code == 201
    assert set(response.json()) == {"id", "email", "full_name", "role"}
    assert response.json()["role"] == "candidate" and response.json()["full_name"] == "New Candidate"
    assert COOKIE_NAME not in response.cookies
    user = db.scalar(select(User).where(User.email == "new@example.com"))
    assert verify_password("sample-password-123", user.password_hash)
    assert login(anonymous_client, email="new@example.com").json()["role"] == "candidate"
    assert anonymous_client.get("/api/v1/jobs").status_code == 403
    assert anonymous_client.get("/api/v1/admin/users").status_code == 403

@pytest.mark.parametrize("values", [{"role": "admin"}, {"role": "interviewer"}, {"role": "candidate"}, {"password": "short"}, {"full_name": " "}, {"email": "invalid"}])
def test_public_registration_rejects_invalid_input_and_roles(anonymous_client, db, values):
    response = anonymous_client.post("/api/v1/auth/register", json=account(**values))
    assert response.status_code == 422
    assert "sample-password-123" not in response.text
    assert db.scalar(select(func.count()).select_from(User)) == 2

@pytest.mark.parametrize("email", ["candidate@example.com", " INTERVIEWER@EXAMPLE.COM "])
def test_registration_rejects_existing_email(anonymous_client, db, email):
    response = anonymous_client.post("/api/v1/auth/register", json=account(email=email))
    assert response.status_code == 409
    assert db.scalar(select(func.count()).select_from(User)) == 2

def test_only_admin_can_manage_staff(anonymous_client):
    client = anonymous_client
    for role, status in [(None, 401), ("candidate", 403), ("interviewer", 403)]:
        if role:
            assert login(client, role).status_code == 200
        assert client.get("/api/v1/admin/users").status_code == status
        assert client.post("/api/v1/admin/users", json=account(role="admin")).status_code == status

@pytest.mark.parametrize("role", ["interviewer", "admin"])
def test_admin_creates_staff_without_switching_session(admin_client, db, role):
    token = admin_client.cookies.get(COOKIE_NAME)
    response = admin_client.post("/api/v1/admin/users", json=account(role=role))
    assert response.status_code == 201 and response.json()["role"] == role
    assert "password" not in response.text
    assert admin_client.cookies.get(COOKIE_NAME) == token
    assert admin_client.get("/api/v1/auth/me").json()["email"] == "admin@example.com"
    users = admin_client.get("/api/v1/admin/users").json()
    assert {user["email"] for user in users} == {"admin@example.com", "candidate@example.com", "interviewer@example.com", "new@example.com"}
    assert all(set(user) == {"id", "email", "full_name", "role"} for user in users)
    assert login(admin_client, email="new@example.com").json()["role"] == role
    assert admin_client.get("/api/v1/admin/users").status_code == (200 if role == "admin" else 403)

def test_admin_creation_validation_duplicates_and_pagination(admin_client, db):
    assert admin_client.post("/api/v1/admin/users", json=account(role="candidate")).status_code == 422
    assert admin_client.post("/api/v1/admin/users", json=account(role="admin", password="short")).status_code == 422
    assert admin_client.post("/api/v1/admin/users", json=account(role="admin", email=" ADMIN@EXAMPLE.COM ")).status_code == 409
    assert db.scalar(select(func.count()).select_from(User)) == 3
    assert len(admin_client.get("/api/v1/admin/users?limit=1").json()) == 1
    assert len(admin_client.get("/api/v1/admin/users?offset=1&limit=1").json()) == 1
    assert admin_client.get("/api/v1/admin/users?limit=101").status_code == 422
    assert admin_client.get("/api/v1/jobs").status_code == 403

def test_registration_and_admin_creation_require_csrf_header(admin_client, db):
    with TestClient(app) as unsafe:
        assert unsafe.post("/api/v1/auth/register", json=account()).status_code == 403
        unsafe.cookies.update(admin_client.cookies)
        assert unsafe.post("/api/v1/admin/users", json=account(role="admin")).status_code == 403
    assert admin_client.post("/api/v1/auth/register", json=account(), headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert db.scalar(select(func.count()).select_from(User)) == 3

@pytest.mark.parametrize("role", ["candidate", "interviewer"])
def test_terminal_does_not_accept_other_roles(monkeypatch, role):
    monkeypatch.setattr("sys.argv", ["create_admin", "--email", "new@example.com", "--name", "Sample", "--role", role])
    monkeypatch.setattr(create_admin, "getpass", lambda prompt: pytest.fail("Must reject role selection before asking for a password"))
    with pytest.raises(SystemExit) as exc:
        create_admin.main()
    assert exc.value.code == 2
    assert find_spec("app.modules.auth.create_user") is None

def test_migration_preserves_existing_users_and_sessions(tmp_path, monkeypatch):
    database_url = f"sqlite:///{tmp_path / 'upgrade.db'}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    get_settings.cache_clear()
    config = Config("alembic.ini")
    engine = create_engine(database_url)
    user_id = uuid4()
    token_hash = hash_token("existing-session")
    try:
        command.upgrade(config, "0002_login_access")
        with Session(engine) as db:
            db.add(User(id=user_id, email="existing@example.com", full_name="Existing", role="interviewer", password_hash=hash_password("sample-password-123")))
            db.commit()
            db.add(AuthSession(token_hash=token_hash, user_id=user_id, expires_at=datetime.now(timezone.utc) + timedelta(hours=1)))
            db.commit()
        command.upgrade(config, "head")
        with Session(engine) as db:
            assert db.get(User, user_id).role == "interviewer"
            assert db.get(AuthSession, token_hash).user_id == user_id
            db.add(User(email="admin@example.com", full_name="Admin", role="admin", password_hash=hash_password("sample-password-123")))
            db.commit()
        command.check(config)
    finally:
        engine.dispose()
        get_settings.cache_clear()
