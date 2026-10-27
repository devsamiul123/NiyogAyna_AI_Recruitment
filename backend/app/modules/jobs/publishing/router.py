from typing import Literal
from uuid import UUID
from urllib.parse import urlsplit
from pydantic import Field
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy import select
from app.core.config import get_settings
from app.core.links import application_origin
from app.shared.auth.dependencies import CurrentUser, Database, require_interviewer
from app.modules.jobs.schemas import VersionAction
from app.modules.jobs.service import owned_job
from app.modules.jobs.publishing.models import JobPosting
from app.modules.jobs.publishing.service import ACTIVE, approved, posting_read, preview
from app.modules.jobs.publishing.forms import get_forms, is_edit_link
from app.modules.jobs.workspace.service import record_action
from app.modules.cv_workspace.collection.models import DriveSync
from app.modules.cv_workspace.collection.drive_service import ACTIVE as DRIVE_ACTIVE

router = APIRouter(prefix="/api/v1/jobs", tags=["Job publishing"], dependencies=[Depends(require_interviewer)])
Platform = Literal["bluesky", "blogger"]


class PublishRequest(VersionAction):
    platform: Platform


class IntakeRequest(VersionAction):
    status: Literal["open", "closed"]


class ApplicationLinksRequest(VersionAction):
    google_form_url: str = Field(default="", max_length=500)
    application_base_url: str = Field(default="", max_length=200)
    cv_upload_question_id: str | None = Field(default=None, min_length=1, max_length=200, pattern=r"^[A-Za-z0-9_-]+$")


class FormRequest(VersionAction):
    form_url: str = Field(min_length=1, max_length=500)


@router.post("/{job_id}/google-form/discover")
def discover_form(job_id: UUID, payload: FormRequest, user: CurrentUser, db: Database, forms=Depends(get_forms)):
    job = owned_job(db, job_id, user.id)
    if job.current_version != payload.base_version:
        raise HTTPException(409, "The saved JD changed; reload it before continuing")
    return forms.inspect(payload.form_url)


@router.put("/{job_id}/application-links")
def save_application_links(job_id: UUID, payload: ApplicationLinksRequest, user: CurrentUser, db: Database, forms=Depends(get_forms)):
    job = owned_job(db, job_id, user.id)
    if job.current_version != payload.base_version:
        raise HTTPException(409, "The saved JD changed; reload it before continuing")
    form, origin = payload.google_form_url.strip(), payload.application_base_url.strip()
    sync = db.scalar(select(DriveSync).where(DriveSync.job_id == job_id))
    connection = None
    if is_edit_link(form):
        if sync and sync.status in DRIVE_ACTIVE:
            raise HTTPException(409, "Wait for the current Drive import to finish before reconnecting its form")
        connection = forms.inspect(form, payload.cv_upload_question_id, connect=True)
        form = connection["responder_url"]
    if form:
        try:
            parsed = urlsplit(form)
        except ValueError:
            raise HTTPException(422, "Use a valid HTTPS Google Form link") from None
        valid_path = (parsed.netloc == "forms.gle" and len(parsed.path) > 1 or
                      parsed.netloc == "docs.google.com" and parsed.path.startswith("/forms/") and len(parsed.path) > 7)
        if parsed.scheme != "https" or not valid_path or any(ord(char) < 33 or ord(char) == 127 for char in form) or "\\" in form:
            raise HTTPException(422, "Use an HTTPS Google Form link from forms.gle or docs.google.com/forms/")
    if origin:
        try:
            origin = application_origin(get_settings().model_copy(update={"application_base_url": origin}))
        except HTTPException as exc:
            raise HTTPException(422, exc.detail) from None
    if connection:
        question = connection["selected"]
        if not sync:
            sync = DriveSync(job_id=job_id, folder_id=question["folder_id"])
            db.add(sync)
        sync.folder_id, sync.status, sync.result, sync.error_message = question["folder_id"], "idle", None, None
        sync.form_details = {"form_id": connection["form_id"], "title": connection["title"], "question_id": question["question_id"],
                             "question_title": question["title"]}
    elif sync and sync.form_details and form != job.google_form_url:
        if sync.status in DRIVE_ACTIVE:
            raise HTTPException(409, "Wait for the current Drive import to finish before changing its form link")
        sync.form_details, sync.folder_id, sync.status, sync.result, sync.error_message = None, "", "idle", None, None
    job.google_form_url, job.application_base_url = form or None, origin or None
    output = preview(job, "blogger")
    record_action(db, job, "links", "Application links updated")
    db.commit()
    return output


@router.get("/{job_id}/posting-preview")
def posting_preview(job_id: UUID, platform: Platform, user: CurrentUser, db: Database):
    job = owned_job(db, job_id, user.id)
    sync = db.scalar(select(DriveSync).where(DriveSync.job_id == job_id))
    return {**preview(job, platform), "form_connected": bool(sync and sync.form_details)}


