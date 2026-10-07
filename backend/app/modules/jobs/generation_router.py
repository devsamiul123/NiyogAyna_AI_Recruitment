from typing import Annotated
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from app.core.config import get_settings
from app.integrations.ai import ProviderError, Providers, get_providers
from app.modules.ai.models import AIJob, AIJobEvent
from app.modules.ai.router import retry as retry_ai
from app.modules.ai.schemas import AIJobRead, AIEventRead
from app.modules.ai.service import ACTIVE, record_update
from app.modules.auth.dependencies import CurrentUser, Database
from app.modules.documents.models import COMPANY_SCOPE, CompanyDocument, DocumentChunk
from app.modules.jobs.generation_schemas import JobGenerate
from app.modules.jobs.models import Job, JobVersion
from app.modules.jobs.schemas import JobRead

router = APIRouter(prefix="/jobs", tags=["Job generation"])
ProviderClient = Annotated[Providers, Depends(get_providers)]


def owned_draft(db, job_id, user_id):
    target = db.scalar(select(Job).where(Job.id == job_id, Job.owner_id == user_id))
    if not target:
        raise HTTPException(404, "Job not found")
    return target


def generation_for(db, job_id, user_id):
    owned_draft(db, job_id, user_id)
    request = db.scalar(select(AIJob).where(AIJob.target_job_id == job_id, AIJob.owner_id == user_id)
                        .order_by(AIJob.created_at.desc(), AIJob.id).limit(1))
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
                    provider=payload.provider, model=payload.model, prompt=payload.requirements, max_attempts=settings.ai_max_attempts)
    db.add(request)
    db.flush()
    record_update(db, request, "Waiting for the job generation worker")
    db.refresh(target)
    return target


@router.get("/{job_id}/detail")
def detail(job_id: UUID, user: CurrentUser, db: Database):
    target = owned_draft(db, job_id, user.id)
    version = db.scalar(select(JobVersion).where(JobVersion.job_id == job_id, JobVersion.version == target.current_version))
    request = db.scalar(select(AIJob).where(AIJob.target_job_id == job_id, AIJob.owner_id == user.id).order_by(AIJob.created_at.desc(), AIJob.id).limit(1))
    sources = []
    if version:
        current = set(str(value) for value in db.scalars(select(DocumentChunk.id).join(CompanyDocument).where(
            DocumentChunk.id.in_([UUID(source["chunk_id"]) for source in version.sources]),
            CompanyDocument.scope == COMPANY_SCOPE, CompanyDocument.status == "ready",
        )))
        sources = [{**source, "available": source["chunk_id"] in current} for source in version.sources]
    return {**JobRead.model_validate(target).model_dump(), "requirements": target.requirements,
            "sections": version.sections if version else None, "sources": sources,
            "version_metadata": {"provider": version.provider, "model": version.model, "schema_version": version.schema_version, "created_at": version.created_at} if version else None,
            "generation": AIJobRead.model_validate(request).model_dump() if request else None}


@router.get("/{job_id}/generation", response_model=AIJobRead)
def generation(job_id: UUID, user: CurrentUser, db: Database):
    return generation_for(db, job_id, user.id)


@router.get("/{job_id}/events", response_model=list[AIEventRead])
def events(job_id: UUID, user: CurrentUser, db: Database):
    request = generation_for(db, job_id, user.id)
    return list(reversed(db.scalars(select(AIJobEvent).where(AIJobEvent.job_id == request.id)
                                    .order_by(AIJobEvent.created_at.desc(), AIJobEvent.id.desc()).limit(30)).all()))


@router.post("/{job_id}/retry", response_model=AIJobRead, status_code=202)
def retry(job_id: UUID, user: CurrentUser, db: Database):
    target = owned_draft(db, job_id, user.id)
    if target.current_version:
        raise HTTPException(409, "This job already has a saved version")
    request = generation_for(db, job_id, user.id)
    return retry_ai(request.id, user, db)
