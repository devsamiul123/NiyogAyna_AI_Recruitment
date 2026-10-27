from datetime import datetime, timezone
from fastapi import HTTPException
from sqlalchemy import delete, func, select
from app.shared.applications.models import ApplicationCV, CVFileCleanup
from app.modules.jobs.service import owned_job
from app.shared.processing.service import processing_limits
from app.modules.cv_workspace.collection.models import CVExtractionBatch, CVExtractionItem
from app.modules.cv_workspace.workflow.guard import ensure_workflow_available

ACTIVE = {"queued", "running"}
MAX_EXTRACTION_FILES = 100


def sync_status(cv, operation, status, stage=None, progress=0, error=None):
    setattr(cv, "text_status" if operation == "text" else "analysis_status", status)
    cv.status = status if status in ACTIVE or status == "failed" else "ready" if cv.analysis_status == "ready" else "text_ready" if cv.text_status == "ready" else "stored"
    cv.stage, cv.progress, cv.error_message = stage or status, progress, error


def queue_extraction(db, job, provider="", model="", cv_ids=None, retry_failed=False, operation="text", *, commit=True, limits=None, workflow_id=None):
    ensure_workflow_available(db, job.id, workflow_id)
    limits = limits or processing_limits(db)
    if db.scalar(select(func.count()).select_from(CVExtractionBatch).where(CVExtractionBatch.job_id == job.id, CVExtractionBatch.status.in_(ACTIVE))) >= 10:
        raise HTTPException(429, "This job already has 10 active batches; wait for one to finish")
    if db.scalar(select(func.count()).select_from(CVExtractionBatch).where(CVExtractionBatch.status.in_(ACTIVE))) >= 50:
        raise HTTPException(429, "Processing queue is full; try again later")
    phase = ApplicationCV.text_status if operation == "text" else ApplicationCV.analysis_status
    statuses = ["failed"] if retry_failed else ["stored", "cancelled"] if operation == "text" else ["pending", "cancelled"]
    query = select(ApplicationCV).where(ApplicationCV.job_id == job.id, phase.in_(statuses), ApplicationCV.status.not_in(ACTIVE))
    if operation == "analysis":
        query = query.where(ApplicationCV.text_status == "ready")
    if cv_ids:
        query = query.where(ApplicationCV.id.in_(cv_ids))
    cvs = db.scalars(query.order_by(ApplicationCV.created_at, ApplicationCV.id).limit(MAX_EXTRACTION_FILES).with_for_update()).all()
    if not cvs:
        raise HTTPException(409, "No eligible unqueued CVs are available for this step")
    sequence = (db.scalar(select(func.max(CVExtractionBatch.sequence)).where(CVExtractionBatch.job_id == job.id)) or 0) + 1
    batch = CVExtractionBatch(job_id=job.id, sequence=sequence, job_version=job.current_version, provider=provider or "", model=model or "",
                              operation=operation, **limits.model_dump())
    db.add(batch)
    db.flush()
    for cv in cvs:
        sync_status(cv, operation, "queued")
        db.add(CVExtractionItem(batch_id=batch.id, cv_id=cv.id))
    if commit:
        db.commit()
        db.refresh(batch)
    else:
        db.flush()
    return batch_read(db, batch)


def batch_read(db, batch):
    items = db.scalars(select(CVExtractionItem).where(CVExtractionItem.batch_id == batch.id).order_by(CVExtractionItem.created_at, CVExtractionItem.id)).all()
    cvs = {cv.id: cv for cv in db.scalars(select(ApplicationCV).where(ApplicationCV.id.in_([item.cv_id for item in items])))}
    retryable = {cv.id for cv in cvs.values() if cv.status not in ACTIVE and getattr(cv, "text_status" if batch.operation == "text" else "analysis_status") == "failed"}
    counts = {status: sum(item.status == status for item in items) for status in ["queued", "running", "ready", "failed", "cancelled"]}
    return {"id": batch.id, "sequence": batch.sequence, "status": batch.status, "job_version": batch.job_version,
            "operation": batch.operation, "timeout_seconds": batch.timeout_seconds, "max_attempts": batch.max_attempts,
            "provider": batch.provider, "model": batch.model, "created_at": batch.created_at, "started_at": batch.started_at,
            "completed_at": batch.completed_at, "total": len(items), "counts": counts, "retryable_count": len(retryable),
            "progress": round(sum(item.progress for item in items) / len(items)) if items else 100,
            "items": [{"id": item.id, "cv_id": item.cv_id, "filename": cv.filename if (cv := cvs.get(item.cv_id)) else "Removed CV",
                       "status": item.status, "stage": item.stage, "progress": item.progress, "attempts": item.attempts,
                       "error_message": item.error_message, "retryable": item.cv_id in retryable} for item in items]}


def finish_batch(db, batch):
    items = db.scalars(select(CVExtractionItem).where(CVExtractionItem.batch_id == batch.id)).all()
    if any(item.status in ACTIVE for item in items):
        return False
    if batch.status != "cancelled":
        failed = sum(item.status == "failed" for item in items)
        cancelled = sum(item.status == "cancelled" for item in items)
        batch.status = "failed" if items and failed == len(items) else "completed_with_errors" if failed else "completed_with_cancellations" if cancelled else "completed"
    batch.completed_at = datetime.now(timezone.utc)
    return True


def cancel_batch(db, batch, item_id=None, *, commit=True):
    if batch.status not in ACTIVE:
        raise HTTPException(409, "This batch has already finished")
    query = select(CVExtractionItem).where(CVExtractionItem.batch_id == batch.id, CVExtractionItem.status.in_(ACTIVE))
    if item_id:
        query = query.where(CVExtractionItem.id == item_id)
    items = db.scalars(query.with_for_update()).all()
    if item_id and not items:
        raise HTTPException(409, "This CV has already finished or is not in this batch")
    for item in items:
        item.status, item.stage, item.progress, item.error_message = "cancelled", "cancelled", 100, None
        cv = db.scalar(select(ApplicationCV).where(ApplicationCV.id == item.cv_id).with_for_update())
        if cv:
            sync_status(cv, batch.operation, "cancelled", progress=100)
    if not item_id:
        batch.status, batch.completed_at = "cancelled", datetime.now(timezone.utc)
    db.flush()
    finish_batch(db, batch)
    if commit:
        db.commit()
    return batch_read(db, batch)


def schedule_job_cv_cleanup(db, job_ids):
    for cv in db.scalars(select(ApplicationCV).where(ApplicationCV.job_id.in_(job_ids), ApplicationCV.application_id.is_(None))):
        if not db.scalar(select(CVFileCleanup.id).where(CVFileCleanup.file_id == cv.id)):
            db.add(CVFileCleanup(file_id=cv.id))
    batches = select(CVExtractionBatch.id).where(CVExtractionBatch.job_id.in_(job_ids))
    db.execute(delete(CVExtractionItem).where(CVExtractionItem.batch_id.in_(batches)))
    db.execute(delete(CVExtractionBatch).where(CVExtractionBatch.job_id.in_(job_ids)))
    db.execute(delete(ApplicationCV).where(ApplicationCV.job_id.in_(job_ids), ApplicationCV.application_id.is_(None)))


def owned_cv(db, job_id, cv_id, user_id):
    owned_job(db, job_id, user_id)
    cv = db.scalar(select(ApplicationCV).where(ApplicationCV.job_id == job_id, ApplicationCV.id == cv_id))
    if not cv:
        raise HTTPException(404, "CV not found")
    return cv
