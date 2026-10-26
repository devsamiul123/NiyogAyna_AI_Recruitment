import os

os.environ["DATABASE_URL"] = "sqlite://"

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from app.main import app
from app.db.session import get_db
from app.shared.auth.models import User
from app.shared.auth.security import hash_password


@pytest.fixture
def anonymous_client(tmp_path, monkeypatch):
    monkeypatch.setenv("ASSEMBLYAI_API_KEY", "fictional-assemblyai-key")
    database = tmp_path / "test.db"
    os.environ["DOCUMENT_STORAGE_DIR"] = str(tmp_path / "documents")
    os.environ["CV_STORAGE_DIR"] = str(tmp_path / "cvs")
    os.environ["DATABASE_URL"] = f"sqlite:///{database}"
    from app.core.config import get_settings
    get_settings.cache_clear()
    command.upgrade(Config("alembic.ini"), "head")
    engine = create_engine(f"sqlite:///{database}", connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, record):
        connection.execute("PRAGMA foreign_keys=ON")

    def database_override():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = database_override
    with Session(engine) as db:
        for role in ["interviewer", "candidate"]:
            db.add(User(email=f"{role}@example.com", full_name=f"Sample {role}", role=role,
                        password_hash=hash_password("sample-password-123")))
        db.commit()
    with TestClient(app, headers={"X-Requested-With": "NiyogAyna"}) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    engine.dispose()
    get_settings.cache_clear()

@pytest.fixture
def client(anonymous_client):
    response = anonymous_client.post("/api/v1/auth/login", json={"email": "interviewer@example.com", "password": "sample-password-123"})
    assert response.status_code == 200
    return anonymous_client

@pytest.fixture
def db(anonymous_client):
    generator = app.dependency_overrides[get_db]()
    yield next(generator)
    generator.close()


@pytest.fixture
def processing_policy(db):
    from app.shared.processing.models import ProcessingSettings

    def configure(timeout_seconds=120, max_attempts=3):
        record = db.get(ProcessingSettings, 1)
        if not record:
            record = ProcessingSettings(id=1, version=1)
            db.add(record)
        record.timeout_seconds, record.max_attempts = timeout_seconds, max_attempts
        db.commit()
    return configure

@pytest.fixture
def admin_client(anonymous_client, db):
    db.add(User(email="admin@example.com", full_name="Sample Admin", role="admin", password_hash=hash_password("sample-password-123")))
    db.commit()
    response = anonymous_client.post("/api/v1/auth/login", json={"email": "admin@example.com", "password": "sample-password-123"})
    assert response.status_code == 200
    return anonymous_client
