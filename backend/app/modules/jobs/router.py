from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.jobs.models import Job
from app.modules.jobs.schemas import JobCreate, JobRead, JobSummary
from app.modules.auth.dependencies import CurrentUser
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
    db.commit()
    db.refresh(job)
    return job

@router.patch("/{job_id}", response_model=JobRead)
def update_job(job_id: UUID, payload: JobCreate, user: CurrentUser, db: Database):
    job = db.get(Job, job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    if job.owner_id != user.id:
        raise HTTPException(403, "Only the owning interviewer can edit this job")
    if job.requirements is not None:
        raise HTTPException(409, "Generated sections require versioned editing; basic text editing is unavailable")
    job.title, job.description = payload.title, payload.description
    db.commit()
    db.refresh(job)
    log_event("ACCOUNT", "job_updated")
    return job


@router.get("/{job_id}", response_model=JobRead)
def get_job(job_id: UUID, user: CurrentUser, db: Database):
    job = db.get(Job, job_id)
    if not job or job.requirements is not None and job.owner_id != user.id:
        raise HTTPException(404, "Job not found")
    return job
