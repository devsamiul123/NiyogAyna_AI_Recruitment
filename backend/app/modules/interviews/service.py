from datetime import datetime, timezone
from fastapi import HTTPException
from sqlalchemy import func, select
from app.core.config import get_settings
from app.integrations.assemblyai import TRANSCRIPTION_PROVIDER
from app.shared.applications.models import ApplicationCV, JobApplication
from app.modules.candidates.models import Candidate
from app.modules.interviews.models import Interview
from app.modules.jobs.models import Job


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

def both_consented(record):
    consent = record.transcription_consent or {}
    return all(consent.get(role, {}).get("enabled") and consent.get(role, {}).get("provider") == TRANSCRIPTION_PROVIDER
               for role in ["interviewer", "candidate"])


def session_read(db, record, role):
    job, candidate = db.get(Job, record.job_id), db.get(Candidate, record.candidate_id)
    provider = TRANSCRIPTION_PROVIDER
    consent = {speaker: {**value, "enabled": bool(value.get("enabled") and value.get("provider", "local") == provider)}
               for speaker, value in (record.transcription_consent or {}).items()}
    return {"id": record.id, "job_id": record.job_id, "candidate_id": record.candidate_id,
            "synthetic": record.synthetic, "job_title": job.title, "candidate_name": candidate.full_name, "scheduled_at": record.scheduled_at,
            "created_at": record.created_at,
            "transcription_consent": consent, "server_now": datetime.now(timezone.utc), "status": record.status, "started_at": record.started_at, "ended_at": record.ended_at,
            "interviewer_joined_at": record.interviewer_joined_at, "candidate_joined_at": record.candidate_joined_at,
            "candidate_account_linked": bool(record.candidate_user_id or candidate.user_id), "role": role, "cv_id": record.cv_id,
            "transcription_provider": TRANSCRIPTION_PROVIDER,
            "transcription_configured": bool(get_settings().assemblyai_api_key.get_secret_value().strip())}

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