@router.get("/{job_id}/postings")
def list_postings(job_id: UUID, user: CurrentUser, db: Database, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    job = owned_job(db, job_id, user.id)
    return [posting_read(post, job) for post in db.scalars(select(JobPosting).where(JobPosting.job_id == job_id)
            .order_by(JobPosting.created_at.desc(), JobPosting.id.desc()).offset(offset).limit(limit))]


@router.get("/{job_id}/applications")
def list_job_applications(job_id: UUID, user: CurrentUser, db: Database, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    from app.shared.applications.models import JobApplication
    from app.shared.applications.service import application_read
    from app.shared.auth.models import User
    job = owned_job(db, job_id, user.id)
    rows = db.execute(select(JobApplication, User).join(User, JobApplication.user_id == User.id)
                      .where(JobApplication.job_id == job_id).order_by(JobApplication.created_at.desc(), JobApplication.id.desc())
                      .offset(offset).limit(limit)).all()
    return [application_read(db, application, job) | {"candidate_name": account.full_name} for application, account in rows]


@router.get("/{job_id}/applications/{application_id}/cv")
def owner_download_cv(job_id: UUID, application_id: UUID, user: CurrentUser, db: Database):
    from app.shared.applications.models import ApplicationCV, JobApplication
    from app.shared.applications.service import cv_path
    owned_job(db, job_id, user.id)
    cv = db.scalar(select(ApplicationCV).join(JobApplication).where(JobApplication.id == application_id, JobApplication.job_id == job_id))
    if not cv or not cv_path(cv.id, cv.file_type).is_file():
        raise HTTPException(404, "CV file is unavailable")
    return FileResponse(cv_path(cv.id, cv.file_type), filename=cv.filename, media_type="application/pdf" if cv.file_type == "pdf" else "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@router.put("/{job_id}/intake")
def change_intake(job_id: UUID, payload: IntakeRequest, user: CurrentUser, db: Database):
    job = owned_job(db, job_id, user.id)
    if payload.status == "open":
        approved(job, payload.base_version, db)
    elif payload.base_version != job.current_version:
        raise HTTPException(409, "The saved JD changed; reload it before continuing")
    if job.intake_status != payload.status:
        job.intake_status = payload.status
        record_action(db, job, "intake", "Applications " + ("opened" if payload.status == "open" else "closed"))
    db.commit()
    return {"intake_status": job.intake_status}


@router.post("/{job_id}/publish", status_code=202)
def publish(job_id: UUID, payload: PublishRequest, user: CurrentUser, db: Database):
    job = owned_job(db, job_id, user.id)
    approved(job, payload.base_version, db)
    if job.intake_status != "open":
        raise HTTPException(409, "Open applications before publishing")
    settings = get_settings()
    output = preview(job, payload.platform, settings)
    if not output["configured"]:
        raise HTTPException(503, "Configure the selected posting platform on the server")
    existing = db.scalar(select(JobPosting).where(JobPosting.job_id == job_id, JobPosting.platform == payload.platform,
                                                  JobPosting.version == payload.base_version))
    if existing:
        if existing.status == "succeeded":
            raise HTTPException(409, "This JD version is already published to the selected platform")
        return posting_read(existing, job)
    if db.scalar(select(JobPosting.id).where(JobPosting.job_id == job_id, JobPosting.platform == payload.platform,
                                            JobPosting.status.in_(ACTIVE | {"uncertain"})).limit(1)):
        raise HTTPException(409, "Resolve the previous publication before publishing a new version")
    post = JobPosting(job_id=job_id, platform=payload.platform, version=payload.base_version,
                      destination=settings.bluesky_identifier if payload.platform == "bluesky" else settings.blogger_blog_id,
                      service_url=settings.bluesky_service_url if payload.platform == "bluesky" else "https://www.googleapis.com",
                      application_url=output["application_url"], google_form_url=job.google_form_url, input_title=job.title, input_body=job.description,
                      max_attempts=settings.ai_max_attempts)
    db.add(post)
    db.commit()
    db.refresh(post)
    return posting_read(post, job)


@router.post("/{job_id}/postings/{posting_id}/retry", status_code=202)
def retry_posting(job_id: UUID, posting_id: UUID, user: CurrentUser, db: Database):
    job = owned_job(db, job_id, user.id)
    post = db.scalar(select(JobPosting).where(JobPosting.id == posting_id, JobPosting.job_id == job_id).with_for_update())
    if not post:
        raise HTTPException(404, "Publication not found")
    if post.status not in {"failed", "uncertain"}:
        raise HTTPException(409, "Only failed or uncertain publications can be retried")
    reconcile_only = post.remote_sent and (job.current_version != post.version or job.intake_status != "open" or job.approved_version != post.version)
    if not reconcile_only:
        approved(job, post.version, db)
    if job.intake_status != "open" and not reconcile_only:
        raise HTTPException(409, "Open applications before retrying publication")
    post.input_title, post.input_body = (None, None) if reconcile_only else (job.title, job.description)
    post.status, post.attempts, post.next_retry_at, post.error_message = "queued", 0, None, None
    record_action(db, job, "publication_retry", "Publication retry requested for " + post.platform.title())
    db.commit()
    return posting_read(post, job)
