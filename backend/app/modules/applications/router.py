from pathlib import Path
import re
from typing import Annotated
from uuid import UUID, uuid4
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from app.modules.auth.dependencies import CurrentUser, Database
from app.modules.candidates.models import Candidate
from app.modules.jobs.models import Job
from app.modules.applications.models import ApplicationCV, JobApplication
from app.modules.applications.service import application_read, cv_path, cv_read
from app.modules.documents.storage import MAX_FILE_BYTES


def require_candidate(user: CurrentUser):
    if user.role != "candidate":
        raise HTTPException(403, "Candidate access required")
    return user


router = APIRouter(prefix="/api/v1/candidate", tags=["Candidate applications"], dependencies=[Depends(require_candidate)])
public_router = APIRouter(prefix="/api/v1/application-links", tags=["Application links"])


def open_job(db, job_id, lock=False):
    query = select(Job).where(Job.id == job_id, Job.intake_status == "open", Job.approved_version == Job.current_version)
    job = db.scalar(query.with_for_update() if lock else query)
    if not job:
        raise HTTPException(404, "This job is closed or unavailable")
    return job


def own_application(db, application_id, user_id, lock=False):
    query = select(JobApplication).where(JobApplication.id == application_id, JobApplication.user_id == user_id)
    application = db.scalar(query.with_for_update() if lock else query)
    if not application:
        raise HTTPException(404, "Application not found")
    return application


@public_router.get("/{job_id}")
def resolve_link(job_id: UUID, db: Database):
    job = db.get(Job, job_id)
    if not job or job.intake_status == "draft":
        raise HTTPException(404, "This job is unavailable")
    return {"job_id": job.id, "available": job.intake_status == "open" and job.approved_version == job.current_version}


@router.get("/jobs")
def list_open_jobs(user: CurrentUser, db: Database, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    jobs = db.scalars(select(Job).where(Job.intake_status == "open", Job.approved_version == Job.current_version)
                     .order_by(Job.created_at.desc(), Job.id.desc()).offset(offset).limit(limit))
    return [{"id": job.id, "title": job.title, "version": job.current_version, "created_at": job.created_at} for job in jobs]


@router.get("/jobs/{job_id}")
def get_open_job(job_id: UUID, user: CurrentUser, db: Database):
    job = open_job(db, job_id)
    application = db.scalar(select(JobApplication).where(JobApplication.job_id == job_id, JobApplication.user_id == user.id))
    return {"id": job.id, "title": job.title, "description": job.description, "version": job.current_version,
            "application": application_read(db, application, job) if application else None}


@router.post("/jobs/{job_id}/apply", status_code=201)
def apply(job_id: UUID, user: CurrentUser, db: Database):
    job = open_job(db, job_id, lock=True)
    application = db.scalar(select(JobApplication).where(JobApplication.job_id == job_id, JobApplication.user_id == user.id))
    if application:
        if application.status == "awaiting_cv":
            application.job_version = job.current_version
            db.commit()
        return application_read(db, application, job)
    candidate = Candidate(job_id=job_id, user_id=user.id, full_name=user.full_name, email=user.email)
    db.add(candidate)
    db.flush()
    application = JobApplication(job_id=job_id, user_id=user.id, candidate_id=candidate.id, job_version=job.current_version)
    db.add(application)
    db.commit()
    db.refresh(application)
    return application_read(db, application, job)


@router.get("/applications")
def list_applications(user: CurrentUser, db: Database, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    rows = db.execute(select(JobApplication, Job).join(Job).where(JobApplication.user_id == user.id)
                      .order_by(JobApplication.created_at.desc(), JobApplication.id.desc()).offset(offset).limit(limit)).all()
    return [application_read(db, application, job) for application, job in rows]


@router.get("/applications/{application_id}")
def get_application(application_id: UUID, user: CurrentUser, db: Database):
    application = own_application(db, application_id, user.id)
    return application_read(db, application, db.get(Job, application.job_id))


@router.post("/applications/{application_id}/cv", status_code=202)
def upload_cv(application_id: UUID, file: Annotated[UploadFile, File()], user: CurrentUser, db: Database):
    application = own_application(db, application_id, user.id)
    job = open_job(db, application.job_id, lock=True)
    application = own_application(db, application_id, user.id, lock=True)
    if application.job_version != job.current_version:
        raise HTTPException(409, "Job changed; review it and apply again before uploading")
    if db.scalar(select(ApplicationCV.id).where(ApplicationCV.application_id == application_id)):
        raise HTTPException(409, "A CV is already attached; retry processing if it failed")
    name = re.sub(r"[\x00-\x1f\x7f]", "", (file.filename or "").replace("\\", "/").split("/")[-1]).strip()
    if not name or len(name) > 180 or Path(name).suffix.lower() != ".pdf" or file.content_type not in {"application/pdf", "application/octet-stream"}:
        raise HTTPException(422, "Choose a PDF CV with a filename up to 180 characters")
    file_id = uuid4()
    path = cv_path(file_id)
    size = 0
    try:
        with path.open("xb") as target:
            path.chmod(0o600)
            while chunk := file.file.read(64 * 1024):
                size += len(chunk)
                if size > MAX_FILE_BYTES:
                    raise HTTPException(413, "Maximum CV size is 10 MB")
                target.write(chunk)
        with path.open("rb") as source:
            if not source.read(8).startswith(b"%PDF-"):
                raise HTTPException(422, "Invalid PDF signature")
        cv = ApplicationCV(id=file_id, application_id=application_id, filename=name, size_bytes=size)
        db.add(cv)
        application.status = "processing_cv"
        db.commit()
        db.refresh(cv)
    except Exception:
        db.rollback()
        path.unlink(missing_ok=True)
        raise
    return cv_read(cv)


@router.post("/applications/{application_id}/cv/retry", status_code=202)
def retry_cv(application_id: UUID, user: CurrentUser, db: Database):
    application = own_application(db, application_id, user.id)
    cv = db.scalar(select(ApplicationCV).where(ApplicationCV.application_id == application_id).with_for_update())
    if not cv or cv.status != "failed":
        raise HTTPException(409, "Only failed CV processing can be retried")
    if cv.attempts >= 3:
        raise HTTPException(409, "CV processing retry limit reached; contact the interviewer")
    cv.status, cv.error_message, cv.progress = "queued", None, 0
    application.status = "processing_cv"
    db.commit()
    return cv_read(cv)


@router.get("/applications/{application_id}/cv")
def download_cv(application_id: UUID, user: CurrentUser, db: Database):
    own_application(db, application_id, user.id)
    cv = db.scalar(select(ApplicationCV).where(ApplicationCV.application_id == application_id))
    if not cv or not cv_path(cv.id).is_file():
        raise HTTPException(404, "CV file is unavailable")
    return FileResponse(cv_path(cv.id), filename=cv.filename, media_type="application/pdf")
