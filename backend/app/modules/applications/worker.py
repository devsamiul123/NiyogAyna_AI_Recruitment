import asyncio
from datetime import datetime, timezone
from sqlalchemy import select, update
from app.core.logging import log_event
from app.modules.applications.models import ApplicationCV, CVFileCleanup, JobApplication
from app.modules.applications.service import cv_path
from app.modules.documents.worker import DocumentWorker


class ApplicationWorker:
    def __init__(self, sessions):
        self.sessions = sessions

    def recover(self):
        with self.sessions() as db:
            for cv in db.scalars(select(ApplicationCV).where(ApplicationCV.status == "running")):
                if cv.attempts >= 3:
                    cv.status, cv.error_message = "failed", "CV processing interrupted at the retry limit; contact the interviewer"
                    application = db.get(JobApplication, cv.application_id)
                    if application:
                        application.status = "cv_failed"
                else:
                    cv.status, cv.progress = "queued", 0
            db.commit()

    def claim(self):
        with self.sessions() as db:
            cv = db.scalar(select(ApplicationCV).where(ApplicationCV.status == "queued").order_by(ApplicationCV.created_at, ApplicationCV.id)
                           .with_for_update(skip_locked=True).limit(1))
            if not cv:
                return None
            changed = db.execute(update(ApplicationCV).where(ApplicationCV.id == cv.id, ApplicationCV.status == "queued")
                                 .values(status="running", progress=30, attempts=ApplicationCV.attempts + 1))
            if changed.rowcount != 1:
                db.rollback()
                return None
            db.commit()
            return cv.id

    def process(self, file_id):
        try:
            sections, error = DocumentWorker(self.sessions).extract(cv_path(file_id), "pdf")
        except Exception:
            sections, error = None, "CV is unreadable or exceeds processing limits; use a readable PDF"
        with self.sessions() as db:
            cv = db.scalar(select(ApplicationCV).where(ApplicationCV.id == file_id).with_for_update())
            if not cv or cv.status != "running":
                return
            application = db.get(JobApplication, cv.application_id)
            if not application:
                return
            cv.status, cv.progress, cv.sections, cv.error_message = ("failed", 30, None, error) if error else ("ready", 100, sections, None)
            application.status = "cv_failed" if error else "submitted"
            application.submitted_at = None if error else datetime.now(timezone.utc)
            db.commit()
        log_event("WORKFLOW", "application_cv_processed", job_id=file_id, status="failed" if error else "ready")

    def cleanup(self):
        with self.sessions() as db:
            tasks = db.scalars(select(CVFileCleanup).limit(50)).all()
            for task in tasks:
                try:
                    cv_path(task.file_id).unlink(missing_ok=True)
                    db.delete(task)
                except OSError:
                    log_event("WORKFLOW", "cv_cleanup_failed", job_id=task.file_id)
            db.commit()

    async def run_one(self):
        await asyncio.to_thread(self.cleanup)
        file_id = await asyncio.to_thread(self.claim)
        if file_id:
            await asyncio.to_thread(self.process, file_id)
        return file_id is not None

    async def run(self, stop):
        await asyncio.to_thread(self.recover)
        while not stop.is_set():
            try:
                if await self.run_one():
                    continue
            except Exception as exc:
                log_event("WORKFLOW", "cv_worker_failed", error_type=type(exc).__name__)
            try:
                await asyncio.wait_for(stop.wait(), timeout=1)
            except TimeoutError:
                pass
