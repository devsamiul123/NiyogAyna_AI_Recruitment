from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from app.shared.processing.service import processing_limits
from app.core.config import get_settings
from app.integrations.ai import ProviderError, Providers, get_providers
from app.shared.ai.models import AIJob, AIJobEvent
from app.shared.ai.router import retry as retry_ai
from app.shared.ai.schemas import AIJobRead, AIEventRead
from app.shared.ai.service import ACTIVE, record_update
from app.shared.auth.dependencies import CurrentUser, Database
from app.modules.admin.company_documents.models import COMPANY_SCOPE, CompanyDocument, DocumentChunk
from app.modules.jobs.generation.schemas import JobGenerate
from app.modules.jobs.models import Job, JobVersion
from app.modules.jobs.schemas import JobRead
from app.modules.jobs.schemas import JobRevise, VersionAction
from app.modules.jobs.service import check_version, clear_approval, ensure_idle, ensure_saved_version, history, owned_job

router = APIRouter(prefix="/jobs", tags=["Job description generation and refinement"])
ProviderClient = Annotated[Providers, Depends(get_providers)]


def owned_draft(db, job_id, user_id):
    target = db.scalar(select(Job).where(Job.id == job_id, Job.owner_id == user_id))
    if not target:
        raise HTTPException(404, "Job not found")
    return target


def generation_for(db, job_id, user_id):
    owned_draft(db, job_id, user_id)
    request = db.scalar(select(AIJob).where(AIJob.target_job_id == job_id, AIJob.owner_id == user_id)
                        .order_by(AIJob.created_at.desc(), AIJob.id.desc()).limit(1))
    if not request:
        raise HTTPException(404, "Generation request not found")
    return request


@router.get("/company-documents")
def ready_documents(db: Database):
    documents = db.scalars(select(CompanyDocument).where(CompanyDocument.scope == COMPANY_SCOPE, CompanyDocument.status == "ready")
                           .order_by(CompanyDocument.filename, CompanyDocument.id)).all()
    return [{"id": document.id, "filename": document.filename, "chunk_count": document.chunk_count} for document in documents]


@router.post("/generate", response_model=JobRead, status_code=202)
async def create_draft(payload: JobGenerate, user: CurrentUser, db: Database, client: ProviderClient):
    statement = select(CompanyDocument.id).where(CompanyDocument.scope == COMPANY_SCOPE, CompanyDocument.status == "ready")
    ready = set(db.scalars(statement))
    if payload.document_ids and not set(payload.document_ids).issubset(ready):
        raise HTTPException(422, "Choose ready documents from this company")
    if not ready:
        raise HTTPException(409, "Ask an admin to upload and process company documents before generating a job")
    try:
        models = await client.models(payload.provider, refresh=True)
    except ProviderError as exc:
        raise HTTPException(503, exc.message) from None
    if payload.model not in {model["id"] for model in models}:
        raise HTTPException(422, "Selected model is unavailable; refresh and choose another model")
    settings = get_settings()
    if db.scalar(select(func.count()).select_from(AIJob).where(AIJob.status.in_(ACTIVE))) >= settings.ai_max_pending_jobs:
        raise HTTPException(429, "AI queue is full; try again later")
    target = Job(owner_id=user.id, title=payload.title, description="", requirements=payload.requirements,
                 document_ids=[str(value) for value in payload.document_ids] if payload.document_ids else None,
                 generation_status="queued", generation_stage="queued", generation_progress=0)
    db.add(target)
    db.flush()
    request = AIJob(owner_id=user.id, workflow="job_description", target_job_id=target.id,
                    provider=payload.provider, model=payload.model, prompt=payload.requirements, **processing_limits(db).model_dump(),
                    created_at=datetime.now(timezone.utc))
    db.add(request)
    db.flush()
    record_update(db, request, "Waiting for the job generation worker")
    db.refresh(target)
    return target


@router.post("/{job_id}/revise", response_model=AIJobRead, status_code=202)
async def revise(job_id: UUID, payload: JobRevise, user: CurrentUser, db: Database, client: ProviderClient):
    owned_draft(db, job_id, user.id)
    try:
        models = await client.models(payload.provider, refresh=True)
    except ProviderError as exc:
        raise HTTPException(503, exc.message) from None
    if payload.model not in {model["id"] for model in models}:
        raise HTTPException(422, "Selected model is unavailable; refresh and choose another model")
    target = owned_job(db, job_id, user.id)
    check_version(target, payload.base_version)
    ensure_idle(db, target)
    if not target.description.strip():
        raise HTTPException(409, "Save a JD before requesting a revision")
    if db.scalar(select(JobVersion.id).where(JobVersion.job_id == job_id, JobVersion.status == "pending").limit(1)):
        raise HTTPException(409, "Accept or reject the pending revision first")
    if not db.scalar(select(CompanyDocument.id).where(CompanyDocument.scope == COMPANY_SCOPE, CompanyDocument.status == "ready").limit(1)):
        raise HTTPException(409, "Ready company evidence is required for revision")
    settings = get_settings()
    if db.scalar(select(func.count()).select_from(AIJob).where(AIJob.status.in_(ACTIVE))) >= settings.ai_max_pending_jobs:
        raise HTTPException(429, "AI queue is full; try again later")
    ensure_saved_version(db, target)
    request = AIJob(owner_id=user.id, workflow="job_revision", target_job_id=target.id, base_version=target.current_version,
                    input_title=target.title, input_description=target.description, prompt=payload.prompt,
                    provider=payload.provider, model=payload.model, **processing_limits(db).model_dump(),
                    created_at=datetime.now(timezone.utc))
    db.add(request)
    db.flush()
    record_update(db, request, "Waiting for the JD revision worker", status="queued", stage="queued", progress=0,
                  error_code=None, error_message=None)
    db.refresh(request)
    return request


