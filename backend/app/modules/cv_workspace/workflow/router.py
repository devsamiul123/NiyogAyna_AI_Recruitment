from datetime import datetime, timezone
from uuid import UUID
from fastapi import APIRouter, HTTPException
from sqlalchemy import case, func, select
from app.integrations.ai import ProviderError
from app.shared.processing.service import processing_limits
from app.shared.applications.models import ApplicationCV
from app.shared.auth.dependencies import CurrentUser, Database
from app.modules.cv_workspace.workflow.models import CVWorkflowRun
from app.modules.cv_workspace.workflow.guard import ensure_workflow_available
from app.modules.cv_workspace.workflow.service import ACTIVE, active_children, cancel_children, job_source, workflow_read
from app.modules.jobs.service import owned_job
from app.modules.analysis_reports.analysis.schemas import AnalysisInput
from app.shared.ai.dependencies import ProviderClient
from app.modules.cv_workspace.screening.service import approved_job

router = APIRouter(tags=["CV extraction, matching and ranking"])


@router.get("/jobs/{job_id}")
def list_cv_workflows(job_id: UUID, user: CurrentUser, db: Database):
    owned_job(db, job_id, user.id)
    rows = db.scalars(select(CVWorkflowRun).where(CVWorkflowRun.job_id == job_id)
        .order_by(case((CVWorkflowRun.status.in_(ACTIVE), 0), else_=1), CVWorkflowRun.created_at.desc(), CVWorkflowRun.id).limit(30))
    return [workflow_read(row) for row in rows]


@router.post("/jobs/{job_id}", status_code=202)
async def start_cv_workflow(job_id: UUID, payload: AnalysisInput, user: CurrentUser, db: Database, providers: ProviderClient):
    job = owned_job(db, job_id, user.id)
    approved_job(job)
    ensure_workflow_available(db, job.id)
    if active_children(db, job.id):
        raise HTTPException(409, "Wait for this job's current CV batches to finish before starting the workflow")
    if db.scalar(select(func.count()).select_from(CVWorkflowRun).where(CVWorkflowRun.status.in_(ACTIVE))) >= 20:
        raise HTTPException(429, "CV workflow queue is full; wait for a run to finish")
    try:
        if payload.model not in {row["id"] for row in await providers.models(payload.provider)}:
            raise HTTPException(422, "Choose an available text generation model")
    except ProviderError:
        raise HTTPException(503, "Model discovery failed; check provider settings") from None
    cvs = db.execute(select(ApplicationCV.id, ApplicationCV.content_hash).where(ApplicationCV.job_id == job.id)
        .order_by(ApplicationCV.created_at, ApplicationCV.id).with_for_update()).all()
    if not cvs:
        raise HTTPException(409, "Upload CVs before starting the workflow")
    run = CVWorkflowRun(job_id=job.id, owner_id=user.id, source_hash=job_source(job),
        sources={str(cv.id): cv.content_hash for cv in cvs}, settings={**payload.model_dump(), **processing_limits(db).model_dump()})
    db.add(run)
    db.commit()
    return workflow_read(run)


@router.post("/jobs/{job_id}/{run_id}/cancel")
def cancel_cv_workflow(job_id: UUID, run_id: UUID, user: CurrentUser, db: Database):
    owned_job(db, job_id, user.id)
    run = db.scalar(select(CVWorkflowRun).where(CVWorkflowRun.id == run_id, CVWorkflowRun.job_id == job_id).with_for_update())
    if not run:
        raise HTTPException(404, "CV workflow not found")
    if run.status not in ACTIVE:
        raise HTTPException(409, "This workflow has finished")
    cancel_children(db, run)
    run.status, run.completed_at = "cancelled", datetime.now(timezone.utc)
    db.commit()
    return workflow_read(run)
