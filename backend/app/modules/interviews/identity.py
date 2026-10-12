import math
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from app.modules.auth.dependencies import CurrentUser, Database
from app.modules.applications.models import ApplicationCV
from app.modules.candidates.models import Candidate
from app.modules.jobs.models import Job
from app.modules.screening.models import ScoringBatch, ScoringItem
from app.modules.interviews.models import Interview, InterviewIdentityReference
from app.modules.interviews.sessions import candidate_cv, session_for
from app.modules.interviews.identity_store import decrypt_descriptor, encrypt_descriptor

router = APIRouter(prefix="/api/v1/interview-sessions", tags=["Optional candidate identity"])
THRESHOLD = 0.85


class Descriptor(BaseModel):
    model_config = ConfigDict(extra="forbid")
    descriptor: list[float] = Field(min_length=256, max_length=256)
    model: Literal["mobileface-256-v1"] = "mobileface-256-v1"

    @field_validator("descriptor")
    @classmethod
    def bounded_vector(cls, value):
        if any(not math.isfinite(number) or abs(number) > 100 for number in value):
            raise ValueError("Invalid face descriptor")
        norm = math.sqrt(sum(number * number for number in value))
        if not 0.001 <= norm <= 1000:
            raise ValueError("Invalid face descriptor")
        return [number / norm for number in value]


class Enrollment(Descriptor):
    consent: bool = Field(strict=True)

    @field_validator("consent")
    @classmethod
    def explicit_consent(cls, value):
        if not value:
            raise ValueError("Explicit consent is required")
        return value


class Observation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Literal["no_face", "multiple_faces", "camera_off", "model_unavailable"]


