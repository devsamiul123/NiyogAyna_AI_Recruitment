from fastapi import HTTPException
from sqlalchemy import select
from app.modules.cv_workspace.workflow.models import CVWorkflowRun


def ensure_workflow_available(db, job_id, workflow_id=None):
    query = select(CVWorkflowRun.id).where(CVWorkflowRun.job_id == job_id, CVWorkflowRun.status.in_(["queued", "running"]))
    if workflow_id:
        query = query.where(CVWorkflowRun.id != workflow_id)
    if db.scalar(query.limit(1)):
        raise HTTPException(409, "A CV workflow is active for this job; wait or cancel it before starting another action")
