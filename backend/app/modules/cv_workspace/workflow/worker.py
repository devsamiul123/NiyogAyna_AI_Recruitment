import asyncio
from datetime import datetime, timezone
from fastapi import HTTPException
from sqlalchemy import select
from app.core.logging import log_event
from app.modules.cv_workspace.workflow.models import CVWorkflowRun
from app.modules.cv_workspace.workflow.service import ACTIVE, advance_workflow, cancel_children
from app.modules.jobs.models import Job


class CVWorkflowWorker:
    def __init__(self, sessions):
        self.sessions = sessions

    def run_one(self):
        with self.sessions() as db:
            identifiers = db.execute(select(CVWorkflowRun.id, CVWorkflowRun.job_id).where(CVWorkflowRun.status.in_(ACTIVE))
                .order_by(CVWorkflowRun.created_at, CVWorkflowRun.id)).all()
            for identifier, job_id in identifiers:
                job = db.scalar(select(Job).where(Job.id == job_id).with_for_update())
                run = db.scalar(select(CVWorkflowRun).where(CVWorkflowRun.id == identifier).with_for_update())
                if not run or run.status not in ACTIVE or not job:
                    continue
                try:
                    advance_workflow(db, run, job)
                except HTTPException as error:
                    if error.status_code == 429:
                        db.rollback()
                        continue
                    cancel_children(db, run)
                    run.status, run.error_message = "failed", str(error.detail)[:300]
                    run.completed_at = datetime.now(timezone.utc)
                db.commit()
            return bool(identifiers)

    async def run(self, stop):
        while not stop.is_set():
            try:
                await asyncio.to_thread(self.run_one)
            except Exception as error:
                log_event("CV_WORKFLOW", "worker_failed", error_type=type(error).__name__)
            try:
                await asyncio.wait_for(stop.wait(), timeout=1)
            except TimeoutError:
                pass
