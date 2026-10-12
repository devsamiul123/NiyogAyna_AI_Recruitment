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

from app.modules.auth.dependencies import CurrentUser

router = APIRouter(prefix="/interviews", tags=["Interviews"])
Database = Annotated[Session, Depends(get_db)]


@router.get("", response_model=list[InterviewRead])
def list_interviews(user: CurrentUser, db: Database, job_id: UUID | None = None, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    query = select(Interview).join(Job).where(Job.owner_id == user.id).order_by(Interview.scheduled_at, Interview.id)
    if job_id:
        query = query.where(Interview.job_id == job_id)
    return db.scalars(query.offset(offset).limit(limit)).all()


@router.post("", response_model=InterviewRead, status_code=201)
def create_interview(payload: InterviewCreate, user: CurrentUser, db: Database):
    if not db.scalar(select(Job.id).where(Job.id == payload.job_id, Job.owner_id == user.id)):
        raise HTTPException(404, "Job not found")
    candidate = db.get(Candidate, payload.candidate_id)
    if not candidate:
        raise HTTPException(404, "Candidate not found")
    if candidate.job_id != payload.job_id:
        raise HTTPException(422, "Candidate must belong to the selected job")
    interview = Interview(**payload.model_dump(), candidate_user_id=candidate.user_id)
    db.add(interview)
    db.commit()
    db.refresh(interview)
    return interview


@router.get("/{interview_id}", response_model=InterviewRead)
def get_interview(interview_id: UUID, user: CurrentUser, db: Database):
    interview = db.scalar(select(Interview).join(Job).where(Interview.id == interview_id, Job.owner_id == user.id))
    if not interview:
        raise HTTPException(404, "Interview not found")
    return interview
