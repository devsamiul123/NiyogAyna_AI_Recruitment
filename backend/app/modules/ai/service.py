from datetime import datetime, timezone
from fastapi import HTTPException
from sqlalchemy import select
from app.core.logging import log_event
from app.modules.ai.models import AIJob, AIJobEvent
from app.modules.jobs.models import Job

ACTIVE = {"queued", "running", "retry_wait"}

def owned_job(db, job_id, user_id):
    job = db.scalar(select(AIJob).where(AIJob.id == job_id, AIJob.owner_id == user_id))
    if not job:
        raise HTTPException(404, "AI job not found")
    return job

def record_update(db, job, message, **changes):
    for key, value in changes.items():
        setattr(job, key, value)
    if job.target_job_id:
        target = db.get(Job, job.target_job_id)
        if target and target.owner_id == job.owner_id:
            target.generation_status, target.generation_stage, target.generation_progress = job.status, job.stage, job.progress
            target.generation_error = job.error_message
    job.updated_at = datetime.now(timezone.utc)
    db.add(AIJobEvent(job_id=job.id, status=job.status, stage=job.stage, progress=job.progress, attempt=job.attempts, message=message, created_at=job.updated_at))
    db.commit()
    log_event("WORKFLOW", "job_progress", job_id=job.id, provider=job.provider, model=job.model, status=job.status,
              stage=job.stage, attempt=job.attempts, error_code=job.error_code)
