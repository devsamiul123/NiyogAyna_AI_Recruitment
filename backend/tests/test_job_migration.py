import json
import pytest
from uuid import uuid4
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session
from app.core.config import get_settings
from app.db.base import Base
from app.modules.jobs.models import JobVersion
from app.modules.jobs.models import Job, JobManualUpdate
from app.modules.ai.models import AIJob


def test_job_revision_migration_preserves_existing_generation_and_matches_orm(tmp_path, monkeypatch):
    database = "sqlite:///" + (tmp_path / "migration.db").as_posix()
    monkeypatch.setenv("DATABASE_URL", database)
    get_settings.cache_clear()
    config = Config("alembic.ini")
    engine = create_engine(database)
    owner_id, job_id, request_id, version_id = [uuid4() for _ in range(4)]
    try:
        command.upgrade(config, "0007_job_generation")
        with engine.begin() as db:
            db.execute(text("INSERT INTO users (id, full_name, email, role, password_hash) VALUES (:id, 'Owner', 'owner@example.com', 'interviewer', 'synthetic-hash')"), {"id": owner_id.hex})
            db.execute(text("INSERT INTO jobs (id, owner_id, title, description, requirements, generation_status, current_version) VALUES (:id, :owner, 'Role', 'Original body', 'Original request', 'succeeded', 1)"), {"id": job_id.hex, "owner": owner_id.hex})
            db.execute(text("INSERT INTO ai_jobs (id, owner_id, workflow, target_job_id, provider, model, prompt, status, stage, progress, attempts, max_attempts) VALUES (:id, :owner, 'job_description', :job, 'ollama', 'sample-model', 'Original request', 'succeeded', 'complete', 100, 1, 3)"), {"id": request_id.hex, "owner": owner_id.hex, "job": job_id.hex})
            db.execute(text("INSERT INTO job_versions (id, job_id, version, title, requirements, sections, sources, provider, model, schema_version) VALUES (:id, :job, 1, 'Role', 'Original request', :sections, :sources, 'ollama', 'sample-model', 1)"), {"id": version_id.hex, "job": job_id.hex, "sections": json.dumps({"company_overview": "Company"}), "sources": "[]"})
        command.upgrade(config, "head")
        with Session(engine) as db:
            version = db.get(JobVersion, version_id)
            assert version.description == "Original body" and version.prompt == "Original request"
            assert version.kind == "generation" and version.status == "accepted" and version.ai_job_id == request_id
            assert version.missing_information is None
            target = db.get(Job, job_id)
            assert target.description == "Original body" and target.jd_details["sections"] == {"company_overview": "Company"}
            assert target.jd_details["provider"] == "ollama"
            assert db.get(AIJob, request_id).result_version == 1
        with engine.connect() as db:
            assert compare_metadata(MigrationContext.configure(db), Base.metadata) == []
        command.downgrade(config, "0007_job_generation")
        command.upgrade(config, "head")
        with engine.connect() as db:
            assert compare_metadata(MigrationContext.configure(db), Base.metadata) == []
        with Session(engine) as db:
            db.add(JobVersion(job_id=job_id, version=2, title="Edited", description="Preserved edit", requirements="Original request",
                              kind="edit", status="accepted", sections=None, sources=[]))
            db.commit()
        with pytest.raises(RuntimeError, match="Feature 2.3 versions exist"):
            command.downgrade(config, "0007_job_generation")
        with engine.connect() as db:
            assert db.scalar(text("SELECT COUNT(*) FROM job_versions")) == 2
    finally:
        engine.dispose()
        get_settings.cache_clear()


def test_manual_history_migration_backfills_markers_and_preserves_new_entries(tmp_path, monkeypatch):
    database = "sqlite:///" + (tmp_path / "manual-history.db").as_posix()
    monkeypatch.setenv("DATABASE_URL", database)
    get_settings.cache_clear()
    config = Config("alembic.ini")
    engine = create_engine(database)
    owner_id, job_id, legacy_id = [uuid4() for _ in range(3)]
    try:
        command.upgrade(config, "0010_jd_request_history")
        with engine.begin() as db:
            db.execute(text("INSERT INTO users (id, full_name, email, role, password_hash) VALUES (:id, 'Owner', 'owner@example.com', 'interviewer', 'synthetic-hash')"), {"id": owner_id.hex})
            db.execute(text("INSERT INTO jobs (id, owner_id, title, description, current_version) VALUES (:id, :owner, 'Role', 'Current body', 2)"), {"id": job_id.hex, "owner": owner_id.hex})
            db.execute(text("INSERT INTO job_versions (id, job_id, version, title, requirements, description, sources, kind, base_version, schema_version) VALUES (:id, :job, 2, 'Role', '', 'Legacy edited body', '[]', 'edit', 1, 2)"), {"id": legacy_id.hex, "job": job_id.hex})
        command.upgrade(config, "head")
        with Session(engine) as db:
            entry = db.get(JobManualUpdate, legacy_id)
            assert entry.message == "Manual update" and entry.version == 2 and entry.base_version == 1
            assert db.get(Job, job_id).description == "Current body"
        command.downgrade(config, "0010_jd_request_history")
        command.upgrade(config, "head")
        with Session(engine) as db:
            db.add(JobManualUpdate(job_id=job_id, version=3, base_version=2, message="Manual update"))
            db.commit()
        with pytest.raises(RuntimeError, match="new manual update history exists"):
            command.downgrade(config, "0010_jd_request_history")
        command.upgrade(config, "head")
        with Session(engine) as db:
            assert len(db.query(JobManualUpdate).all()) == 2
        with engine.connect() as db:
            assert compare_metadata(MigrationContext.configure(db), Base.metadata) == []
    finally:
        engine.dispose()
        get_settings.cache_clear()


