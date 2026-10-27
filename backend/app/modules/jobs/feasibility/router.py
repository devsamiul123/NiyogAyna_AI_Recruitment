import asyncio
from datetime import datetime, timedelta, timezone
from uuid import UUID
from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy import func, select
from app.core.logging import log_event
from app.integrations.ai import ProviderError
from app.modules.cv_workspace.screening.analysis import completion, wire_schema
from app.modules.jobs.feasibility.client import AdvisorClient
from app.modules.jobs.feasibility.drafting import requirement_draft_prompt, validate_requirement_draft
from app.modules.jobs.feasibility.evidence import ground_original, normalize_evidence
from app.modules.jobs.feasibility.models import FeasibilityRun, RequirementEvidence
from app.modules.jobs.feasibility.schemas import (
    AdvisorRequest, ConfigurationInput, EvidenceCorrection, EvidenceInspection, EvidenceRequest,
    RequirementDraftOutput, RequirementDraftRequest,
)
from app.modules.jobs.feasibility.service import (
    cancel_evidence, check_snapshot, current_configuration, evidence_current, pool_context, job_cvs, queue_evidence,
    configuration_for, prune_runs, requirement_evidence_page, save_configuration, workspace_read,
)
from app.modules.jobs.service import check_version, owned_job, read_owned_job
from app.modules.jobs.feasibility.workflow import build_feasibility_graph
from app.shared.ai.dependencies import ProviderClient
from app.shared.auth.dependencies import COOKIE_NAME, CurrentUser, Database
from app.shared.processing.service import processing_limits

router = APIRouter(prefix="/jobs", tags=["Job requirement feasibility"])
advisor_slots = asyncio.Semaphore(3)


@router.post("/{job_id}/feasibility/analyze")
async def analyze_requirement_pool(job_id: UUID, payload: AdvisorRequest, request: Request, user: CurrentUser, db: Database):
    job = owned_job(db, job_id, user.id)
    context = pool_context(db, job)
    check_snapshot(context, payload.snapshot_hash)
    prune_runs(db, job_id)
    if not context["readiness"]["evidence_ready"]:
        raise HTTPException(409, "Build current requirement evidence before analyzing the pool")
    recent = datetime.now(timezone.utc) - timedelta(minutes=2)
    if db.scalar(select(FeasibilityRun.id).where(FeasibilityRun.job_id == job_id,
            FeasibilityRun.status == "running", FeasibilityRun.created_at > recent).limit(1)):
        raise HTTPException(409, "This job already has an advisor run in progress")
    if db.scalar(select(func.count()).select_from(FeasibilityRun).where(FeasibilityRun.status == "running", FeasibilityRun.created_at > recent)) >= 3:
        raise HTTPException(429, "The advisor is busy; retry when another run finishes")
    run = FeasibilityRun(job_id=job.id, owner_id=user.id, source_hash=context["snapshot_hash"], trace=[])
    db.add(run); db.flush()
    identifier, owner_id = run.id, user.id
    db.commit()
    client = AdvisorClient(request.cookies.get(COOKIE_NAME, ""))
    try:
        async with asyncio.timeout(90), advisor_slots:
            async with client:
                result = await build_feasibility_graph(client, job_id,
                    [change.model_dump() for change in payload.changes]).ainvoke({})
        db.expire_all()
        job = read_owned_job(db, job_id, user)
        current = pool_context(db, job)
        check_snapshot(current, context["snapshot_hash"])
        if result["result"]["pool"]["snapshot_hash"] != current["snapshot_hash"]:
            raise ValueError("Sources changed")
        run = db.get(FeasibilityRun, identifier)
        if not run or run.owner_id != owner_id:
            raise ValueError("Run no longer exists")
        run.result, run.trace, run.status = result["result"], client.trace, "succeeded"
        run.completed_at = datetime.now(timezone.utc)
        db.flush()
        prune_runs(db, job_id)
        db.commit()
        return workspace_read(db, job)
    except Exception as error:
        db.rollback()
        run = db.get(FeasibilityRun, identifier)
        if run and run.owner_id == owner_id:
            run.status, run.trace = "failed", client.trace
            run.error_message = "Advisor MCP tools could not finish a consistent snapshot. Refresh and retry; check the configured API address if this continues."
            run.completed_at = datetime.now(timezone.utc)
            db.flush()
            prune_runs(db, job_id)
            db.commit()
        log_event("FEASIBILITY", "advisor_failed", error_type=type(error).__name__)
        raise HTTPException(503, "Advisor tool service unavailable or sources changed; refresh and retry") from None


@router.post("/{job_id}/feasibility/inspect")
async def inspect_requirement_sources(job_id: UUID, payload: EvidenceInspection, request: Request, user: CurrentUser, db: Database):
    read_owned_job(db, job_id, user)
    try:
        async with asyncio.timeout(45), advisor_slots:
            async with AdvisorClient(request.cookies.get(COOKIE_NAME, "")) as client:
                return await client.call("get_requirement_evidence", {"job_id": str(job_id), **payload.model_dump()})
    except Exception as error:
        log_event("FEASIBILITY", "evidence_read_failed", error_type=type(error).__name__)
        raise HTTPException(503, "Evidence tools could not read this snapshot; refresh and retry") from None


@router.get("/{job_id}/feasibility")
def read_advisor_workspace(job_id: UUID, user: CurrentUser, db: Database):
    return workspace_read(db, read_owned_job(db, job_id, user))


