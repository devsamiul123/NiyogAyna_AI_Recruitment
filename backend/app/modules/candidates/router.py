from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.candidates.models import Candidate
from app.modules.candidates.schemas import CandidateCreate, CandidateRead
from app.modules.jobs.models import Job

router = APIRouter(prefix="/candidates", tags=["Candidates"])
Database = Annotated[Session, Depends(get_db)]


@router.get("", response_model=list[CandidateRead])
def list_candidates(db: Database, job_id: UUID | None = None, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    query = select(Candidate).order_by(Candidate.created_at.desc(), Candidate.id)
    if job_id:
        query = query.where(Candidate.job_id == job_id)
    return db.scalars(query.offset(offset).limit(limit)).all()


@router.post("", response_model=CandidateRead, status_code=201)
def create_candidate(payload: CandidateCreate, db: Database):
    if not db.get(Job, payload.job_id):
        raise HTTPException(404, "Job not found")
    candidate = Candidate(**payload.model_dump())
    db.add(candidate)
    db.commit()
    db.refresh(candidate)
    return candidate


@router.get("/{candidate_id}", response_model=CandidateRead)
def get_candidate(candidate_id: UUID, db: Database):
    candidate = db.get(Candidate, candidate_id)
    if not candidate:
        raise HTTPException(404, "Candidate not found")
    return candidate
