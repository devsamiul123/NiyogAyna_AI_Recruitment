import asyncio
from sqlalchemy import select
from app.core.logging import log_event
from app.shared.applications.models import CVFileCleanup
from app.shared.applications.service import cv_path


class ApplicationWorker:
    def __init__(self, sessions):
        self.sessions = sessions

    def cleanup(self):
        from app.modules.cv_workspace.collection.temporary import purge_temporary_media
        purge_temporary_media()
        with self.sessions() as db:
            tasks = db.scalars(select(CVFileCleanup).limit(50)).all()
            for task in tasks:
                try:
                    for file_type in ["pdf", "docx"]:
                        cv_path(task.file_id, file_type).unlink(missing_ok=True)
                    db.delete(task)
                except OSError:
                    log_event("WORKFLOW", "cv_cleanup_failed", job_id=task.file_id)
            db.commit()

    async def run(self, stop):
        while not stop.is_set():
            try:
                await asyncio.to_thread(self.cleanup)
            except Exception as exc:
                log_event("WORKFLOW", "cv_cleanup_worker_failed", error_type=type(exc).__name__)
            try:
                await asyncio.wait_for(stop.wait(), timeout=1)
            except TimeoutError:
                pass
