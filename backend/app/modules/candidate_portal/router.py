from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from app.shared.auth.dependencies import CurrentUser, Database
from app.modules.candidates.models import Candidate
from app.modules.jobs.models import Job
from app.shared.applications.models import ApplicationCV, JobApplication
from app.shared.applications.service import application_read, cv_path, cv_read
from app.modules.cv_workspace.collection.storage import MAX_JOB_FILES, TYPES, store_cv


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
        raise HTTPException(409, "A CV is already attached to this application")
    if db.scalar(select(func.count()).select_from(ApplicationCV).where(ApplicationCV.job_id == job.id)) >= MAX_JOB_FILES:
        raise HTTPException(409, "This job has reached its CV limit; contact the interviewer")
    values = store_cv(file)
    path = cv_path(values["id"], values["file_type"])
    try:
        cv = ApplicationCV(**values, application_id=application_id, job_id=job.id, source="candidate", uploaded_by=user.id)
        db.add(cv)
        application.status = "submitted"
        application.submitted_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(cv)
    except Exception:
        db.rollback()
        path.unlink(missing_ok=True)
        raise
    return cv_read(cv)


@router.get("/applications/{application_id}/cv")
def download_cv(application_id: UUID, user: CurrentUser, db: Database):
    own_application(db, application_id, user.id)
    cv = db.scalar(select(ApplicationCV).where(ApplicationCV.application_id == application_id))
    if not cv or not cv_path(cv.id, cv.file_type).is_file():
        raise HTTPException(404, "CV file is unavailable")
    return FileResponse(cv_path(cv.id, cv.file_type), filename=cv.filename, media_type=TYPES[cv.file_type])