def aware(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def candidate_session(db, session_id, user, lock=True):
    record, role = session_for(db, session_id, user, lock)
    if role != "candidate":
        raise HTTPException(403, "Only the candidate can consent or provide a face descriptor")
    candidate = db.scalar(select(Candidate).where(Candidate.id == record.candidate_id).with_for_update())
    if candidate.user_id != user.id:
        raise HTTPException(409, "The candidate account association has changed")
    return record


def clear_matches(db, candidate_id):
    for item in db.scalars(select(Interview).where(Interview.candidate_id == candidate_id)):
        item.identity_result = None


def reference_for(db, record):
    reference = db.scalar(select(InterviewIdentityReference).where(InterviewIdentityReference.candidate_id == record.candidate_id))
    candidate = db.get(Candidate, record.candidate_id)
    if not reference or reference.user_id != candidate.user_id or reference.user_id != (record.candidate_user_id or candidate.user_id):
        return None
    return reference if aware(reference.expires_at) > datetime.now(timezone.utc) else None


def read_identity(db, record, role):
    reference = reference_for(db, record)
    result = record.identity_result or {}
    fresh = result.get("at") and (datetime.now(timezone.utc) - datetime.fromisoformat(result["at"])).total_seconds() <= 60
    state = result.get("state", "unknown") if fresh and reference and record.status != "completed" else "unknown"
    response = {"state": state, "similarity": result.get("similarity") if fresh and reference else None,
                "reason": result.get("reason", "not_checked") if fresh and reference else "not_checked",
                "threshold": THRESHOLD, "enrolled": bool(reference),
                "reference_expires_at": reference.expires_at if reference else None, "profile": None}
    if role == "interviewer":
        candidate = db.get(Candidate, record.candidate_id)
        cv = db.get(ApplicationCV, record.cv_id) if record.cv_id else candidate_cv(db, candidate)
        job = db.get(Job, record.job_id)
        score = db.scalar(select(ScoringItem).join(ScoringBatch).where(
            ScoringItem.cv_id == cv.id if cv else False, ScoringItem.status == "ready",
            ScoringBatch.job_id == record.job_id, ScoringBatch.job_version == job.current_version,
            ScoringItem.cv_revision == cv.screening_revision if cv else False
        ).order_by(ScoringItem.created_at.desc(), ScoringItem.id.desc()).limit(1)) if cv else None
        result = (score.result or {}) if score and job.approved_version == job.current_version else {}
        response["profile"] = {"name": candidate.full_name, "email": candidate.email,
            "cv_filename": cv.filename if cv else None, "summary": cv.profile or {} if cv else {},
            "experience": (cv.profile or {}).get("experience") if cv else None,
            "skills": (cv.profile or {}).get("skills") if cv else None, "pre_interview_score": result.get("total_score"),
            "areas_to_probe": [{"area": key.replace("_", " "), "reason": value.get("reason")} for key, value in result.get("dimensions", {}).items() if value.get("score", 100) < 75]}
    return response


@router.get("/{session_id}/identity")
def get_identity(session_id: UUID, user: CurrentUser, db: Database):
    record, role = session_for(db, session_id, user)
    return read_identity(db, record, role)


@router.post("/{session_id}/identity/reference", status_code=201)
def enroll(session_id: UUID, payload: Enrollment, user: CurrentUser, db: Database):
    record = candidate_session(db, session_id, user)
    if record.status == "completed":
        raise HTTPException(409, "The interview has ended")
    now = datetime.now(timezone.utc)
    try:
        encrypted = encrypt_descriptor(payload.descriptor)
    except (OSError, ValueError):
        raise HTTPException(503, "Private identity storage is unavailable") from None
    reference = db.scalar(select(InterviewIdentityReference).where(InterviewIdentityReference.candidate_id == record.candidate_id))
    if not reference:
        reference = InterviewIdentityReference(candidate_id=record.candidate_id, user_id=user.id)
        db.add(reference)
    reference.user_id, reference.encrypted_descriptor = user.id, encrypted
    reference.consented_at, reference.expires_at = now, now + timedelta(days=30)
    clear_matches(db, record.candidate_id)
    db.commit()
    return read_identity(db, record, "candidate")


@router.delete("/{session_id}/identity/reference", status_code=204)
def withdraw(session_id: UUID, user: CurrentUser, db: Database):
    record = candidate_session(db, session_id, user)
    reference = db.scalar(select(InterviewIdentityReference).where(InterviewIdentityReference.candidate_id == record.candidate_id))
    if reference and reference.user_id == user.id:
        db.delete(reference)
    clear_matches(db, record.candidate_id)
    db.commit()


@router.post("/{session_id}/identity/check")
def check_identity(session_id: UUID, payload: Descriptor, user: CurrentUser, db: Database):
    record = candidate_session(db, session_id, user)
    if record.status == "completed" or not record.candidate_joined_at:
        raise HTTPException(409, "Join an active room before checking identity")
    reference = reference_for(db, record)
    if not reference:
        raise HTTPException(409, "Consent and enroll a reference before checking identity")
    try:
        saved = Descriptor(descriptor=decrypt_descriptor(reference.encrypted_descriptor)).descriptor
        similarity = max(-1.0, min(1.0, sum(a * b for a, b in zip(saved, payload.descriptor))))
        result = {"state": "matched" if similarity >= THRESHOLD else "unknown",
                  "reason": "reference_match" if similarity >= THRESHOLD else "low_similarity", "similarity": round(similarity, 4)}
    except Exception:
        result = {"state": "unknown", "reason": "reference_unavailable", "similarity": None}
    record.identity_result = {**result, "at": datetime.now(timezone.utc).isoformat()}
    db.commit()
    return read_identity(db, record, "candidate")


@router.post("/{session_id}/identity/unknown")
def unknown_identity(session_id: UUID, payload: Observation, user: CurrentUser, db: Database):
    record = candidate_session(db, session_id, user)
    record.identity_result = {"state": "unknown", "reason": payload.reason, "similarity": None, "at": datetime.now(timezone.utc).isoformat()}
    db.commit()
    return read_identity(db, record, "candidate")
