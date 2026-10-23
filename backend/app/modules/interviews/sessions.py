from datetime import datetime, timezone
import asyncio
from uuid import UUID
from fastapi import APIRouter, HTTPException, Query
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import and_, delete, func, or_, select
from app.modules.auth.dependencies import CurrentUser, Database
from app.modules.applications.models import ApplicationCV, JobApplication
from app.modules.candidates.models import Candidate
from app.modules.interviews.models import Interview, InterviewIdentityReference
from app.modules.jobs.models import Job
from app.modules.jobs.service import owned_job
from app.core.config import get_settings
from app.modules.scheduling.limits import MAX_SCHEDULING_CANDIDATES

router = APIRouter(prefix="/api/v1/interview-sessions", tags=["Interview sessions"])


class SessionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_id: UUID
    candidate_id: UUID
    scheduled_at: AwareDatetime
    cv_id: UUID | None = None
    interval_minutes: int = Field(default=30, ge=5, le=240)
    calendar_version: int | None = Field(default=None, ge=0)

    @field_validator("scheduled_at")
    @classmethod
    def future(cls, value):
        if value <= datetime.now(timezone.utc):
            raise ValueError("Choose a future interview time")
        return value.astimezone(timezone.utc)


def participant_role(db, record, user):
    job = db.get(Job, record.job_id)
    if job and user.role == "interviewer" and job.owner_id == user.id:
        return "interviewer"
    candidate = db.get(Candidate, record.candidate_id)
    if getattr(user, "guest", False):
        if user.interview_id == record.id and candidate and user.id == candidate.id:
            return "candidate"
        raise HTTPException(404, "Interview session not found")
    account_id = record.candidate_user_id or (candidate.user_id if candidate else None)
    if user.role == "candidate" and account_id == user.id:
        return "candidate"
    raise HTTPException(404, "Interview session not found")


def session_for(db, session_id, user, lock=False):
    if user.role not in {"interviewer", "candidate"}:
        raise HTTPException(403, "Interview participant access required")
    query = select(Interview).where(Interview.id == session_id)
    record = db.scalar(query.with_for_update() if lock else query)
    if not record:
        raise HTTPException(404, "Interview session not found")
    role = participant_role(db, record, user)
    return record, role


def session_read(db, record, role):
    job, candidate = db.get(Job, record.job_id), db.get(Candidate, record.candidate_id)
    provider = get_settings().interview_transcription_provider
    consent = {speaker: {**value, "enabled": bool(value.get("enabled") and value.get("provider", "local") == provider)}
               for speaker, value in (record.transcription_consent or {}).items()}
    return {"id": record.id, "job_id": record.job_id, "candidate_id": record.candidate_id,
            "synthetic": record.synthetic, "job_title": job.title, "candidate_name": candidate.full_name, "scheduled_at": record.scheduled_at,
            "created_at": record.created_at,
            "transcription_consent": consent, "server_now": datetime.now(timezone.utc), "status": record.status, "started_at": record.started_at, "ended_at": record.ended_at,
            "interviewer_joined_at": record.interviewer_joined_at, "candidate_joined_at": record.candidate_joined_at,
            "candidate_account_linked": bool(record.candidate_user_id or candidate.user_id), "role": role, "cv_id": record.cv_id,
            "transcription_provider": get_settings().interview_transcription_provider}


def candidate_cv(db, candidate):
    linked = db.scalar(select(ApplicationCV).join(JobApplication).where(
        JobApplication.candidate_id == candidate.id, ApplicationCV.job_id == candidate.job_id))
    if linked:
        return linked
    previous = db.scalar(select(ApplicationCV).join(Interview, Interview.cv_id == ApplicationCV.id).where(
        Interview.candidate_id == candidate.id, ApplicationCV.job_id == candidate.job_id,
        ApplicationCV.application_id.is_(None)).order_by(Interview.created_at.desc(), Interview.id.desc()).limit(1))
    if previous:
        return previous
    matches = db.scalars(select(ApplicationCV).where(ApplicationCV.job_id == candidate.job_id,
        ApplicationCV.application_id.is_(None),
        func.lower(func.trim(ApplicationCV.screening_contact["email"].as_string())) == candidate.email.strip().lower()).limit(2)).all()
    return matches[0] if len(matches) == 1 else None


