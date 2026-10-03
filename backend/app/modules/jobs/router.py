from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.jobs.models import Job
from app.modules.jobs.schemas import JobCreate, JobRead

router = APIRouter(prefix="/jobs", tags=["Jobs"])
Database = Annotated[Session, Depends(get_db)]


@router.get("", response_model=list[JobRead])
def list_jobs(db: Database, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    return db.scalars(select(Job).order_by(Job.created_at.desc(), Job.id).offset(offset).limit(limit)).all()


@router.post("", response_model=JobRead, status_code=201)
def create_job(payload: JobCreate, db: Database):
    job = Job(**payload.model_dump())
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


@router.get("/{job_id}", response_model=JobRead)
def get_job(job_id: UUID, db: Database):
    job = db.get(Job, job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return job
