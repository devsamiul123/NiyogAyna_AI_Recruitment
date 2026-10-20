from typing import Annotated
from uuid import UUID
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from app.integrations.ai import Providers, ProviderError, get_providers
from app.modules.ai.schemas import Provider
from app.modules.auth.dependencies import CurrentUser, Database
from app.modules.applications.models import ApplicationCV
from app.modules.applications.service import cv_path, cv_read
from app.modules.cvs.models import CVExtractionBatch
from app.modules.cvs.service import ACTIVE, batch_read, cancel_batch, queue_extraction
from app.modules.cvs.synthetic import SyntheticRequest, generate, download_set
from app.modules.cvs.storage import MAX_BATCH_BYTES, MAX_BATCH_FILES, MAX_JOB_FILES, TYPES, store_cv
from app.modules.jobs.models import Job
from app.modules.jobs.service import owned_job
from app.core.config import get_settings
from app.modules.cvs.drive import ACTIVE as DRIVE_ACTIVE, configured, folder_id, sync_read
from app.modules.cvs.models import DriveSync

router = APIRouter(prefix="/cvs", tags=["CV workspace"])
ProviderClient = Annotated[Providers, Depends(get_providers)]


class ExtractionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: Provider | None = None
    model: str | None = Field(default=None, min_length=1, max_length=200)
    timeout_seconds: int = Field(default=120, ge=5, le=600, strict=True)
    max_attempts: int = Field(default=3, ge=1, le=5, strict=True)
    cv_ids: list[UUID] | None = Field(default=None, min_length=1, max_length=100)
    retry_failed: bool = False


class DriveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    folder: str | None = Field(default=None, min_length=1, max_length=500)


@router.get("/jobs/{job_id}/drive")
def drive_status(job_id: UUID, user: CurrentUser, db: Database):
    owned_job(db, job_id, user.id)
    return sync_read(db.scalar(select(DriveSync).where(DriveSync.job_id == job_id)), get_settings())


@router.post("/jobs/{job_id}/drive", status_code=202)
def import_drive(job_id: UUID, payload: DriveRequest, user: CurrentUser, db: Database):
    owned_job(db, job_id, user.id)
    settings = get_settings()
    if not configured(settings):
        raise HTTPException(503, "Configure GOOGLE_DRIVE_CLIENT_ID, GOOGLE_DRIVE_CLIENT_SECRET and GOOGLE_DRIVE_REFRESH_TOKEN on the server")
    sync = db.scalar(select(DriveSync).where(DriveSync.job_id == job_id))
    folder = folder_id(payload.folder or (sync.folder_id if sync else ""))
    if sync and sync.status in DRIVE_ACTIVE:
        raise HTTPException(409, "A Drive import is already queued or running for this job")
    if sync and sync.form_details and folder != sync.folder_id:
        raise HTTPException(409, "This job uses a connected Google Form; update its link in Publishing to change the CV source")
    if not sync:
        sync = DriveSync(job_id=job_id, folder_id=folder)
        db.add(sync)
    sync.folder_id, sync.status, sync.error_message, sync.result = folder, "queued", None, None
    db.commit()
    return sync_read(sync, settings)


def stats(db, job_id):
    grouped = dict(db.execute(select(ApplicationCV.status, func.count()).where(ApplicationCV.job_id == job_id).group_by(ApplicationCV.status)).all())
    rows = db.scalars(select(ApplicationCV).where(ApplicationCV.job_id == job_id)).all()
    eligible = [cv for cv in rows if cv.status not in ACTIVE]
    phases = {"waiting_text": sum(cv.text_status in {"stored", "cancelled"} for cv in eligible),
              "waiting_analysis": sum(cv.text_status == "ready" and cv.analysis_status in {"pending", "cancelled"} for cv in eligible),
              "text_failed": sum(cv.text_status == "failed" for cv in eligible),
              "analysis_failed": sum(cv.analysis_status == "failed" for cv in eligible)}
    return {**phases, "total": sum(grouped.values()), **{key: grouped.get(key, 0) for key in ["stored", "text_ready", "queued", "running", "ready", "failed"]}}


def own_cv(db, job_id, cv_id, user_id):
    owned_job(db, job_id, user_id)
    cv = db.scalar(select(ApplicationCV).where(ApplicationCV.job_id == job_id, ApplicationCV.id == cv_id))
    if not cv:
        raise HTTPException(404, "CV not found")
    return cv