@router.post("/{job_id}/revisions/{version_id}/accept", response_model=JobRead)
def accept_revision(job_id: UUID, version_id: UUID, payload: VersionAction, user: CurrentUser, db: Database):
    target = owned_job(db, job_id, user.id)
    check_version(target, payload.base_version)
    ensure_idle(db, target)
    version = db.scalar(select(JobVersion).where(JobVersion.id == version_id, JobVersion.job_id == job_id).with_for_update())
    if not version or version.status != "pending":
        raise HTTPException(409, "A pending revision is required")
    if version.base_version != target.current_version:
        raise HTTPException(409, "This preview is based on an older JD; reject it and request a new revision")
    ids = [UUID(source["chunk_id"]) for source in version.sources]
    current = set(db.scalars(select(DocumentChunk.id).join(CompanyDocument).where(
        DocumentChunk.id.in_(ids), CompanyDocument.scope == COMPANY_SCOPE, CompanyDocument.status == "ready",
    ).with_for_update(of=CompanyDocument)))
    if current != set(ids):
        raise HTTPException(409, "Company evidence changed; reject this preview and request a new revision")
    target.title, target.description, target.current_version = version.title, version.description, version.version
    target.score_weights = version.score_weights
    target.jd_details = {"sections": version.sections, "missing_information": version.missing_information,
                         "sources": version.sources, "provider": version.provider, "model": version.model,
                         "schema_version": version.schema_version, "created_at": version.created_at.isoformat()}
    if version.ai_job_id:
        request = db.get(AIJob, version.ai_job_id)
        if request:
            request.result_version = version.version
    clear_approval(target)
    version.status = "accepted"
    db.commit()
    return target


@router.post("/{job_id}/revisions/{version_id}/reject", response_model=JobRead)
def reject_revision(job_id: UUID, version_id: UUID, user: CurrentUser, db: Database):
    target = owned_job(db, job_id, user.id)
    version = db.scalar(select(JobVersion).where(JobVersion.id == version_id, JobVersion.job_id == job_id).with_for_update())
    if not version or version.status != "pending":
        raise HTTPException(409, "A pending revision is required")
    version.status = "rejected"
    db.commit()
    return target


@router.get("/{job_id}/detail")
def detail(job_id: UUID, user: CurrentUser, db: Database):
    target = owned_draft(db, job_id, user.id)
    saved = target.jd_details or {}
    request = db.scalar(select(AIJob).where(AIJob.target_job_id == job_id, AIJob.owner_id == user.id).order_by(AIJob.created_at.desc(), AIJob.id.desc()).limit(1))
    sources = []
    if saved.get("sources"):
        current = set(str(value) for value in db.scalars(select(DocumentChunk.id).join(CompanyDocument).where(
            DocumentChunk.id.in_([UUID(source["chunk_id"]) for source in saved["sources"]]),
            CompanyDocument.scope == COMPANY_SCOPE, CompanyDocument.status == "ready",
        )))
        sources = [{**source, "available": source["chunk_id"] in current} for source in saved["sources"]]
    pending = db.scalar(select(JobVersion).where(JobVersion.job_id == job_id, JobVersion.status == "pending").order_by(JobVersion.version.desc()).limit(1))
    return {**JobRead.model_validate(target).model_dump(), **history(db, job_id), "requirements": target.requirements,
            "sections": saved.get("sections"), "sources": sources,
            "missing_information": saved.get("missing_information") or [],
            "recommendations_generated": saved.get("missing_information") is not None,
            "information_status": saved.get("information_status", "generated" if saved.get("missing_information") is not None else "not_generated"),
            "version_metadata": {key: saved.get(key) for key in ["provider", "model", "schema_version", "created_at"]} if saved else None,
            "generation": AIJobRead.model_validate(request).model_dump() if request else None,
            "pending_revision": {"id": pending.id, "version": pending.version, "base_version": pending.base_version,
                                 "title": pending.title, "provider": pending.provider,
                                 "model": pending.model, "prompt": pending.prompt, "stale": pending.base_version != target.current_version} if pending else None}


@router.get("/{job_id}/history")
def version_history(job_id: UUID, user: CurrentUser, db: Database, offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100)):
    owned_draft(db, job_id, user.id)
    return history(db, job_id, offset, limit)


@router.get("/{job_id}/generation", response_model=AIJobRead)
def generation(job_id: UUID, user: CurrentUser, db: Database):
    return generation_for(db, job_id, user.id)


@router.get("/{job_id}/events", response_model=list[AIEventRead])
def events(job_id: UUID, user: CurrentUser, db: Database, offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=100), generation_id: UUID | None = None):
    owned_draft(db, job_id, user.id)
    sequence = func.row_number().over(partition_by=AIJobEvent.job_id, order_by=(AIJobEvent.created_at, AIJobEvent.id)).label("sequence")
    statement = select(AIJobEvent, sequence).join(AIJob).where(AIJob.target_job_id == job_id, AIJob.owner_id == user.id)
    if generation_id:
        statement = statement.where(AIJob.id == generation_id)
    rows = db.execute(statement.order_by(AIJobEvent.created_at.desc(), AIJobEvent.id.desc()).offset(offset).limit(limit)).all()
    return [{**AIEventRead.model_validate(event).model_dump(), "sequence": number} for event, number in rows]


@router.post("/{job_id}/retry", response_model=AIJobRead, status_code=202)
def retry(job_id: UUID, user: CurrentUser, db: Database):
    owned_draft(db, job_id, user.id)
    request = generation_for(db, job_id, user.id)
    return retry_ai(request.id, user, db)
