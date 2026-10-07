from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from uuid import UUID
from app.core.logging import log_event
from app.modules.admin.schemas import CandidateAccountUpdate, JobOwnerUpdate
from app.modules.auth.deletion import delete_account
from app.modules.auth.accounts import AccountExistsError, create_account
from app.modules.auth.dependencies import CurrentUser, Database, require_admin
from app.modules.auth.models import User
from app.modules.auth.schemas import StaffCreate, UserRead
from app.modules.jobs.models import Job
from app.modules.jobs.schemas import JobRead
from app.modules.candidates.models import Candidate
from app.modules.candidates.schemas import CandidateRead

router = APIRouter(prefix="/api/v1/admin", tags=["Admin"], dependencies=[Depends(require_admin)])

@router.get("/users", response_model=list[UserRead])
def list_users(db: Database, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    return db.scalars(select(User).order_by(User.created_at.desc(), User.id).offset(offset).limit(limit)).all()

@router.post("/users", response_model=UserRead, status_code=201)
def create_user(payload: StaffCreate, db: Database):
    try:
        return create_account(db, payload, payload.role)
    except AccountExistsError as exc:
        raise HTTPException(409, str(exc)) from None

@router.delete("/users/{user_id}", status_code=204)
def delete_user(user_id: UUID, user: CurrentUser, db: Database):
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(404, "Account not found")
    if target.id == user.id:
        raise HTTPException(409, "You cannot delete your current admin account")
    delete_account(db, target)

@router.get("/jobs", response_model=list[JobRead])
def list_jobs(db: Database, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    return db.scalars(select(Job).order_by(Job.created_at.desc(), Job.id).offset(offset).limit(limit)).all()

@router.patch("/jobs/{job_id}/owner", response_model=JobRead)
def assign_job(job_id: UUID, payload: JobOwnerUpdate, db: Database):
    job = db.get(Job, job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    if job.generation_status in {"queued", "running", "retry_wait"}:
        raise HTTPException(409, "Wait for generation to finish before changing the job owner")
    if payload.owner_id:
        account = db.get(User, payload.owner_id)
        if not account or account.role != "interviewer":
            raise HTTPException(422, "Choose an interviewer account")
    job.owner_id = payload.owner_id
    db.commit()
    db.refresh(job)
    log_event("ACCOUNT", "job_owner_assigned")
    return job

@router.get("/candidates", response_model=list[CandidateRead])
def list_candidates(db: Database, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    return db.scalars(select(Candidate).order_by(Candidate.created_at.desc(), Candidate.id).offset(offset).limit(limit)).all()

@router.patch("/candidates/{candidate_id}/account", response_model=CandidateRead)
def assign_candidate(candidate_id: UUID, payload: CandidateAccountUpdate, db: Database):
    candidate = db.get(Candidate, candidate_id)
    if not candidate:
        raise HTTPException(404, "Candidate not found")
    if payload.user_id:
        account = db.get(User, payload.user_id)
        if not account or account.role != "candidate":
            raise HTTPException(422, "Choose a candidate account")
        candidate.email, candidate.full_name = account.email, account.full_name
    candidate.user_id = payload.user_id
    db.commit()
    db.refresh(candidate)
    log_event("ACCOUNT", "candidate_account_assigned")
    return candidate