@router.get("/jobs")
def list_jobs(user: CurrentUser, db: Database, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    jobs = db.scalars(select(Job).where(Job.owner_id == user.id).order_by(Job.created_at.desc(), Job.id).offset(offset).limit(limit))
    return [{"id": job.id, "title": job.title, "intake_status": job.intake_status, "stats": stats(db, job.id)} for job in jobs]


@router.get("/jobs/{job_id}")
def workspace(job_id: UUID, user: CurrentUser, db: Database, offset: int = Query(0, ge=0), limit: int = Query(25, ge=1, le=100),
              status: str | None = Query(None, pattern="^(stored|text_ready|queued|running|ready|failed)$"), search: str = Query("", max_length=180)):
    job = owned_job(db, job_id, user.id)
    query = select(ApplicationCV).where(ApplicationCV.job_id == job_id)
    if status:
        query = query.where(ApplicationCV.status == status)
    if search.strip():
        query = query.where(ApplicationCV.filename.icontains(search.strip(), autoescape=True))
    count = db.scalar(select(func.count()).select_from(query.subquery()))
    files = db.scalars(query.order_by(ApplicationCV.created_at.desc(), ApplicationCV.id).offset(offset).limit(limit)).all()
    batches = db.scalars(select(CVExtractionBatch).where(CVExtractionBatch.job_id == job_id, CVExtractionBatch.status.in_(ACTIVE))
                         .order_by(CVExtractionBatch.sequence)).all()
    return {"job": {"id": job.id, "title": job.title, "version": job.current_version, "intake_status": job.intake_status},
            "stats": stats(db, job_id), "files": [cv_read(cv) for cv in files], "file_count": count,
            "active_batches": [batch_read(db, batch) for batch in batches]}


@router.get("/jobs/{job_id}/batches")
def history(job_id: UUID, user: CurrentUser, db: Database, offset: int = Query(0, ge=0), limit: int = Query(10, ge=1, le=50)):
    owned_job(db, job_id, user.id)
    query = select(CVExtractionBatch).where(CVExtractionBatch.job_id == job_id, CVExtractionBatch.status.not_in(ACTIVE))
    count = db.scalar(select(func.count()).select_from(query.subquery()))
    batches = db.scalars(query.order_by(CVExtractionBatch.sequence.desc()).offset(offset).limit(limit))
    return {"batches": [batch_read(db, batch) for batch in batches], "total": count}


@router.post("/jobs/{job_id}/upload", status_code=201)
def upload(job_id: UUID, files: Annotated[list[UploadFile], File()], user: CurrentUser, db: Database):
    job = owned_job(db, job_id, user.id)
    if not 1 <= len(files) <= MAX_BATCH_FILES:
        raise HTTPException(422, "Choose 1 to 50 CVs per upload")
    sizes = [file.size for file in files]
    if any(size is None for size in sizes) or sum(sizes) > MAX_BATCH_BYTES:
        raise HTTPException(413, "Maximum combined upload size is 100 MB")
    count = db.scalar(select(func.count()).select_from(ApplicationCV).where(ApplicationCV.job_id == job.id))
    results, paths = [], []
    try:
        for file in files:
            name = (file.filename or "CV").replace("\\", "/").split("/")[-1][:180]
            if count >= MAX_JOB_FILES:
                results.append({"filename": name, "status": "rejected", "message": "Job CV limit reached (1,000)"})
                file.file.close()
                continue
            try:
                values = store_cv(file)
            except HTTPException as exc:
                results.append({"filename": name, "status": "rejected", "message": exc.detail})
                continue
            path = cv_path(values["id"], values["file_type"])
            existing = db.scalar(select(ApplicationCV).where(ApplicationCV.job_id == job.id, ApplicationCV.content_hash == values["content_hash"]).limit(1))
            if existing:
                path.unlink(missing_ok=True)
                results.append({"filename": values["filename"], "status": "duplicate", "message": "This CV is already stored for this job", "cv_id": existing.id})
                continue
            paths.append(path)
            cv = ApplicationCV(**values, import_hash=values["content_hash"], job_id=job.id, source="interviewer", uploaded_by=user.id)
            db.add(cv)
            db.flush()
            count += 1
            results.append({"filename": cv.filename, "status": "stored", "cv_id": cv.id})
        db.commit()
    except Exception:
        db.rollback()
        for path in paths:
            path.unlink(missing_ok=True)
        raise
    finally:
        for file in files:
            file.file.close()
    return {"results": results, "stored": sum(row["status"] == "stored" for row in results),
            "duplicates": sum(row["status"] == "duplicate" for row in results), "rejected": sum(row["status"] == "rejected" for row in results)}


@router.post("/jobs/{job_id}/extract", status_code=202)
def extract(job_id: UUID, payload: ExtractionRequest, user: CurrentUser, db: Database):
    job = owned_job(db, job_id, user.id)
    return queue_extraction(db, job, cv_ids=payload.cv_ids, retry_failed=payload.retry_failed,
                            timeout_seconds=payload.timeout_seconds, max_attempts=payload.max_attempts)


@router.post("/jobs/{job_id}/analyze", status_code=202)
async def analyze(job_id: UUID, payload: ExtractionRequest, user: CurrentUser, db: Database, providers: ProviderClient):
    if not db.scalar(select(Job.id).where(Job.id == job_id, Job.owner_id == user.id)):
        raise HTTPException(404, "Job not found")
    if not payload.provider or not payload.model:
        raise HTTPException(422, "Choose a provider and model for AI analysis")
    try:
        if payload.model not in {model["id"] for model in await providers.models(payload.provider)}:
            raise HTTPException(422, "Choose an available analysis model")
    except ProviderError:
        raise HTTPException(503, "Model discovery failed; refresh models or check provider configuration") from None
    job = owned_job(db, job_id, user.id)
    return queue_extraction(db, job, payload.provider, payload.model, payload.cv_ids, payload.retry_failed,
                            operation="analysis", timeout_seconds=payload.timeout_seconds, max_attempts=payload.max_attempts)


def own_batch(db, job_id, batch_id, user_id):
    owned_job(db, job_id, user_id)
    batch = db.scalar(select(CVExtractionBatch).where(CVExtractionBatch.id == batch_id, CVExtractionBatch.job_id == job_id).with_for_update())
    if not batch:
        raise HTTPException(404, "Batch not found")
    return batch


@router.post("/jobs/{job_id}/batches/{batch_id}/cancel")
def cancel(job_id: UUID, batch_id: UUID, user: CurrentUser, db: Database):
    return cancel_batch(db, own_batch(db, job_id, batch_id, user.id))


@router.post("/jobs/{job_id}/batches/{batch_id}/items/{item_id}/cancel")
def cancel_item(job_id: UUID, batch_id: UUID, item_id: UUID, user: CurrentUser, db: Database):
    return cancel_batch(db, own_batch(db, job_id, batch_id, user.id), item_id)


@router.get("/jobs/{job_id}/files/{cv_id}")
def detail(job_id: UUID, cv_id: UUID, user: CurrentUser, db: Database):
    cv = own_cv(db, job_id, cv_id, user.id)
    return {**cv_read(cv), "sections": cv.sections, "profile": cv.profile}


@router.get("/jobs/{job_id}/files/{cv_id}/download")
def download(job_id: UUID, cv_id: UUID, user: CurrentUser, db: Database):
    cv = own_cv(db, job_id, cv_id, user.id)
    path = cv_path(cv.id, cv.file_type)
    if not path.is_file():
        raise HTTPException(404, "CV file is unavailable")
    return FileResponse(path, filename=cv.filename, media_type=TYPES[cv.file_type])


@router.post("/jobs/{job_id}/synthetic", status_code=201)
def synthetic(job_id: UUID, payload: SyntheticRequest, user: CurrentUser, db: Database):
    return generate(db, owned_job(db, job_id, user.id), user, payload)


@router.get("/jobs/{job_id}/synthetic/{set_id}/download")
def synthetic_download(job_id: UUID, set_id: UUID, user: CurrentUser, db: Database):
    owned_job(db, job_id, user.id)
    return Response(download_set(db, job_id, set_id), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="synthetic-cvs-{set_id}.zip"'})


@router.get("/jobs/{job_id}/dummy-scored")
def dummy_candidates(job_id: UUID, user: CurrentUser, db: Database):
    from app.modules.cvs.transcript_generation import eligible_cvs
    return eligible_cvs(db, owned_job(db, job_id, user.id))
