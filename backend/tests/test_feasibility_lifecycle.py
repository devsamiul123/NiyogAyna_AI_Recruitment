from datetime import datetime, timedelta, timezone
from uuid import UUID
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import Session, sessionmaker
from app.core.config import get_settings
from app.db.base import Base
from app.modules.jobs.feasibility.models import FeasibilityConfiguration, FeasibilityRun, RequirementEvidence
from app.modules.jobs.feasibility.service import prune_runs
from app.modules.jobs.feasibility.worker import FeasibilityEvidenceWorker
from app.modules.jobs.models import Job
from app.shared.auth.models import User
from app.modules.jobs.feasibility.service import workspace_read
from test_feasibility_evidence import feasibility_setup
from test_recruitment_mcp import seed_evidence
from test_interview_analysis import analysis_provider


def test_interrupted_attempts_recover_and_cancelled_results_cannot_overwrite_a_retry(client, db, feasibility_setup, analysis_provider):
    values = feasibility_setup
    payload = {'provider': 'ollama', 'model': 'text-model'}
    assert client.post(values['path'] + '/evidence', json=payload).status_code == 202
    worker = FeasibilityEvidenceWorker(sessionmaker(bind=db.get_bind(), expire_on_commit=False), None)
    first = worker.claim()
    assert first['attempts'] == 1
    worker.recover()
    assert worker.claim()['attempts'] == 2
    assert client.post(values['path'] + '/evidence/cancel').status_code == 200
    assert client.post(values['path'] + '/evidence', json=payload).status_code == 202
    current = worker.claim()
    assert first['run_id'] != current['run_id']
    worker.finish(first, {'cells': []})
    db.expire_all()
    row = db.scalar(select(RequirementEvidence))
    assert row.run_id == current['run_id'] and row.status == 'running'
    row.attempts = row.max_attempts; db.commit()
    worker.recover(); db.expire_all()
    assert db.get(RequirementEvidence, row.id).status == 'failed'


def test_owner_or_jd_changes_reject_queued_source_and_mark_report_outdated(client, db, feasibility_setup, analysis_provider):
    values = feasibility_setup
    assert client.post(values['path'] + '/evidence', json={'provider': 'ollama', 'model': 'text-model'}).status_code == 202
    worker = FeasibilityEvidenceWorker(sessionmaker(bind=db.get_bind(), expire_on_commit=False), None)
    state = worker.claim()
    job = db.get(Job, UUID(values['job']['id']))
    job.current_version += 1; db.commit()
    worker.finish(state, {'cells': []}); db.expire_all()
    assert db.scalar(select(RequirementEvidence)).status == 'failed'
    assert client.get(values['path']).json()['configuration']['stale']
    assert client.get(values['path'] + '/context').status_code == 409
    job.owner_id = db.scalar(select(User.id).where(User.role == 'candidate')); db.commit()
    assert client.get(values['path']).status_code == 404


def test_cv_and_job_deletion_cascade_evidence_and_report_storage(client, db, feasibility_setup):
    values = feasibility_setup
    row = seed_evidence(db, values)
    configuration_id, evidence_id = row.configuration_id, row.id
    job = db.get(Job, UUID(values['job']['id']))
    run = FeasibilityRun(job_id=job.id, owner_id=job.owner_id, source_hash='a' * 64, status='succeeded', result={'counts': {'total': 1}})
    db.add(run); db.commit(); run_id = run.id
    db.delete(values['cv']); db.commit(); db.expire_all()
    assert db.get(RequirementEvidence, evidence_id) is None
    assert db.get(FeasibilityRun, run_id) is not None
    assert client.get(values['path']).json()['history'][0]['stale']
    response = client.request('DELETE', '/api/v1/jobs/' + str(job.id), json={'base_version': job.current_version})
    assert response.status_code == 204, response.text
    db.expire_all()
    assert db.get(FeasibilityConfiguration, configuration_id) is None
    assert db.get(FeasibilityRun, run_id) is None