@router.get("/candidate-cv/{candidate_id}")
def resolve_candidate_cv(candidate_id: UUID, user: CurrentUser, db: Database):
    if user.role != "interviewer":
        raise HTTPException(403, "Interviewer access required")
    candidate = db.get(Candidate, candidate_id)
    if not candidate:
        raise HTTPException(404, "Candidate not found")
    owned_job(db, candidate.job_id, user.id)
    cv = candidate_cv(db, candidate)
    return {"cv_id": cv.id if cv else None, "filename": cv.filename if cv else None}


@router.get("")
def list_sessions(user: CurrentUser, db: Database, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    if user.role not in {"interviewer", "candidate"}:
        raise HTTPException(403, "Interview participant access required")
    scope = Job.owner_id == user.id if user.role == "interviewer" else or_(Interview.candidate_user_id == user.id, and_(Interview.candidate_user_id.is_(None), Candidate.user_id == user.id))
    records = db.scalars(select(Interview).join(Job).join(Candidate, Candidate.id == Interview.candidate_id).where(scope).order_by(Interview.created_at.desc(), Interview.id.desc()).offset(offset).limit(limit)).all()
    return [session_read(db, record, user.role) for record in records]


@router.post("", status_code=201)
def create_session(payload: SessionCreate, user: CurrentUser, db: Database):
    if user.role != "interviewer":
        raise HTTPException(403, "Interviewer access required")
    job = owned_job(db, payload.job_id, user.id)
    from app.modules.scheduling.service import schedule_times
    scheduled_at = schedule_times(db, payload.scheduled_at, 1, payload.interval_minutes, payload.calendar_version)[0]
    candidate = db.get(Candidate, payload.candidate_id)
    if not candidate or candidate.job_id != job.id:
        raise HTTPException(422, "Candidate must belong to the selected job")
    cv = db.get(ApplicationCV, payload.cv_id) if payload.cv_id else candidate_cv(db, candidate)
    if payload.cv_id and (not cv or cv.job_id != job.id):
        raise HTTPException(422, "CV must belong to the selected job")
    if cv and cv.application_id:
        application = db.get(JobApplication, cv.application_id)
        if not application or application.candidate_id != candidate.id:
            raise HTTPException(422, "The CV application belongs to another candidate")
    if db.scalar(select(Interview.id).where(Interview.job_id == job.id, Interview.candidate_id == candidate.id, Interview.scheduled_at == scheduled_at)):
        raise HTTPException(409, "This candidate already has a session at the selected time")
    record = Interview(job_id=job.id, candidate_id=candidate.id, scheduled_at=scheduled_at,
                       candidate_user_id=candidate.user_id, cv_id=cv.id if cv else None)
    db.add(record)
    db.commit()
    return session_read(db, record, "interviewer")


class BulkSessions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_id: UUID
    candidate_ids: list[UUID] = Field(min_length=1, max_length=MAX_SCHEDULING_CANDIDATES)
    scheduled_at: AwareDatetime
    interval_minutes: int = Field(default=30, ge=5, le=240)
    calendar_version: int | None = Field(default=None, ge=0)

    @field_validator("scheduled_at")
    @classmethod
    def future(cls, value):
        if value <= datetime.now(timezone.utc):
            raise ValueError("Choose a future interview time")
        return value.astimezone(timezone.utc)


@router.post("/bulk", status_code=201)
def bulk_sessions(payload: BulkSessions, user: CurrentUser, db: Database):
    if user.role != "interviewer":
        raise HTTPException(403, "Interviewer access required")
    job = owned_job(db, payload.job_id, user.id)
    if len(set(payload.candidate_ids)) != len(payload.candidate_ids):
        raise HTTPException(422, "Choose unique candidates")
    candidates = {row.id: row for row in db.scalars(select(Candidate).where(Candidate.id.in_(payload.candidate_ids), Candidate.job_id == job.id))}
    if len(candidates) != len(payload.candidate_ids):
        raise HTTPException(422, "Every candidate must belong to the selected job")
    SessionCreate(job_id=job.id, candidate_id=payload.candidate_ids[0], scheduled_at=payload.scheduled_at)
    records = []
    from app.modules.scheduling.service import schedule_times
    slots = schedule_times(db, payload.scheduled_at, len(payload.candidate_ids), payload.interval_minutes, payload.calendar_version)
    for index, candidate_id in enumerate(payload.candidate_ids):
        candidate = candidates[candidate_id]
        scheduled_at = slots[index]
        if db.scalar(select(Interview.id).where(Interview.job_id == job.id, Interview.candidate_id == candidate.id, Interview.scheduled_at == scheduled_at)):
            raise HTTPException(409, "A selected candidate already has a session at that appointment time")
        cv = candidate_cv(db, candidate)
        record = Interview(job_id=job.id, candidate_id=candidate.id, scheduled_at=scheduled_at, candidate_user_id=candidate.user_id, cv_id=cv.id if cv else None)
        db.add(record)
        records.append(record)
    db.commit()
    return [session_read(db, record, "interviewer") for record in records]


class DeleteSessions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_id: UUID
    session_ids: list[UUID] = Field(min_length=1, max_length=1000)


async def remove_sessions(db, records):
    identifiers = [record.id for record in records]
    candidates = {record.candidate_id for record in records}
    for record in records:
        db.delete(record)
    db.flush()
    remaining = set(db.scalars(select(Interview.candidate_id).where(Interview.candidate_id.in_(candidates))))
    if candidates - remaining:
        db.execute(delete(InterviewIdentityReference).where(InterviewIdentityReference.candidate_id.in_(candidates - remaining)))
    db.commit()
    from app.modules.interviews.signaling import close_session_connections
    await asyncio.gather(*(close_session_connections(identifier) for identifier in identifiers))


@router.delete("/bulk", status_code=204)
async def delete_sessions(payload: DeleteSessions, user: CurrentUser, db: Database):
    if user.role != "interviewer":
        raise HTTPException(403, "Only the interviewer can delete sessions")
    if len(set(payload.session_ids)) != len(payload.session_ids):
        raise HTTPException(422, "Choose unique sessions")
    owned_job(db, payload.job_id, user.id)
    records = db.scalars(select(Interview).where(Interview.job_id == payload.job_id,
        Interview.id.in_(payload.session_ids)).order_by(Interview.id).with_for_update()).all()
    if len(records) != len(payload.session_ids):
        raise HTTPException(404, "Every selected session must belong to this job")
    await remove_sessions(db, records)


@router.get("/{session_id}")
def read_session(session_id: UUID, user: CurrentUser, db: Database):
    record, role = session_for(db, session_id, user)
    return session_read(db, record, role)


@router.delete("/{session_id}", status_code=204)
async def delete_session(session_id: UUID, user: CurrentUser, db: Database):
    if user.role != "interviewer":
        raise HTTPException(403, "Only the interviewer can delete a session")
    snapshot = db.get(Interview, session_id)
    if not snapshot:
        raise HTTPException(404, "Interview session not found")
    owned_job(db, snapshot.job_id, user.id)
    record = db.scalar(select(Interview).where(Interview.id == session_id).with_for_update())
    if not record:
        raise HTTPException(404, "Interview session not found")
    await remove_sessions(db, [record])


@router.post("/{session_id}/join")
def join_session(session_id: UUID, user: CurrentUser, db: Database):
    record, role = session_for(db, session_id, user, True)
    if record.status == "completed":
        raise HTTPException(409, "This interview has ended")
    if role == "candidate" and record.candidate_user_id is None and not getattr(user, "guest", False):
        record.candidate_user_id = user.id
    field = role + "_joined_at"
    if getattr(record, field) is None:
        setattr(record, field, datetime.now(timezone.utc))
    db.commit()
    return session_read(db, record, role)


@router.post("/{session_id}/start")
def start_session(session_id: UUID, user: CurrentUser, db: Database):
    record, role = session_for(db, session_id, user, True)
    if role != "interviewer":
        raise HTTPException(403, "Only the interviewer can start the session")
    if record.status == "completed":
        raise HTTPException(409, "This interview has ended")
    if not record.interviewer_joined_at or not record.candidate_joined_at:
        raise HTTPException(409, "Both participants must join before starting")
    if record.status == "scheduled":
        record.status, record.started_at = "in_progress", datetime.now(timezone.utc)
    db.commit()
    return session_read(db, record, role)


@router.post("/{session_id}/end")
async def end_session(session_id: UUID, user: CurrentUser, db: Database):
    record, role = session_for(db, session_id, user, True)
    if role != "interviewer":
        raise HTTPException(403, "Only the interviewer can end the session")
    if record.status != "completed":
        record.status, record.ended_at = "completed", datetime.now(timezone.utc)
    db.commit()
    from app.modules.interviews.signaling import close_session_connections
    await close_session_connections(session_id)
    return session_read(db, record, role)
