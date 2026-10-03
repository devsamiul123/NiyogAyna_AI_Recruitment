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


@pytest.fixture
def client(tmp_path):
    database = tmp_path / "test.db"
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
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    engine.dispose()
    get_settings.cache_clear()
