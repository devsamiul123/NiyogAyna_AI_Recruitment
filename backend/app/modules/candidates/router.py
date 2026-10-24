import asyncio
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session
from pydantic import BaseModel, ConfigDict, Field

from app.db.session import get_db
from app.modules.candidates.models import Candidate
from app.modules.candidates.schemas import CandidateRead
from app.modules.jobs.models import Job
from app.shared.auth.dependencies import CurrentUser

router = APIRouter(prefix="/candidates", tags=["Candidates"])
Database = Annotated[Session, Depends(get_db)]


class DeleteCandidates(BaseModel):
    model_config = ConfigDict(extra="forbid")
    candidate_ids: list[UUID] = Field(min_length=1, max_length=100)


@router.delete("", status_code=204)
async def remove_candidates(payload: DeleteCandidates, user: CurrentUser, db: Database):
    if len(set(payload.candidate_ids)) != len(payload.candidate_ids):
        raise HTTPException(422, "Choose unique candidates")
    from app.modules.candidates.service import delete_candidates
    from app.modules.interviews.room.signaling import close_session_connections
    sessions = delete_candidates(db, payload.candidate_ids, user.id)
    await asyncio.gather(*(close_session_connections(identifier) for identifier in sessions))


@router.get("", response_model=list[CandidateRead])
def list_candidates(user: CurrentUser, db: Database, job_id: UUID | None = None, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    query = select(Candidate).join(Job).where(Job.owner_id == user.id).order_by(Candidate.created_at.desc(), Candidate.id)
    if job_id:
        query = query.where(Candidate.job_id == job_id)
    return db.scalars(query.offset(offset).limit(limit)).all()


@router.get("/directory")
def candidate_directory(user: CurrentUser, db: Database, job_id: UUID | None = None, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    from app.modules.interviews.models import Interview
    from app.shared.applications.models import JobApplication, ApplicationCV
    from app.modules.cv_workspace.screening.service import current_matches, match_read, ranking
    if user.role != "interviewer":
        raise HTTPException(403, "Interviewer access required")
    jobs = {job.id: job for job in db.scalars(select(Job).where(Job.owner_id == user.id))}
    if job_id and job_id not in jobs:
        raise HTTPException(404, "Job not found")
    candidates = db.scalars(select(Candidate).where(Candidate.job_id.in_(jobs)).order_by(Candidate.full_name, Candidate.id)).all()
    groups, membership = {}, {}
    for candidate in candidates:
        key = str(candidate.user_id or candidate.id)
        row = groups.setdefault(key, {"id": key, "full_name": candidate.full_name, "email": candidate.email, "job_ids": [], "candidate_ids": [], "applications": 0, "eligible_jobs": 0, "appointed": 0, "participated": 0, "score": None})
        if not job_id or candidate.job_id == job_id:
            row["candidate_ids"].append(str(candidate.id))
        row["job_ids"].append(str(candidate.job_id))
        membership[candidate.id] = row
    applications = db.scalars(select(JobApplication).where(JobApplication.job_id.in_(jobs))).all()
    by_cv = {}
    for application in applications:
        if application.candidate_id in membership:
            membership[application.candidate_id]["applications"] += 1
            by_cv[application.id] = membership[application.candidate_id]
    for interview in db.scalars(select(Interview).where(Interview.job_id.in_(jobs), Interview.synthetic.is_(False))):
        row = membership.get(interview.candidate_id)
        if row:
            row["appointed"] += 1
            row["participated"] += int(interview.candidate_joined_at is not None)
    cvs = db.scalars(select(ApplicationCV).where(ApplicationCV.job_id.in_(jobs))).all()
    cv_rows = {cv.id: by_cv[cv.application_id] for cv in cvs if cv.application_id in by_cv}
    eligible = {key: set() for key in groups}
    for job in jobs.values():
        for cv_id, (match, cv, search) in current_matches(db, job).items():
            row = cv_rows.get(cv_id)
            if row and match_read(match, cv, search, job)["eligible"]:
                eligible[row["id"]].add(str(job.id))
        if job_id == job.id:
            for scored in ranking(db, job)["candidates"]:
                row = cv_rows.get(scored["cv_id"])
                if row and not scored["stale"]:
                    row["score"] = scored["result"]["total_score"]
    for row in groups.values():
        row["eligible_jobs"] = len(eligible[row["id"]])
    result = [row for row in groups.values() if not job_id or str(job_id) in row["job_ids"]]
    return {"total": len(result), "candidates": result[offset:offset + limit]}


@router.get("/{candidate_id}", response_model=CandidateRead)
def get_candidate(candidate_id: UUID, user: CurrentUser, db: Database):
    candidate = db.scalar(select(Candidate).join(Job).where(Candidate.id == candidate_id, Job.owner_id == user.id))
    if not candidate:
        raise HTTPException(404, "Candidate not found")
    return candidate
