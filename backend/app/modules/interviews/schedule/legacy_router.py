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

from app.shared.auth.dependencies import CurrentUser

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
    from app.modules.interviews.schedule.router import SessionCreate, create_session
    value = create_session(SessionCreate(**payload.model_dump()), user, db)
    return db.get(Interview, value["id"])


@router.get("/{interview_id}", response_model=InterviewRead)
def get_interview(interview_id: UUID, user: CurrentUser, db: Database):
    interview = db.scalar(select(Interview).join(Job).where(Interview.id == interview_id, Job.owner_id == user.id))
    if not interview:
        raise HTTPException(404, "Interview not found")
    return interview
