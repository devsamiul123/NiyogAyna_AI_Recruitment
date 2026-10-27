import json
from datetime import datetime, timezone
from uuid import uuid4
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from app.core.config import get_settings
from app.db.base import Base
from app.db.models import load_models
from app.shared.applications.models import ApplicationCV
from app.modules.analysis_reports.assessments.models import CandidateAssessment
from app.modules.analysis_reports.assessments.service import assessment_read, build_assessment, compare_assessments, save_assessment
from app.modules.analysis_reports.assessments.reports import report_html
from app.shared.auth.models import User
from app.modules.candidates.models import Candidate
from app.modules.interviews.models import Interview, InterviewAudioChunk
from app.modules.jobs.models import Job
from app.modules.analysis_reports.analysis.analysis import validate_output
from app.modules.analysis_reports.analysis.models import InterviewAnalysis
from app.modules.analysis_reports.analysis.service import fingerprint, snapshot
from app.modules.cv_workspace.screening.analysis import validate_score
from app.modules.cv_workspace.screening.models import ScoringBatch, ScoringItem, SemanticSearch, SemanticMatch

url = get_settings().db_url
if make_url(url).database != "niyogayna_module5_check" or make_url(url).get_backend_name() != "postgresql":
    raise RuntimeError("Use only the disposable niyogayna_module5_check PostgreSQL database")
load_models()
engine = create_engine(url)
config = Config("alembic.ini")
command.upgrade(config, "0024_repeat_interview_sessions")
weights = {"technical_skills": 50, "relevant_experience": 30, "qualifications": 20}
with Session(engine) as db:
    owner = User(email="fixture@example.invalid", full_name="Fictional owner", role="interviewer", password_hash="disabled")
    db.add(owner)
    db.flush()
    job = Job(owner_id=owner.id, title="Fictional job", description="Build Python APIs and write tests.", current_version=1, approved_version=1, score_weights=weights)
    db.add(job)
    db.flush()
    candidate = Candidate(job_id=job.id, full_name="Legacy fixture", email="legacy@example.invalid")
    db.add(candidate)
    db.flush()
    legacy = Interview(job_id=job.id, candidate_id=candidate.id, scheduled_at=datetime.now(timezone.utc))
    db.add(legacy)
    db.flush()
    legacy_id, job_id = legacy.id, job.id
    db.commit()
command.upgrade(config, "head")
with engine.connect() as connection:
    differences = compare_metadata(MigrationContext.configure(connection), Base.metadata)
    assert not differences, differences
with Session(engine) as db:
    assert db.get(Interview, legacy_id).status == "scheduled"
    job = db.get(Job, job_id)
    interviews = []
    for index in range(2):
        candidate = Candidate(job_id=job.id, full_name=f"Fictional {index}", email=f"fixture{index}@example.invalid")
        cv = ApplicationCV(job_id=job.id, filename=f"fixture{index}.pdf", size_bytes=1,
                           sections=[{"location": "page 1", "text": "Python API engineering."}], text_status="ready")
        db.add_all([candidate, cv])
        db.flush()
        interview = Interview(job_id=job.id, candidate_id=candidate.id, cv_id=cv.id,
                              scheduled_at=datetime.now(timezone.utc), status="completed")
        search = SemanticSearch(job_id=job.id, job_version=1, embedding_model="fictional", requirements=[], focus="",
                                match_threshold=72, close_threshold=60, status="ready")
        db.add_all([interview, search])
        db.flush()
        db.add(SemanticMatch(search_id=search.id, cv_id=cv.id, cv_revision=cv.screening_revision, status="ready", label="matching", similarity=85, coverage=[]))
        batch = ScoringBatch(job_id=job.id, search_id=search.id, job_version=1, job_snapshot={"title": job.title}, weights=weights,
                              provider="ollama", model="fictional", timeout_seconds=120, max_attempts=1, status="ready")
        db.add(batch)
        db.flush()
        score = {f"{key}_{suffix}": value for key in weights for suffix, value in
                 [("score", 80), ("reason", "API experience."), ("evidence", "Python API engineering.")]}
        score.update(exceptional_highlight="API experience", exceptional_evidence="Python API engineering.")
        db.add(ScoringItem(batch_id=batch.id, cv_id=cv.id, cv_revision=cv.screening_revision, status="ready", match_snapshot={},
                           result=validate_score(json.dumps(score), cv.sections, weights)))
        db.add(InterviewAudioChunk(interview_id=interview.id, client_id=uuid4(), speaker="interviewer", offset_ms=0,
            duration_ms=2000, status="ready", result=[
                {"text": "How do you build APIs?", "speaker": "interviewer", "start_ms": 0, "end_ms": 1000},
                {"text": "I use Python APIs.", "speaker": "candidate", "start_ms": 1000, "end_ms": 2000}]))
        db.flush()
        source = snapshot(db, interview)
        question, answer = source["turns"]
        evidence = [{"turn_id": answer["id"], "quote": answer["text"]}]
        rating = {"score": 80, "reason": "Relevant approach.", "evidence": evidence}
        qa = {"summary": "API approach explored.", "pairs": [{"question": question["text"],
            "question_evidence": [{"turn_id": question["id"], "quote": question["text"]}],
            "answer": answer["text"], "answer_evidence": evidence, "follow_ups": [],
            **{key: rating for key in ["relevance", "accuracy", "completeness", "clarity"]}}],
            "coverage": [{"requirement": "Build Python APIs", "status": "explored", "evidence": evidence},
                         {"requirement": "write tests", "status": "unexplored", "evidence": []}]}
        db.add(InterviewAnalysis(interview_id=interview.id, kind="qa", provider="ollama", model="fictional", status="succeeded",
            source_hash=fingerprint(source), source=source, result=validate_output("qa", json.dumps(qa), source), max_attempts=1, timeout_seconds=120))
        db.commit()
        saved = save_assessment(db, interview, build_assessment(db, interview)[0])
        assert not saved["stale"] and "Evidence appendix" in report_html(saved)
        interviews.append(interview.id)
    compared = compare_assessments(db, job, interviews)
    assert len(compared["candidates"]) == 2 and compared["model_warning"] is None
    db.delete(db.get(Interview, interviews[0]))
    db.commit()
    assert not db.scalar(select(CandidateAssessment).where(CandidateAssessment.interview_id == interviews[0]))
    remaining = db.scalar(select(CandidateAssessment).where(CandidateAssessment.interview_id == interviews[1]))
    assert remaining and not assessment_read(db, remaining, db.get(Interview, interviews[1]))["stale"]
    db.delete(remaining)
    db.commit()
command.downgrade(config, "0024_repeat_interview_sessions")
command.upgrade(config, "head")
with Session(engine) as db:
    assert db.get(Interview, legacy_id).status == "scheduled"
print("Populated PostgreSQL upgrade, ORM equality, assessment persistence, comparison/report and per-round cascades passed; legacy session preserved through downgrade/re-upgrade.")
