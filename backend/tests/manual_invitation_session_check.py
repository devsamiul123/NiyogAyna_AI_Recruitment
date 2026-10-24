from datetime import datetime, timedelta, timezone
from uuid import uuid4
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, delete, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from app.core.config import get_settings
from app.db.base import Base
from app.db.models import load_models
from app.shared.auth.models import User
from app.modules.jobs.models import Job
from app.modules.candidates.models import Candidate
from app.modules.interviews.models import Interview
from app.modules.interviews.schedule.invitations.models import InterviewInvitation
from app.shared.applications.models import ApplicationCV
from app.modules.cv_workspace.screening.models import SemanticSearch, ScoringBatch, ScoringItem

url = get_settings().db_url
if make_url(url).database != "niyogayna_invitation_check":
    raise RuntimeError("Use only the isolated niyogayna_invitation_check database")
load_models()
engine = create_engine(url)
config = Config("alembic.ini")
command.upgrade(config, "0022_dummy_interviews")
now = datetime.now(timezone.utc)
when = now + timedelta(days=7)
invitation_id = uuid4()
with Session(engine) as db:
    owner = User(email="fixture@example.invalid", full_name="Fictional owner", role="interviewer", password_hash="disabled")
    db.add(owner)
    db.flush()
    job = Job(owner_id=owner.id, title="Fictional job", description="Fictional role", current_version=1, approved_version=1)
    db.add(job)
    db.flush()
    cv = ApplicationCV(job_id=job.id, filename="fictional.pdf", size_bytes=1)
    db.add(cv)
    db.flush()
    search = SemanticSearch(job_id=job.id, job_version=1, embedding_model="fictional", requirements=[], match_threshold=0.72, close_threshold=0.60)
    db.add(search)
    db.flush()
    batch = ScoringBatch(job_id=job.id, search_id=search.id, job_version=1, job_snapshot={"title": job.title}, weights={}, provider="ollama", model="fictional", timeout_seconds=120, max_attempts=3)
    db.add(batch)
    db.flush()
    score = ScoringItem(batch_id=batch.id, cv_id=cv.id, cv_revision=0, match_snapshot={}, status="ready", result={"total_score": 80})
    db.add(score)
    db.flush()
    db.execute(text("""INSERT INTO interview_invitations
        (id, created_at, job_id, cv_id, score_id, job_version, cv_revision, recipient, candidate_name,
         job_title, scheduled_at, meeting_url, message, status, attempts, sent_at)
        VALUES (:id, :created, :job, :cv, :score, 1, 0, 'fictional@example.invalid', 'Fictional candidate',
                'Fictional job', :when, 'http://localhost:8080/candidate/interviews', '', 'sent', 1, :created)"""),
        {"id": invitation_id, "created": now, "job": job.id, "cv": cv.id, "score": score.id, "when": when})
    job_id, cv_id = job.id, cv.id
    db.commit()
command.upgrade(config, "head")
with engine.connect() as connection:
    assert not compare_metadata(MigrationContext.configure(connection), Base.metadata)
with Session(engine) as db:
    invitation = db.get(InterviewInvitation, invitation_id)
    assert invitation.status == "sent" and invitation.interview_id is None
    candidate = Candidate(job_id=job_id, full_name="Fictional candidate", email="fictional@example.invalid")
    db.add(candidate)
    db.flush()
    interview = Interview(job_id=job_id, candidate_id=candidate.id, cv_id=cv_id, scheduled_at=when)
    db.add(interview)
    db.flush()
    interview_id = interview.id
    linked_id = uuid4()
    linked = InterviewInvitation(id=linked_id, interview_id=interview.id, job_id=job_id, cv_id=cv_id,
        score_id=invitation.score_id, job_version=1, cv_revision=0, recipient=invitation.recipient,
        candidate_name=invitation.candidate_name, job_title=invitation.job_title, scheduled_at=when,
        meeting_url=invitation.meeting_url, message="", status="queued", attempts=0)
    db.add(linked)
    db.commit()
try:
    command.downgrade(config, "0023_invitation_sessions")
    raise AssertionError("Repeat invitation downgrade should be blocked")
except RuntimeError as exception:
    assert "repeat-round" in str(exception)
with Session(engine) as db:
    assert db.get(InterviewInvitation, invitation_id) and db.get(InterviewInvitation, linked_id)
    db.execute(delete(Interview).where(Interview.id == interview_id))
    db.commit()
    assert db.get(InterviewInvitation, linked_id) is None
    assert db.get(InterviewInvitation, invitation_id).status == "sent"
command.downgrade(config, "0022_dummy_interviews")
command.upgrade(config, "head")
with Session(engine) as db:
    assert db.get(InterviewInvitation, invitation_id).status == "sent"
    db.execute(delete(ApplicationCV).where(ApplicationCV.id == cv_id))
    db.commit()
    assert db.get(InterviewInvitation, invitation_id) is None
with engine.connect() as connection:
    assert not compare_metadata(MigrationContext.configure(connection), Base.metadata)
print("Populated PostgreSQL upgrade/downgrade preservation, ORM equality, repeat-invitation downgrade guard, session/CV cascades passed")
engine.dispose()
