from pathlib import Path
from uuid import UUID
from sqlalchemy import delete, select
from app.core.config import get_settings
from app.modules.applications.models import ApplicationCV, CVFileCleanup, JobApplication


def cv_path(file_id, file_type="pdf"):
    if file_type not in {"pdf", "docx"}:
        raise ValueError("Unsupported CV type")
    directory = Path(get_settings().cv_storage_dir).resolve()
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = directory / (str(UUID(str(file_id))) + "." + file_type)
    if path.is_symlink() or path.resolve().parent != directory:
        raise ValueError("Invalid CV storage path")
    return path


def schedule_application_cleanup(db, condition):
    application_ids = select(JobApplication.id).where(condition)
    for file_id in db.scalars(select(ApplicationCV.id).where(ApplicationCV.application_id.in_(application_ids))):
        if not db.scalar(select(CVFileCleanup.id).where(CVFileCleanup.file_id == file_id)):
            db.add(CVFileCleanup(file_id=file_id))
    db.execute(delete(ApplicationCV).where(ApplicationCV.application_id.in_(application_ids)))
    db.execute(delete(JobApplication).where(condition))


def cv_read(cv):
    if not cv:
        return None
    return {key: getattr(cv, key) for key in ["id", "filename", "file_type", "source", "size_bytes", "status", "text_status", "analysis_status", "synthetic_details", "stage", "progress", "attempts", "error_message", "created_at"]}


def application_read(db, application, job):
    cv = db.scalar(select(ApplicationCV).where(ApplicationCV.application_id == application.id))
    return {"id": application.id, "job_id": application.job_id, "job_title": job.title, "job_version": application.job_version,
            "status": application.status, "created_at": application.created_at, "submitted_at": application.submitted_at,
            "intake_status": job.intake_status, "cv": cv_read(cv)}
