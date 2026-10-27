import asyncio
import io
from datetime import datetime, timezone
from time import monotonic

from fastapi import HTTPException, UploadFile
from sqlalchemy import func, select, update
from starlette.datastructures import Headers

from app.core.files import MAX_FILE_BYTES
from app.core.logging import log_event
from app.integrations.google_drive import DriveError
from app.shared.applications.models import ApplicationCV
from app.shared.applications.service import cv_path
from app.modules.cv_workspace.collection.models import DriveImport, DriveSync
from app.modules.cv_workspace.collection.storage import MAX_BATCH_BYTES, MAX_BATCH_FILES, MAX_JOB_FILES, store_cv
from app.modules.jobs.models import Job


class DriveWorker:
    def __init__(self, sessions, drive):
        self.sessions, self.drive = sessions, drive

    def recover(self):
        with self.sessions() as db:
            db.execute(update(DriveSync).where(DriveSync.status == "running").values(
                status="failed", error_message="Import interrupted. Check again to resume; saved CVs are preserved."))
            db.commit()

    def claim(self):
        with self.sessions() as db:
            sync = db.scalar(select(DriveSync).where(DriveSync.status == "queued").order_by(DriveSync.created_at).limit(1))
            if not sync:
                return None
            changed = db.execute(update(DriveSync).where(DriveSync.id == sync.id, DriveSync.status == "queued").values(status="running"))
            if changed.rowcount != 1:
                return None
            db.commit()
            return sync.id, sync.job_id, sync.folder_id

    def save_file(self, sync_id, job_id, item, content):
        path = None
        with self.sessions() as db:
            try:
                job = db.scalar(select(Job).where(Job.id == job_id).with_for_update())
                if not job or not db.get(DriveSync, sync_id):
                    raise DriveError("Job was removed; import stopped.")
                known = db.scalar(select(DriveImport).where(DriveImport.job_id == job_id, DriveImport.file_id == item["id"]))
                if known:
                    return "known"
                count = db.scalar(select(func.count()).select_from(ApplicationCV).where(ApplicationCV.job_id == job_id))
                if count >= MAX_JOB_FILES:
                    raise DriveError("Job CV limit reached (1,000).")
                file = UploadFile(io.BytesIO(content), filename=item["name"], headers=Headers({"content-type": item["mimeType"]}))
                values = store_cv(file)
                path = cv_path(values["id"], values["file_type"])
                cv = db.scalar(select(ApplicationCV).where(ApplicationCV.job_id == job_id, ApplicationCV.content_hash == values["content_hash"]).limit(1))
                status = "duplicate" if cv else "stored"
                if cv:
                    path.unlink(missing_ok=True)
                else:
                    cv = ApplicationCV(**values, import_hash=values["content_hash"], job_id=job_id, source="google_drive", uploaded_by=job.owner_id)
                    db.add(cv)
                    db.flush()
                db.add(DriveImport(job_id=job_id, file_id=item["id"], cv_id=cv.id))
                db.commit()
                return status
            except BaseException:
                db.rollback()
                if path:
                    path.unlink(missing_ok=True)
                raise

    def record_rejection(self, sync_id, job_id, file_id):
        with self.sessions() as db:
            job = db.scalar(select(Job).where(Job.id == job_id).with_for_update())
            if job and db.get(DriveSync, sync_id) and not db.scalar(select(DriveImport.id).where(
                DriveImport.job_id == job_id, DriveImport.file_id == file_id)):
                db.add(DriveImport(job_id=job_id, file_id=file_id))
                db.commit()

    def run_one(self):
        state = self.claim()
        if not state:
            return False
        sync_id, job_id, folder = state
        result = {"stored": 0, "duplicates": 0, "rejected": 0, "known": 0, "more_available": False, "files": []}
        error = None
        try:
            self.drive.authorize()
            with self.sessions() as db:
                known = set(db.scalars(select(DriveImport.file_id).where(DriveImport.job_id == job_id)))
            attempts, total, started = 0, 0, monotonic()
            for item in self.drive.files(folder):
                if monotonic() - started > 300:
                    result["more_available"] = True
                    break
                if item["id"] in known:
                    result["known"] += 1
                    continue
                if attempts >= MAX_BATCH_FILES or total >= MAX_BATCH_BYTES:
                    result["more_available"] = True
                    break
                attempts += 1
                name = str(item.get("name", "CV"))[:180]
                try:
                    if int(item.get("size", 0)) > MAX_FILE_BYTES:
                        raise HTTPException(413, "Maximum CV size is 10 MB")
                    content = self.drive.download(item)
                    total += len(content)
                    if total > MAX_BATCH_BYTES:
                        result["more_available"] = True
                        break
                    status = self.save_file(sync_id, job_id, item, content)
                    result[{"stored": "stored", "duplicate": "duplicates", "known": "known"}[status]] += 1
                    result["files"].append({"filename": name, "status": status})
                except (HTTPException, DriveError) as exc:
                    if isinstance(exc, HTTPException):
                        self.record_rejection(sync_id, job_id, item["id"])
                    result["rejected"] += 1
                    result["files"].append({"filename": name, "status": "rejected", "message": exc.detail if isinstance(exc, HTTPException) else str(exc)})
        except DriveError as exc:
            error = str(exc)
        except Exception as exc:
            log_event("WORKFLOW", "drive_import_failed", job_id=job_id, error_type=type(exc).__name__)
            error = "Drive import could not finish. Check configuration and connectivity, then retry; saved CVs are preserved."
        with self.sessions() as db:
            sync = db.get(DriveSync, sync_id)
            if sync:
                sync.status = "failed" if error else "completed_with_errors" if result["rejected"] else "completed"
                sync.result, sync.error_message, sync.checked_at = result, error, datetime.now(timezone.utc)
                db.commit()
        return True

    async def run(self, stop):
        await asyncio.to_thread(self.recover)
        while not stop.is_set():
            try:
                if await asyncio.to_thread(self.run_one):
                    continue
            except Exception as exc:
                log_event("WORKFLOW", "drive_worker_failed", error_type=type(exc).__name__)
            try:
                await asyncio.wait_for(stop.wait(), timeout=1)
            except TimeoutError:
                pass
