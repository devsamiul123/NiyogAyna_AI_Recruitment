from typing import Annotated
from uuid import UUID
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select, update
from app.modules.admin.service import processing_limits
from app.core.config import get_settings
from app.core.logging import log_event
from app.integrations.ai import ProviderError, Providers, configuration, get_providers, provider_options
from app.modules.ai.models import AIJob, AIJobEvent, WorkerHeartbeat
from app.modules.ai.schemas import AIEventRead, AIJobCreate, AIJobRead, Provider
from app.modules.ai.service import ACTIVE, owned_job, record_update
from app.modules.auth.dependencies import CurrentUser, Database

router = APIRouter(prefix="/ai", tags=["AI workflow"])
ProviderClient = Annotated[Providers, Depends(get_providers)]

@router.get("/worker-status")
def worker_status(db: Database):
    heartbeat = db.get(WorkerHeartbeat, "ai")
    online = db.scalar(select(WorkerHeartbeat.name).where(WorkerHeartbeat.name == "ai", WorkerHeartbeat.last_seen > datetime.now(timezone.utc) - timedelta(seconds=30)))
    return {"online": bool(online), "last_seen": heartbeat.last_seen if heartbeat else None}

@router.get("/providers")
def providers():
    return provider_options(get_settings())

@router.get("/models")
async def models(provider: Provider, client: ProviderClient, refresh: bool = False):
    try:
        return await client.models(provider, refresh)
    except ProviderError as exc:
        log_event("AI_MODEL", "model_discovery_failed", provider=provider, error_code=exc.code)
        raise HTTPException(503, exc.message) from None

@router.post("/jobs", response_model=AIJobRead, status_code=202)
def create_job(payload: AIJobCreate, user: CurrentUser, db: Database):
    settings = get_settings()
    try:
        configuration(settings, payload.provider)
    except ProviderError as exc:
        raise HTTPException(503, exc.message) from None
    if db.scalar(select(func.count()).select_from(AIJob).where(AIJob.status.in_(ACTIVE))) >= settings.ai_max_pending_jobs:
        raise HTTPException(429, "AI queue is full; try again later")
    job = AIJob(owner_id=user.id, **payload.model_dump(), **processing_limits(db).model_dump())
    db.add(job)
    db.flush()
    record_update(db, job, "Waiting for the AI worker")
    db.refresh(job)
    return job

@router.get("/jobs", response_model=list[AIJobRead])
def list_jobs(user: CurrentUser, db: Database, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    return db.scalars(select(AIJob).where(AIJob.owner_id == user.id).order_by(AIJob.created_at.desc(), AIJob.id).offset(offset).limit(limit)).all()

@router.get("/jobs/{job_id}", response_model=AIJobRead)
def get_job(job_id: UUID, user: CurrentUser, db: Database):
    return owned_job(db, job_id, user.id)

@router.get("/jobs/{job_id}/events", response_model=list[AIEventRead])
def events(job_id: UUID, user: CurrentUser, db: Database, offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=100)):
    owned_job(db, job_id, user.id)
    return db.scalars(select(AIJobEvent).where(AIJobEvent.job_id == job_id).order_by(AIJobEvent.created_at, AIJobEvent.id).offset(offset).limit(limit)).all()

@router.post("/jobs/{job_id}/retry", response_model=AIJobRead, status_code=202)
def retry(job_id: UUID, user: CurrentUser, db: Database):
    job = owned_job(db, job_id, user.id)
    if job.target_job_id:
        from app.modules.jobs.models import JobVersion
        from app.modules.jobs.service import owned_job as owned_target, check_version, ensure_idle
        target = owned_target(db, job.target_job_id, user.id)
        latest = db.scalar(select(AIJob.id).where(AIJob.target_job_id == target.id)
                           .order_by(AIJob.created_at.desc(), AIJob.id.desc()).limit(1))
        if latest != job.id or job.workflow == "job_description" and target.current_version:
            raise HTTPException(409, "Only the latest failed request for this JD can be retried")
        if job.workflow == "job_revision":
            check_version(target, job.base_version)
            if db.scalar(select(JobVersion.id).where(JobVersion.job_id == target.id, JobVersion.status == "pending").limit(1)):
                raise HTTPException(409, "Resolve the pending revision before retrying")
        ensure_idle(db, target)
        if job.workflow == "job_revision":
            job.input_title, job.input_description = target.title, target.description
    if job.status != "failed":
        raise HTTPException(409, "Only failed AI jobs can be retried")
    if db.scalar(select(func.count()).select_from(AIJob).where(AIJob.status.in_(ACTIVE))) >= get_settings().ai_max_pending_jobs:
        raise HTTPException(429, "AI queue is full; try again later")
    changed = db.execute(update(AIJob).where(AIJob.id == job_id, AIJob.status == "failed").values(status="queued"))
    if changed.rowcount != 1:
        raise HTTPException(409, "AI job is already being retried")
    record_update(db, job, "Retry requested", status="queued", stage="queued", progress=0, attempts=0,
                  result=None, output_chars=0, error_code=None, error_message=None, next_retry_at=None, **processing_limits(db).model_dump())
    db.refresh(job)
    return job