def test_document_migration_preserves_recommendations_and_blocks_lossy_downgrade(tmp_path, monkeypatch):
    database = "sqlite:///" + (tmp_path / "document-migration.db").as_posix()
    monkeypatch.setenv("DATABASE_URL", database)
    get_settings.cache_clear()
    config = Config("alembic.ini")
    engine = create_engine(database)
    owner_id, job_id, version_id = [uuid4() for _ in range(3)]
    try:
        command.upgrade(config, "head")
        with engine.begin() as db:
            db.execute(text("INSERT INTO users (id, full_name, email, role, password_hash) VALUES (:id, 'Owner', 'owner@example.com', 'interviewer', 'synthetic-hash')"), {"id": owner_id.hex})
            db.execute(text("INSERT INTO jobs (id, owner_id, title, description, current_version) VALUES (:id, :owner, 'Role', 'Complete body', 1)"), {"id": job_id.hex, "owner": owner_id.hex})
        information = [{"kind": "missing", "message": "Confirm salary."}]
        with Session(engine) as db:
            db.add(JobVersion(id=version_id, job_id=job_id, version=1, title="Role", description="Complete body", requirements="Build software",
                              prompt="Build software", kind="generation", status="accepted", sections=None, sources=[],
                              missing_information=information, provider="ollama", model="sample", schema_version=2))
            db.commit()
        with pytest.raises(RuntimeError, match="document JD versions exist"):
            command.downgrade(config, "0008_job_revisions")
        with Session(engine) as db:
            assert db.get(JobVersion, version_id).missing_information == information
            assert db.get(JobVersion, version_id).description == "Complete body"
        command.upgrade(config, "head")
        with engine.connect() as db:
            assert compare_metadata(MigrationContext.configure(db), Base.metadata) == []
    finally:
        engine.dispose()
        get_settings.cache_clear()


def test_request_history_migration_moves_current_recommendations_without_deleting_legacy_data(tmp_path, monkeypatch):
    database = "sqlite:///" + (tmp_path / "request-history.db").as_posix()
    monkeypatch.setenv("DATABASE_URL", database)
    get_settings.cache_clear()
    config = Config("alembic.ini")
    engine = create_engine(database)
    owner_id, job_id, request_id, version_id = [uuid4() for _ in range(4)]
    information = [{"kind": "missing", "message": "Confirm salary."}]
    try:
        command.upgrade(config, "0009_jd_document_output")
        with engine.begin() as db:
            db.execute(text("INSERT INTO users (id, full_name, email, role, password_hash) VALUES (:id, 'Owner', 'owner@example.com', 'interviewer', 'synthetic-hash')"), {"id": owner_id.hex})
            db.execute(text("INSERT INTO jobs (id, owner_id, title, description, current_version) VALUES (:id, :owner, 'Role', 'Latest body', 1)"), {"id": job_id.hex, "owner": owner_id.hex})
            db.execute(text("INSERT INTO ai_jobs (id, owner_id, workflow, target_job_id, provider, model, prompt, status, stage, progress, attempts, max_attempts) VALUES (:id, :owner, 'job_description', :job, 'ollama', 'sample', 'Original instruction', 'succeeded', 'complete', 100, 1, 3)"), {"id": request_id.hex, "owner": owner_id.hex, "job": job_id.hex})
            db.execute(text("INSERT INTO job_versions (id, job_id, version, title, requirements, description, sources, provider, model, schema_version, ai_job_id, missing_information) VALUES (:id, :job, 1, 'Role', 'Original instruction', 'Latest body', '[]', 'ollama', 'sample', 2, :request, :information)"), {"id": version_id.hex, "job": job_id.hex, "request": request_id.hex, "information": json.dumps(information)})
        command.upgrade(config, "head")
        with Session(engine) as db:
            target = db.get(Job, job_id)
            assert target.description == "Latest body" and target.jd_details["missing_information"] == information
            assert db.get(AIJob, request_id).prompt == "Original instruction" and db.get(AIJob, request_id).result_version == 1
            assert db.get(JobVersion, version_id).description == "Latest body"
            target.current_version = 2
            target.description = "Updated latest body"
            db.commit()
        with pytest.raises(RuntimeError, match="request-only JD updates"):
            command.downgrade(config, "0009_jd_document_output")
        command.upgrade(config, "head")
        with Session(engine) as db:
            assert db.get(Job, job_id).description == "Updated latest body"
            assert db.get(Job, job_id).jd_details["missing_information"] == information
        command.upgrade(config, "head")
        with engine.connect() as db:
            assert compare_metadata(MigrationContext.configure(db), Base.metadata) == []
    finally:
        engine.dispose()
        get_settings.cache_clear()
