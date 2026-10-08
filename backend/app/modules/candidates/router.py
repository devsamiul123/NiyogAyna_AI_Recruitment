from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.candidates.models import Candidate
from app.modules.candidates.schemas import CandidateCreate, CandidateRead
from app.modules.jobs.models import Job
from app.modules.auth.models import User
from app.modules.auth.dependencies import CurrentUser

router = APIRouter(prefix="/candidates", tags=["Candidates"])
Database = Annotated[Session, Depends(get_db)]


@router.get("", response_model=list[CandidateRead])
def list_candidates(user: CurrentUser, db: Database, job_id: UUID | None = None, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    query = select(Candidate).join(Job).where(Job.owner_id == user.id).order_by(Candidate.created_at.desc(), Candidate.id)
    if job_id:
        query = query.where(Candidate.job_id == job_id)
    return db.scalars(query.offset(offset).limit(limit)).all()


@router.post("", response_model=CandidateRead, status_code=201)
def create_candidate(payload: CandidateCreate, user: CurrentUser, db: Database):
    if not db.scalar(select(Job.id).where(Job.id == payload.job_id, Job.owner_id == user.id)):
        raise HTTPException(404, "Job not found")
    values = payload.model_dump()
    if payload.user_id:
        account = db.get(User, payload.user_id)
        if not account or account.role != "candidate":
            raise HTTPException(422, "Choose a candidate account")
        values.update(email=account.email, full_name=account.full_name)
    candidate = Candidate(**values)
    db.add(candidate)
    db.commit()
    db.refresh(candidate)
    return candidate


@router.get("/{candidate_id}", response_model=CandidateRead)
def get_candidate(candidate_id: UUID, user: CurrentUser, db: Database):
    candidate = db.scalar(select(Candidate).join(Job).where(Candidate.id == candidate_id, Job.owner_id == user.id))
    if not candidate:
        raise HTTPException(404, "Candidate not found")
    return candidate