@router.put("/{job_id}/feasibility/requirements")
def confirm_requirements(job_id: UUID, payload: ConfigurationInput, user: CurrentUser, db: Database):
    job = owned_job(db, job_id, user.id)
    save_configuration(db, job, payload)
    return workspace_read(db, job)


@router.post("/{job_id}/feasibility/requirements/draft")
async def draft_requirements(job_id: UUID, payload: RequirementDraftRequest, user: CurrentUser, db: Database, providers: ProviderClient):
    job = read_owned_job(db, job_id, user)
    check_version(job, payload.base_version)
    configuration = configuration_for(db, job)
    if payload.revision != (configuration.revision if configuration else 0):
        raise HTTPException(409, "Requirements changed; reload before drafting")
    description = job.description
    if not description.strip():
        raise HTTPException(422, "Save a job description before drafting requirements")
    limits = processing_limits(db)
    db.rollback()
    try:
        async with asyncio.timeout(limits.timeout_seconds), advisor_slots:
            if payload.model not in {row["id"] for row in await providers.models(payload.provider)}:
                raise HTTPException(422, "Choose an available text generation model")
            output = await completion(providers, payload.provider, payload.model, requirement_draft_prompt(description),
                wire_schema(RequirementDraftOutput), limits.timeout_seconds, 4096)
            result = validate_requirement_draft(output, description)
    except ProviderError as error:
        log_event("FEASIBILITY", "requirement_draft_failed", error_type=error.code)
        raise HTTPException(503, "AI could not draft requirements: " + error.message) from None
    except TimeoutError:
        raise HTTPException(504, "Requirement drafting timed out; retry or choose another model") from None
    except ValueError:
        raise HTTPException(502, "The model returned an invalid requirement draft; retry or choose another model") from None
    db.expire_all()
    job = read_owned_job(db, job_id, user)
    check_version(job, payload.base_version)
    configuration = configuration_for(db, job)
    if job.description != description or payload.revision != (configuration.revision if configuration else 0):
        raise HTTPException(409, "The JD or requirements changed during drafting; reload and try again")
    return {**result, "base_version": job.current_version, "revision": payload.revision}


@router.post("/{job_id}/feasibility/evidence", status_code=202)
async def extract_requirement_evidence(job_id: UUID, payload: EvidenceRequest, user: CurrentUser, db: Database, providers: ProviderClient):
    read_owned_job(db, job_id, user)
    try:
        if payload.model not in {row["id"] for row in await providers.models(payload.provider)}:
            raise HTTPException(422, "Choose an available text generation model")
    except ProviderError:
        raise HTTPException(503, "Model discovery failed; check the selected provider") from None
    return queue_evidence(db, owned_job(db, job_id, user.id), payload)


@router.post("/{job_id}/feasibility/evidence/cancel")
def cancel_requirement_evidence(job_id: UUID, user: CurrentUser, db: Database):
    return cancel_evidence(db, owned_job(db, job_id, user.id))


@router.get("/{job_id}/feasibility/context")
def read_mcp_pool_context(job_id: UUID, user: CurrentUser, db: Database):
    return pool_context(db, read_owned_job(db, job_id, user))


@router.get("/{job_id}/feasibility/evidence/{criterion_id}")
def read_mcp_requirement_evidence(job_id: UUID, criterion_id: str, user: CurrentUser, db: Database,
        snapshot_hash: str = Query(pattern=r"^[0-9a-f]{64}$"),
        offset: int = Query(0, ge=0, le=1000), limit: int = Query(10, ge=1, le=10)):
    return requirement_evidence_page(db, read_owned_job(db, job_id, user), criterion_id, snapshot_hash, offset, limit)


@router.patch("/{job_id}/feasibility/evidence/{cv_id}")
def review_requirement_evidence(job_id: UUID, cv_id: UUID, payload: EvidenceCorrection, user: CurrentUser, db: Database):
    job = owned_job(db, job_id, user.id)
    configuration = current_configuration(db, job)
    row = db.scalar(select(RequirementEvidence).where(RequirementEvidence.configuration_id == configuration.id,
        RequirementEvidence.cv_id == cv_id).with_for_update())
    cv = next((cv for cv in job_cvs(db, job) if cv.id == cv_id), None)
    if not row or not cv or not evidence_current(row, configuration, cv, job) or payload.source_hash != row.source_hash:
        raise HTTPException(409, "Evidence changed; rebuild or reload it before reviewing")
    if payload.criterion_id not in {item["id"] for item in configuration.criteria}:
        raise HTTPException(404, "Requirement not found")
    check_snapshot(pool_context(db, job), payload.snapshot_hash)
    corrected = ground_original(normalize_evidence({"cells": [payload.model_dump(exclude={"source_hash", "snapshot_hash"})]}, row.source, reviewed_by=user.id), cv.sections or [])
    cell = next(item for item in corrected["cells"] if item["criterion_id"] == payload.criterion_id)
    if payload.state != "unknown" and cell["state"] == "unknown":
        raise HTTPException(422, "A reviewed finding needs a valid exact CV excerpt and any explicit year value")
    row.result = {**row.result, "cells": [cell if item["criterion_id"] == payload.criterion_id else item for item in row.result["cells"]]}
    db.commit()
    return {"saved": True}
