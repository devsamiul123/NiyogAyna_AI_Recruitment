from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.jobs.models import Job, JobVersion, JobManualUpdate
from app.modules.jobs.schemas import JobCreate, JobRead, JobSummary, JobUpdate, VersionAction, WeightsUpdate, ScoreWeights
from app.modules.jobs.service import advance_version, check_version, delete_job_records, ensure_idle, ensure_saved_version, owned_job
from app.modules.jobs.workspace.service import record_action
from app.shared.auth.dependencies import CurrentUser
from app.core.logging import log_event

router = APIRouter(prefix="/jobs", tags=["Jobs"])
Database = Annotated[Session, Depends(get_db)]


@router.get("", response_model=list[JobSummary])
def list_jobs(user: CurrentUser, db: Database, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    return db.scalars(select(Job).where(Job.owner_id == user.id).order_by(Job.created_at.desc(), Job.id).offset(offset).limit(limit)).all()


@router.post("", response_model=JobRead, status_code=201)
def create_job(payload: JobCreate, user: CurrentUser, db: Database):
    job = Job(owner_id=user.id, **payload.model_dump())
    db.add(job)
    db.flush()
    ensure_saved_version(db, job)
    db.commit()
    db.refresh(job)
    return job

@router.patch("/{job_id}", response_model=JobRead)
def update_job(job_id: UUID, payload: JobUpdate, user: CurrentUser, db: Database):
    job = db.scalar(select(Job).where(Job.id == job_id).with_for_update())
    if not job:
        raise HTTPException(404, "Job not found")
    if job.owner_id != user.id:
        raise HTTPException(403, "Only the owning interviewer can edit this job")
    if payload.base_version is not None or job.requirements is not None:
        check_version(job, payload.base_version)
    if job.requirements is not None and not job.current_version:
        raise HTTPException(409, "Generate a saved draft before editing")
    ensure_saved_version(db, job)
    if job.title == payload.title and job.description == payload.description:
        db.commit()
        return job
    base_version = job.current_version
    job.title, job.description = payload.title, payload.description
    job.jd_details = None
    advance_version(db, job)
    db.add(JobManualUpdate(job_id=job.id, version=job.current_version, base_version=base_version,
                           message="Manual update", created_at=datetime.now(timezone.utc)))
    db.commit()
    db.refresh(job)
    log_event("ACCOUNT", "job_updated")
    return job


@router.delete("/{job_id}", status_code=204)
def delete_job(job_id: UUID, payload: VersionAction, user: CurrentUser, db: Database):
    job = owned_job(db, job_id, user.id)
    check_version(job, payload.base_version)
    delete_job_records(db, job)
    db.commit()
    log_event("ACCOUNT", "job_deleted")
    return Response(status_code=204)


@router.put("/{job_id}/weights", response_model=JobRead)
def update_weights(job_id: UUID, payload: WeightsUpdate, user: CurrentUser, db: Database):
    job = owned_job(db, job_id, user.id)
    check_version(job, payload.base_version)
    if not job.description.strip():
        raise HTTPException(409, "Save a JD before configuring score weights")
    ensure_saved_version(db, job)
    weights = payload.score_weights.model_dump()
    if weights != job.score_weights:
        job.score_weights = weights
        advance_version(db, job)
        record_action(db, job, "weights", "Score weights updated")
    db.commit()
    return job


@router.post("/{job_id}/approve", response_model=JobRead)
def approve(job_id: UUID, payload: VersionAction, user: CurrentUser, db: Database):
    job = owned_job(db, job_id, user.id)
    check_version(job, payload.base_version)
    ensure_idle(db, job)
    if not job.description.strip() or not job.score_weights:
        raise HTTPException(409, "Save the JD and valid score weights before approval")
    if db.scalar(select(JobVersion.id).where(JobVersion.job_id == job.id, JobVersion.status == "pending").limit(1)):
        raise HTTPException(409, "Accept or reject pending revisions before approval")
    ScoreWeights.model_validate(job.score_weights)
    ensure_saved_version(db, job)
    job.approved_version, job.approved_at = job.current_version, datetime.now(timezone.utc)
    record_action(db, job, "approval", "Job description approved")
    db.commit()
    log_event("ACCOUNT", "job_approved")
    return job


@router.get("/{job_id}", response_model=JobRead)
def get_job(job_id: UUID, user: CurrentUser, db: Database):
    job = db.get(Job, job_id)
    if not job or job.requirements is not None and job.owner_id != user.id:
        raise HTTPException(404, "Job not found")
    return job
