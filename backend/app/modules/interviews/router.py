from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.candidates.models import Candidate
from app.modules.interviews.models import Interview
from app.modules.interviews.schemas import InterviewCreate, InterviewRead
from app.modules.jobs.models import Job

router = APIRouter(prefix="/interviews", tags=["Interviews"])
Database = Annotated[Session, Depends(get_db)]


@router.get("", response_model=list[InterviewRead])
def list_interviews(db: Database, job_id: UUID | None = None, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    query = select(Interview).order_by(Interview.scheduled_at, Interview.id)
    if job_id:
        query = query.where(Interview.job_id == job_id)
    return db.scalars(query.offset(offset).limit(limit)).all()


@router.post("", response_model=InterviewRead, status_code=201)
def create_interview(payload: InterviewCreate, db: Database):
    if not db.get(Job, payload.job_id):
        raise HTTPException(404, "Job not found")
    candidate = db.get(Candidate, payload.candidate_id)
    if not candidate:
        raise HTTPException(404, "Candidate not found")
    if candidate.job_id != payload.job_id:
        raise HTTPException(422, "Candidate must belong to the selected job")
    interview = Interview(**payload.model_dump())
    db.add(interview)
    db.commit()
    db.refresh(interview)
    return interview


@router.get("/{interview_id}", response_model=InterviewRead)
def get_interview(interview_id: UUID, db: Database):
    interview = db.get(Interview, interview_id)
    if not interview:
        raise HTTPException(404, "Interview not found")
    return interview