def test_history_retains_thirty_completed_runs_and_stops_interrupted_polling(client, db, feasibility_setup):
    job = db.get(Job, UUID(feasibility_setup['job']['id']))
    now = datetime.now(timezone.utc)
    db.add_all([FeasibilityRun(job_id=job.id, owner_id=job.owner_id, source_hash='a' * 64, status='failed', created_at=now - timedelta(minutes=10, seconds=index)) for index in range(35)])
    interrupted = FeasibilityRun(job_id=job.id, owner_id=job.owner_id, source_hash='a' * 64, status='running', created_at=now - timedelta(minutes=3))
    db.add(interrupted); db.commit()
    assert client.get(feasibility_setup['path']).json()['history'][0]['status'] == 'failed'
    assert db.get(FeasibilityRun, interrupted.id).status == 'running'
    prune_runs(db, job.id); db.commit()
    assert len(db.scalars(select(FeasibilityRun)).all()) == 30
    assert db.get(FeasibilityRun, interrupted.id).status == 'failed'
    assert all(row['status'] == 'failed' for row in client.get(feasibility_setup['path']).json()['history'])


def test_migration_preserves_populated_database_and_matches_models_after_round_trip(tmp_path, monkeypatch):
    address = 'sqlite:///' + (tmp_path / 'populated.db').as_posix()
    monkeypatch.setenv('DATABASE_URL', address); get_settings.cache_clear()
    configuration = Config('alembic.ini')
    engine = create_engine(address)
    try:
        command.upgrade(configuration, '0034_interview_guest_access')
        with engine.begin() as db:
            db.execute(text("INSERT INTO users (id, full_name, email, role, password_hash) VALUES ('00000000000000000000000000000001', 'Fictional Owner', 'owner@example.invalid', 'interviewer', 'not-a-real-password')"))
            db.execute(text("INSERT INTO jobs (id, owner_id, title, description, requirements, generation_status, current_version) VALUES ('00000000000000000000000000000002', '00000000000000000000000000000001', 'Preserved role', 'Original description', '', 'succeeded', 1)"))
        for _ in range(2):
            command.upgrade(configuration, 'head')
            with engine.connect() as db:
                assert compare_metadata(MigrationContext.configure(db), Base.metadata) == []
                assert db.execute(text('SELECT description FROM jobs')).scalar_one() == 'Original description'
            command.downgrade(configuration, '0034_interview_guest_access')
    finally:
        engine.dispose(); get_settings.cache_clear()


def test_unified_migration_preserves_old_reports_as_outdated_history(tmp_path, monkeypatch):
    address = 'sqlite:///' + (tmp_path / 'previous_reports.db').as_posix()
    monkeypatch.setenv('DATABASE_URL', address)
    get_settings.cache_clear()
    configuration = Config('alembic.ini')
    engine = create_engine(address)
    try:
        command.upgrade(configuration, '0035_requirement_feasibility')
        with Session(engine) as db:
            owner = User(full_name='Fictional Owner', email='owner@example.invalid', role='interviewer', password_hash='synthetic-hash')
            db.add(owner); db.flush()
            job = Job(owner_id=owner.id, title='Python role', description='Python development.', requirements='', current_version=1)
            db.add(job); db.flush()
            db.add(FeasibilityConfiguration(job_id=job.id, job_version=1, revision=1, criteria=[{'id': 'python', 'label': 'Python', 'source_text': 'Python development.', 'kind': 'skill', 'required': True, 'locked': True}]))
            for identifier, previous_pool in [('1' * 32, 'live'), ('2' * 32, 'synthetic')]:
                db.execute(text("INSERT INTO feasibility_runs (id, job_id, owner_id, source_hash, pool, status, result, trace) VALUES (:id, :job, :owner, :hash, :pool, 'succeeded', :result, '[]')"),
                    {'id': identifier, 'job': job.id.hex, 'owner': owner.id.hex, 'hash': 'a' * 64, 'pool': previous_pool, 'result': '{"counts":{"total":1}}'})
            db.commit(); job_id = job.id
        command.upgrade(configuration, 'head')
        with engine.connect() as connection:
            assert 'pool' not in {column['name'] for column in inspect(connection).get_columns('feasibility_runs')}
            assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []
        with Session(engine) as db:
            workspace = workspace_read(db, db.get(Job, job_id))
            assert len(workspace['history']) == 2
            assert all(row['stale'] and row['result']['counts']['total'] == 1 for row in workspace['history'])
        command.downgrade(configuration, '0035_requirement_feasibility')
        with engine.connect() as connection:
            assert connection.execute(text('SELECT COUNT(*) FROM feasibility_runs')).scalar_one() == 2
        command.upgrade(configuration, 'head')
        with engine.connect() as connection:
            assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []
    finally:
        engine.dispose()
        get_settings.cache_clear()
