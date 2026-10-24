import asyncio
import json
from datetime import datetime, timezone
from uuid import uuid4
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, delete, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker
from app.core.config import get_settings
from app.db.base import Base
from app.db.models import load_models
from app.shared.auth.models import User
from app.modules.candidates.models import Candidate
from app.modules.interviews.models import Interview, InterviewAudioChunk
from app.modules.jobs.models import Job
from app.modules.analysis_reports.analysis.models import InterviewAnalysis, TranscriptReview
from app.modules.analysis_reports.analysis.schemas import AnalysisInput, ReviewInput
from app.modules.analysis_reports.analysis.service import fingerprint, queue_analysis, save_review, transcript_source
from app.modules.analysis_reports.analysis.worker import AnalysisWorker

url = get_settings().db_url
if make_url(url).database != "niyogayna_module4_check":
    raise RuntimeError("Use only the isolated niyogayna_module4_check database")
load_models()
engine = create_engine(url)
config = Config("alembic.ini")
command.upgrade(config, "0020_audio_provider")
with Session(engine) as db:
    owner = User(email="module4@example.invalid", full_name="Fictional interviewer", role="interviewer", password_hash="disabled-fictional-password")
    db.add(owner)
    db.flush()
    job = Job(owner_id=owner.id, title="Fictional API role", description="Build Python APIs.", requirements="Build Python APIs.")
    db.add(job)
    db.flush()
    candidate = Candidate(job_id=job.id, full_name="Fictional candidate", email="candidate@example.invalid")
    db.add(candidate)
    db.flush()
    interview_id = uuid4()
    db.execute(text("INSERT INTO interviews (id, job_id, candidate_id, scheduled_at, status, ended_at) VALUES (:id, :job, :candidate, :time, 'completed', :time)"),
               {"id": interview_id, "job": job.id, "candidate": candidate.id, "time": datetime.now(timezone.utc)})
    for speaker, transcript_text, offset in [("interviewer", "How do you build Python APIs?", 0), ("candidate", "I use FastAPI.", 1000)]:
        db.add(InterviewAudioChunk(interview_id=interview_id, client_id=uuid4(), speaker=speaker, status="ready", offset_ms=offset,
                                  duration_ms=1000, result=[{"text": transcript_text, "start_ms": 0, "end_ms": 1000}]))
    job_id = job.id
    db.commit()
command.upgrade(config, "head")
with engine.connect() as connection:
    assert not compare_metadata(MigrationContext.configure(connection), Base.metadata)
with Session(engine) as db:
    interview = db.get(Interview, interview_id)
    assert interview.synthetic is False
    assert interview.status == "completed" and db.get(Job, job_id).title == "Fictional API role"
    raw = transcript_source(db, interview)
    save_review(db, interview, ReviewInput(transcript_hash=fingerprint(raw), segments=[
        {"source_id": row["id"], "speaker": row["speaker"], "text": row["text"]} for row in raw]))
    value = queue_analysis(db, interview, "qa", AnalysisInput(provider="ollama", model="fictional-model"))
    source = db.get(InterviewAnalysis, value["id"]).source
question, answer = source["turns"]
q = {"turn_id": question["id"], "quote": question["text"]}
a = {"turn_id": answer["id"], "quote": answer["text"]}
rating = {"score": 80, "reason": "Relevant API implementation approach.", "evidence": [a]}
output = {"summary": "API implementation was explored.", "pairs": [{"question": question["text"], "question_evidence": [q],
          "answer": answer["text"], "answer_evidence": [a], "follow_ups": [],
          **{key: rating for key in ["relevance", "accuracy", "completeness", "clarity"]}}],
          "coverage": [{"requirement": "Build Python APIs", "status": "explored", "evidence": [a]}]}


class FictionalProvider:
    async def stream_text(self, *args, **kwargs):
        yield json.dumps(output)


asyncio.run(AnalysisWorker(sessionmaker(bind=engine), FictionalProvider()).run_one())
with Session(engine) as db:
    row = db.get(InterviewAnalysis, value["id"])
    assert row.status == "succeeded" and row.progress == 100
    db.execute(delete(Interview).where(Interview.id == interview_id))
    db.commit()
    assert not db.scalar(select(func.count()).select_from(InterviewAnalysis))
    assert not db.scalar(select(func.count()).select_from(TranscriptReview))
    assert db.get(Job, job_id)
command.downgrade(config, "0020_audio_provider")
command.upgrade(config, "head")
with engine.connect() as connection:
    assert not compare_metadata(MigrationContext.configure(connection), Base.metadata)
print("PostgreSQL populated upgrade, ORM equality, background graph, cascade cleanup and empty downgrade/re-upgrade passed")
engine.dispose()
