from concurrent.futures import ThreadPoolExecutor
from alembic import command
from alembic.config import Config
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import Session, sessionmaker
from app.core.config import get_settings
from app.db.base import Base
from app.db.models import load_models
from app.modules.jobs.models import Job
from app.shared.auth.models import User
from app.shared.applications.models import ApplicationCV
from app.modules.jobs.feasibility.models import FeasibilityConfiguration, FeasibilityRun, RequirementEvidence
from app.modules.jobs.feasibility.evidence import evidence_source, fingerprint, normalize_evidence
from app.modules.jobs.feasibility.service import pool_context, workspace_read
from app.modules.jobs.feasibility.worker import FeasibilityEvidenceWorker

load_models()
engine = create_engine(get_settings().db_url)
assert not inspect(engine).get_table_names(), 'This check requires a fresh disposable database'
config = Config('alembic.ini')
command.upgrade(config, '0034_interview_guest_access')
with Session(engine) as db:
    user = User(full_name='Fictional Owner', email='owner@example.invalid', role='interviewer', password_hash='not-a-real-password')
    db.add(user); db.flush()
    job = Job(owner_id=user.id, title='Preserved job', description='Python development.', requirements='', current_version=1)
    db.add(job); db.flush()
    cv = ApplicationCV(job_id=job.id, filename='fictional.pdf', size_bytes=100, source='synthetic', text_status='ready', sections=[{'location': 'Page 1', 'text': 'Python development.'}])
    db.add(cv); db.commit()
    owner_id, job_id, cv_id = user.id, job.id, cv.id
command.upgrade(config, 'head')
with engine.connect() as connection:
    assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []
with Session(engine) as db:
    assert db.get(Job, job_id).description == 'Python development.'
    configuration = FeasibilityConfiguration(job_id=job_id, job_version=1, revision=1, criteria=[{'id': 'python', 'label': 'Python', 'source_text': 'Python development.', 'kind': 'skill', 'required': True, 'locked': True, 'minimum_years': None}])
    db.add(configuration); db.flush()
    source = evidence_source(configuration, db.get(ApplicationCV, cv_id), owner_id)
    row = RequirementEvidence(configuration_id=configuration.id, cv_id=cv_id, source_hash=fingerprint(source), source=source, provider='ollama', model='fixture', timeout_seconds=30, max_attempts=2)
    db.add(row); db.commit(); evidence_id = row.id
sessions = sessionmaker(bind=engine, expire_on_commit=False)
worker = FeasibilityEvidenceWorker(sessions, None)
with ThreadPoolExecutor(max_workers=2) as executor:
    claims = list(executor.map(lambda _: worker.claim(), range(2)))
assert sum(item is not None for item in claims) == 1
state = next(item for item in claims if item)
worker.finish(state, normalize_evidence({'cells': [{'criterion_id': 'python', 'state': 'supported', 'location': 'Page 1', 'quote': 'Python development.'}]}, source))
with Session(engine) as db:
    assert db.get(RequirementEvidence, evidence_id).status == 'ready'
    job = db.get(Job, job_id)
    context = pool_context(db, job, 'synthetic')
    run = FeasibilityRun(job_id=job_id, owner_id=owner_id, source_hash=context['snapshot_hash'], pool='synthetic', status='succeeded', result={'counts': {'total': 1}})
    db.add(run); db.commit(); run_id = run.id
    db.delete(db.get(ApplicationCV, cv_id)); db.commit(); db.expire_all()
    assert db.get(RequirementEvidence, evidence_id) is None
    assert workspace_read(db, job, 'synthetic')['history'][0]['stale']
    db.delete(job); db.commit(); db.expire_all()
    assert db.get(FeasibilityRun, run_id) is None
    assert db.scalar(select(FeasibilityConfiguration)) is None
command.downgrade(config, '0034_interview_guest_access')
command.upgrade(config, 'head')
with engine.connect() as connection:
    assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []
with Session(engine) as db:
    assert db.get(User, owner_id).email == 'owner@example.invalid'
engine.dispose()
print('PostgreSQL: populated upgrade/downgrade/re-upgrade, ORM parity, concurrent claim exclusion, evidence save and deletion cascades passed')
