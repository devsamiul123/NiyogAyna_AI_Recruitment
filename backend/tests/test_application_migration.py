from uuid import uuid4
import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, text
from app.core.config import get_settings
from app.db.base import Base


def test_application_migration_preserves_jobs_matches_orm_and_protects_new_states(tmp_path, monkeypatch):
    database = "sqlite:///" + (tmp_path / "application-migration.db").as_posix()
    monkeypatch.setenv("DATABASE_URL", database)
    get_settings.cache_clear()
    config = Config("alembic.ini")
    engine = create_engine(database)
    job_id = uuid4().hex
    try:
        command.upgrade(config, "0011_jd_manual_history")
        with engine.begin() as db:
            db.execute(text("INSERT INTO jobs (id, title, description, current_version) VALUES (:id, 'Saved title', 'Full saved description', 2)"), {"id": job_id})
        command.upgrade(config, "head")
        with engine.connect() as db:
            assert compare_metadata(MigrationContext.configure(db), Base.metadata) == []
            assert db.execute(text("SELECT description, intake_status FROM jobs WHERE id = :id"), {"id": job_id}).one() == ("Full saved description", "draft")
        command.downgrade(config, "0011_jd_manual_history")
        command.upgrade(config, "head")
        with engine.begin() as db:
            db.execute(text("UPDATE jobs SET intake_status = 'open' WHERE id = :id"), {"id": job_id})
        with pytest.raises(RuntimeError, match="intake states"):
            command.downgrade(config, "0011_jd_manual_history")
        command.upgrade(config, "head")
        with engine.connect() as db:
            assert db.scalar(text("SELECT intake_status FROM jobs WHERE id = :id"), {"id": job_id}) == "open"
            assert compare_metadata(MigrationContext.configure(db), Base.metadata) == []
    finally:
        engine.dispose()
        get_settings.cache_clear()
