import json
from typing import Literal
from uuid import UUID
from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select
from app.integrations.ai import ProviderError
from app.modules.jobs.feasibility.evidence import ground_original, normalize_evidence
from app.modules.jobs.feasibility.models import RequirementEvidence
from app.modules.jobs.feasibility.schemas import ConfigurationInput, EvidenceCorrection, EvidenceRequest, Pool
from app.modules.jobs.feasibility.service import (
    cancel_evidence, current_configuration, evidence_current, pool_context, pool_cvs, queue_evidence,
    requirement_evidence_page, save_configuration, workspace_read,
)
from app.modules.jobs.service import owned_job, read_owned_job
from app.shared.ai.dependencies import ProviderClient
from app.shared.auth.dependencies import CurrentUser, Database

router = APIRouter(prefix="/jobs", tags=["Job requirement feasibility"])


@router.get("/{job_id}/feasibility")
def read_advisor_workspace(job_id: UUID, user: CurrentUser, db: Database, pool: Pool = "live"):
    return workspace_read(db, read_owned_job(db, job_id, user), pool)


@router.put("/{job_id}/feasibility/requirements")
def confirm_requirements(job_id: UUID, payload: ConfigurationInput, user: CurrentUser, db: Database):
    job = owned_job(db, job_id, user.id)
    save_configuration(db, job, payload)
    return workspace_read(db, job, "live")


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
def cancel_requirement_evidence(job_id: UUID, user: CurrentUser, db: Database, pool: Pool = "live"):
    return cancel_evidence(db, owned_job(db, job_id, user.id), pool)


@router.get("/{job_id}/feasibility/context")
def read_mcp_pool_context(job_id: UUID, user: CurrentUser, db: Database, pool: Pool = "live"):
    return pool_context(db, read_owned_job(db, job_id, user), pool)


@router.get("/{job_id}/feasibility/evidence/{criterion_id}")
def read_mcp_requirement_evidence(job_id: UUID, criterion_id: str, user: CurrentUser, db: Database,
        snapshot_hash: str = Query(pattern=r"^[0-9a-f]{64}$"), pool: Pool = "live",
        offset: int = Query(0, ge=0, le=1000), limit: int = Query(10, ge=1, le=10)):
    return requirement_evidence_page(db, read_owned_job(db, job_id, user), pool, criterion_id, snapshot_hash, offset, limit)


@router.patch("/{job_id}/feasibility/evidence/{cv_id}")
def review_requirement_evidence(job_id: UUID, cv_id: UUID, payload: EvidenceCorrection, user: CurrentUser, db: Database):
    job = owned_job(db, job_id, user.id)
    configuration = current_configuration(db, job)
    row = db.scalar(select(RequirementEvidence).where(RequirementEvidence.configuration_id == configuration.id,
        RequirementEvidence.cv_id == cv_id).with_for_update())
    cv = next((cv for pool in ["live", "synthetic"] for cv in pool_cvs(db, job, pool) if cv.id == cv_id), None)
    if not row or not cv or not evidence_current(row, configuration, cv, job) or payload.source_hash != row.source_hash:
        raise HTTPException(409, "Evidence changed; rebuild or reload it before reviewing")
    if payload.criterion_id not in {item["id"] for item in configuration.criteria}:
        raise HTTPException(404, "Requirement not found")
    corrected = ground_original(normalize_evidence({"cells": [payload.model_dump(exclude={"source_hash"})]}, row.source, reviewed_by=user.id), cv.sections or [])
    cell = next(item for item in corrected["cells"] if item["criterion_id"] == payload.criterion_id)
    if payload.state != "unknown" and cell["state"] == "unknown":
        raise HTTPException(422, "A reviewed finding needs a valid exact CV excerpt and any explicit year value")
    row.result = {**row.result, "cells": [cell if item["criterion_id"] == payload.criterion_id else item for item in row.result["cells"]]}
    db.commit()
    return {"saved": True}
