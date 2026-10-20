import asyncio
from datetime import datetime, timezone
import io
import json
import re
from time import monotonic
from urllib.parse import urlsplit
import httpx
from fastapi import HTTPException, UploadFile
from starlette.datastructures import Headers
from sqlalchemy import func, select, update
from app.core.logging import log_event
from app.modules.applications.models import ApplicationCV
from app.modules.applications.service import cv_path
from app.modules.cvs.models import DriveImport, DriveSync
from app.modules.cvs.storage import MAX_BATCH_BYTES, MAX_BATCH_FILES, MAX_JOB_FILES, TYPES, store_cv
from app.modules.documents.storage import MAX_FILE_BYTES
from app.modules.jobs.models import Job

ACTIVE = {"queued", "running"}


def configured(settings):
    return bool(settings.google_drive_client_id and settings.google_drive_client_secret.get_secret_value()
                and settings.google_drive_refresh_token.get_secret_value())


def folder_id(value):
    value = value.strip()
    if value.startswith("https://"):
        try:
            parsed = urlsplit(value)
        except ValueError:
            raise HTTPException(422, "Use a valid Google Drive folder URL") from None
        match = re.fullmatch(r"/drive/(?:u/\d+/)?folders/([\w-]+)/*", parsed.path, flags=re.ASCII)
        if parsed.netloc != "drive.google.com" or not match:
            raise HTTPException(422, "Use a Google Drive folder URL or folder ID")
        value = match[1]
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,200}", value):
        raise HTTPException(422, "Use a Google Drive folder URL or folder ID")
    return value


def sync_read(sync, settings):
    return {"configured": configured(settings), "folder_id": sync.folder_id if sync else "",
            "form": sync.form_details if sync else None,
            "status": sync.status if sync else "idle", "checked_at": sync.checked_at if sync else None,
            "result": sync.result if sync else None, "error_message": sync.error_message if sync else None}


class DriveError(Exception):
    pass


class GoogleDrive:
    def __init__(self, client, settings):
        self.client, self.settings = client, settings
        self.headers = {}

    def request(self, method, url, limit=1024 * 1024, **kwargs):
        with self.client.stream(method, url, timeout=30, follow_redirects=False, **kwargs) as response:
            if response.status_code in {401, 403}:
                raise DriveError("Google denied access. Enable the requested Google API and check authorization and sharing permissions.")
            if response.status_code == 404:
                raise DriveError("Drive folder or file was not found or is not shared with the authorized Google account.")
            if not response.is_success:
                raise DriveError("Google Drive request failed. Check credentials, quota and connectivity, then retry.")
            content = bytearray()
            started = monotonic()
            for chunk in response.iter_bytes(64 * 1024):
                if len(content) + len(chunk) > limit:
                    raise DriveError("Drive response exceeds the allowed size (CVs: 10 MB).")
                if monotonic() - started > 30:
                    raise DriveError("Google Drive download timed out. Retry the import.")
                content.extend(chunk)
            return bytes(content)

    def data(self, method, url, **kwargs):
        try:
            value = json.loads(self.request(method, url, **kwargs))
        except ValueError:
            raise DriveError("Google Drive returned an unreadable response.") from None
        if not isinstance(value, dict):
            raise DriveError("Google Drive returned an unexpected response.")
        return value

    def authorize(self):
        value = self.data("POST", "https://oauth2.googleapis.com/token", data={
            "client_id": self.settings.google_drive_client_id,
            "client_secret": self.settings.google_drive_client_secret.get_secret_value(),
            "refresh_token": self.settings.google_drive_refresh_token.get_secret_value(), "grant_type": "refresh_token"})
        if not isinstance(value.get("access_token"), str) or not value["access_token"]:
            raise DriveError("Google authorization failed. Check the Drive refresh token.")
        self.headers = {"Authorization": "Bearer " + value["access_token"]}

    def check_folder(self, folder):
        base = "https://www.googleapis.com/drive/v3/files"
        metadata = self.data("GET", base + "/" + folder, headers=self.headers,
                             params={"fields": "mimeType,trashed", "supportsAllDrives": "true"})
        if metadata.get("mimeType") != "application/vnd.google-apps.folder" or metadata.get("trashed"):
            raise DriveError("Choose an available Google Drive folder.")

    def files(self, folder):
        base = "https://www.googleapis.com/drive/v3/files"
        self.check_folder(folder)
        token = None
        for _ in range(100):
            params = {"q": f"'{folder}' in parents and trashed = false and (mimeType = '{TYPES['pdf']}' or mimeType = '{TYPES['docx']}')",
                      "fields": "nextPageToken,incompleteSearch,files(id,name,mimeType,size)", "pageSize": 100,
                      "orderBy": "createdTime,name", "supportsAllDrives": "true", "includeItemsFromAllDrives": "true"}
            if token:
                params["pageToken"] = token
            result = self.data("GET", base, headers=self.headers, params=params)
            if result.get("incompleteSearch"):
                raise DriveError("Google returned an incomplete folder search. Retry or use a smaller folder.")
            for item in result.get("files", []):
                if not isinstance(item, dict) or not re.fullmatch(r"[A-Za-z0-9_-]{1,200}", item.get("id", "")):
                    raise DriveError("Google returned invalid file metadata.")
                yield item
            token = result.get("nextPageToken")
            if not token:
                return
        raise DriveError("Folder scan reached 10,000 files. Use a smaller CV folder.")

    def download(self, item):
        return self.request("GET", "https://www.googleapis.com/drive/v3/files/" + item["id"],
                            limit=MAX_FILE_BYTES, headers=self.headers, params={"alt": "media", "supportsAllDrives": "true"})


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
