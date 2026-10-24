import asyncio
import csv
import io
import re
from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from app.integrations.ai import Providers, ProviderError, get_providers
from app.shared.ai.schemas import Provider
from app.shared.auth.dependencies import CurrentUser, Database
from app.shared.applications.models import ApplicationCV
from app.modules.cv_workspace.collection.service import owned_cv
from app.modules.jobs.models import Job
from app.modules.jobs.service import owned_job
from app.modules.cv_workspace.screening.analysis import EMAIL
from app.modules.cv_workspace.screening.models import SemanticSearch, SemanticMatch, ScoringBatch, ScoringItem
from app.modules.cv_workspace.screening.service import (
    ACTIVE,
    current_matches,
    reserved_semantic_ids,
    score_blocked_ids,
    approved_job,
    batch_read,
    cancel_scoring,
    latest_search,
    match_read,
    queue_scoring,
    queue_search,
    ranking,
    search_read,
)

router = APIRouter(tags=["Semantic search and scoring"])
ProviderClient = Annotated[Providers, Depends(get_providers)]


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cv_ids: list[UUID] | None = Field(default=None, min_length=1, max_length=100)
    retry_failed: bool = False


class ScoringRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    search_id: UUID
    cv_ids: list[UUID] = Field(min_length=1, max_length=100)
    provider: Provider
    model: str = Field(min_length=1, max_length=200)


class ContactRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str | None = Field(default=None, max_length=200)
    email: str | None = Field(default=None, max_length=320)
    phone: str | None = Field(default=None, max_length=80)
    address: str | None = Field(default=None, max_length=500)

    @field_validator("name", "email", "phone", "address")
    @classmethod
    def clean(cls, value):
        if value is not None and re.search(r"[\x00-\x1f\x7f]", value):
            raise ValueError("Contact details cannot contain control characters")
        return value.strip() or None if value else None

    @field_validator("email")
    @classmethod
    def email_format(cls, value):
        if value and not EMAIL.fullmatch(value):
            raise ValueError("Provide one valid email address")
        return value


@router.get("/jobs/{job_id}")
def read_screening_workspace(
    job_id: UUID,
    user: CurrentUser,
    db: Database,
    label: str | None = Query(None, pattern="^(matching|close|unmatched)$"),
    offset: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=100),
    filename: str = Query("", max_length=180),
):
    job = owned_job(db, job_id, user.id)
    search = latest_search(db, job_id)
    active = db.scalar(
        select(SemanticSearch)
        .where(SemanticSearch.job_id == job_id, SemanticSearch.status.in_(ACTIVE))
        .order_by(SemanticSearch.created_at)
        .limit(1)
    )
    failed = db.scalar(
        select(SemanticSearch)
        .where(SemanticSearch.job_id == job_id)
        .order_by(SemanticSearch.created_at.desc(), SemanticSearch.id.desc())
        .limit(1)
    )
    pairs = current_matches(db, job)
    states = [match_read(match, cv, run, job) for match, cv, run in pairs.values()]
    eligible_ids = [row["cv_id"] for row in states if row["eligible"]]
    blocked = score_blocked_ids(db, job)
    reserved = reserved_semantic_ids(db, job)
    cvs = db.scalars(select(ApplicationCV).where(ApplicationCV.job_id == job.id)).all()
    waiting, failed_count, file_states = 0, 0, []
    for cv in cvs:
        row = next((row for row in states if row["cv_id"] == cv.id), None)
        current = row and not row["stale"]
        ready = current and row["status"] == "ready"
        failed_cv = current and row["status"] == "failed"
        waiting += cv.text_status == "ready" and cv.id not in reserved and not ready and not failed_cv
        failed_count += bool(failed_cv) and cv.id not in reserved
        file_states.append(
            {
                "cv_id": cv.id,
                "id": row["id"] if row else None,
                "search_id": row["search_id"] if row else None,
                "label": row["label"] if current else None,
                "similarity": row["similarity"] if current else None,
                "status": row["status"] if current else "waiting",
                "stale": bool(row and row["stale"]),
                "error_message": row["error_message"] if current else None,
                "can_run": cv.text_status == "ready" and cv.id not in reserved and not ready,
                "retryable": bool(failed_cv) and cv.id not in reserved,
            }
        )
    current_states = [row for row in states if not row["stale"] and row["status"] == "ready"]
    if label:
        states = [row for row in states if row["label"] == label]
    if filename.strip():
        states = [row for row in states if filename.strip().casefold() in row["filename"].casefold()]
    states.sort(key=lambda row: -(row["similarity"] or 0))
    runs = db.scalars(
        select(SemanticSearch)
        .where(SemanticSearch.job_id == job.id, SemanticSearch.status.in_(ACTIVE))
        .order_by(SemanticSearch.created_at, SemanticSearch.id)
    ).all()
    scored_ids = set(db.scalars(select(ScoringItem.cv_id).join(ScoringBatch).join(ApplicationCV, ApplicationCV.id == ScoringItem.cv_id)
        .where(ScoringBatch.job_id == job.id, ScoringBatch.job_version == job.current_version,
            ScoringItem.status == "ready", ScoringItem.cv_revision == ApplicationCV.screening_revision,
            ScoringItem.cv_id.in_(eligible_ids))))
    return {
        "workflow": {"total": len(cvs), "text": sum(cv.text_status == "ready" for cv in cvs),
            "analysis": sum(cv.analysis_status == "ready" for cv in cvs), "semantic": len(current_states),
            "matched": len(eligible_ids), "unmatched": sum(row["label"] == "unmatched" for row in current_states),
            "scored": len(scored_ids)},
        "scored_ids": list(scored_ids),
        "eligible_ids": eligible_ids,
        "scorable_ids": [id for id in eligible_ids if id not in blocked],
        "file_states": file_states,
        "waiting_semantic": waiting,
        "semantic_failed": failed_count,
        "job": {
            "id": job.id,
            "title": job.title,
            "version": job.current_version,
            "approved": job.approved_version == job.current_version,
            "weights": job.score_weights,
        },
        "text_ready": sum(cv.text_status == "ready" for cv in cvs),
        "search": search_read(db, search, job),
        "active_search": search_read(db, active, job),
        "active_searches": [search_read(db, run, job) for run in runs],
        "latest_request": search_read(db, failed, job),
        "matches": states[offset : offset + limit],
        "total": len(states),
    }


@router.get("/jobs/{job_id}/shortlist")
def shortlist(
    job_id: UUID, user: CurrentUser, db: Database, offset: int = Query(0, ge=0), limit: int = Query(25, ge=1, le=100)
):
    job = owned_job(db, job_id, user.id)
    blocked = score_blocked_ids(db, job)
    rows = [match_read(match, cv, run, job) for match, cv, run in current_matches(db, job).values()]
    rows = [
        {key: value for key, value in row.items() if key != "coverage"}
        for row in rows
        if row["eligible"] and row["cv_id"] not in blocked
    ]
    rows.sort(key=lambda row: (-(row["similarity"] or 0), str(row["cv_id"])))
    return {"candidates": rows[offset : offset + limit], "total": len(rows)}


@router.get("/jobs/{job_id}/files/{cv_id}/match")
def cv_match(job_id: UUID, cv_id: UUID, user: CurrentUser, db: Database):
    job = owned_job(db, job_id, user.id)
    owned_cv(db, job_id, cv_id, user.id)
    pair = current_matches(db, job).get(cv_id)
    return match_read(*pair[:2], pair[2], job) if pair else None


@router.post("/jobs/{job_id}/search/{search_id}/items/{item_id}/cancel")
def cancel_match(job_id: UUID, search_id: UUID, item_id: UUID, user: CurrentUser, db: Database):
    job = owned_job(db, job_id, user.id)
    run = db.scalar(
        select(SemanticSearch).where(SemanticSearch.id == search_id, SemanticSearch.job_id == job.id).with_for_update()
    )
    item = db.scalar(
        select(SemanticMatch).where(SemanticMatch.id == item_id, SemanticMatch.search_id == search_id).with_for_update()
    )
    if not run or not item:
        raise HTTPException(404, "Semantic CV not found")
    if run.status not in ACTIVE or item.status not in ACTIVE:
        raise HTTPException(409, "This CV has finished semantic matching")
    item.status = "cancelled"
    db.commit()
    return search_read(db, run, job)


@router.post("/jobs/{job_id}/search", status_code=202)
def search(job_id: UUID, payload: SearchRequest, user: CurrentUser, db: Database):
    return queue_search(db, owned_job(db, job_id, user.id), payload)


@router.post("/jobs/{job_id}/search/{search_id}/cancel")
def cancel_search(job_id: UUID, search_id: UUID, user: CurrentUser, db: Database):
    job = owned_job(db, job_id, user.id)
    search = db.scalar(
        select(SemanticSearch).where(SemanticSearch.id == search_id, SemanticSearch.job_id == job.id).with_for_update()
    )
    if not search:
        raise HTTPException(404, "Search not found")
    if search.status not in ACTIVE:
        raise HTTPException(409, "This search has finished")
    search.status, search.stage, search.completed_at = "cancelled", "cancelled", datetime.now(timezone.utc)
    for item in db.scalars(
        select(SemanticMatch)
        .where(SemanticMatch.search_id == search.id, SemanticMatch.status.in_(ACTIVE))
        .with_for_update()
    ):
        item.status = "cancelled"
    db.commit()
    return search_read(db, search, job)


@router.post("/jobs/{job_id}/score", status_code=202)
async def score(job_id: UUID, payload: ScoringRequest, user: CurrentUser, db: Database, providers: ProviderClient):
    if not db.scalar(select(Job.id).where(Job.id == job_id, Job.owner_id == user.id)):
        raise HTTPException(404, "Job not found")
    try:
        if payload.model not in {model["id"] for model in await providers.models(payload.provider)}:
            raise HTTPException(422, "Choose an available scoring model")
    except ProviderError:
        raise HTTPException(503, "Model discovery failed; refresh models or check provider configuration") from None

    def enqueue():
        try:
            return queue_scoring(db, owned_job(db, job_id, user.id), payload)
        except Exception:
            db.rollback()
            raise

    return await asyncio.to_thread(enqueue)


@router.get("/jobs/{job_id}/batches")
def batches(
    job_id: UUID, user: CurrentUser, db: Database, offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=50)
):
    job = owned_job(db, job_id, user.id)
    records = db.scalars(
        select(ScoringBatch)
        .where(ScoringBatch.job_id == job.id)
        .order_by(ScoringBatch.status.in_(ACTIVE).desc(), ScoringBatch.created_at.desc(), ScoringBatch.id.desc())
        .offset(offset)
        .limit(limit)
    )
    return [batch_read(db, batch) for batch in records]


@router.post("/jobs/{job_id}/batches/{batch_id}/cancel")
def cancel_batch(job_id: UUID, batch_id: UUID, user: CurrentUser, db: Database):
    owned_job(db, job_id, user.id)
    batch = db.scalar(
        select(ScoringBatch).where(ScoringBatch.id == batch_id, ScoringBatch.job_id == job_id).with_for_update()
    )
    if not batch:
        raise HTTPException(404, "Batch not found")
    return cancel_scoring(db, batch)


@router.get("/jobs/{job_id}/ranking")
def ranked(
    job_id: UUID,
    user: CurrentUser,
    db: Database,
    cohort: UUID | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    query: str = Query("", max_length=200),
    email_only: bool = False,
):
    job = owned_job(db, job_id, user.id)
    if cohort and not db.scalar(
        select(ScoringBatch.id).where(ScoringBatch.id == cohort, ScoringBatch.job_id == job.id)
    ):
        raise HTTPException(404, "Scoring cohort not found")
    data = ranking(db, job, cohort)
    rows = data["candidates"]
    if query.strip():
        term = query.strip().casefold()
        rows = [
            row
            for row in rows
            if term
            in (
                row["filename"]
                + " "
                + str(row["contact"].get("name") or "")
                + " "
                + str(row["contact"].get("email") or "")
            ).casefold()
        ]
    if email_only:
        rows = [row for row in rows if row["contact"].get("email")]
    total = len(rows)
    visible = [
        {**row, "result": {key: value for key, value in row["result"].items() if key != "profile"}}
        for row in rows[offset : offset + limit]
    ]
    return {
        "cohort": data["cohort"],
        "candidates": visible,
        "total": total,
        "scored_total": len(data["candidates"]),
        "email_available": sum(bool(row["contact"].get("email")) for row in data["candidates"]),
    }


@router.patch("/jobs/{job_id}/files/{cv_id}/contact")
def contact(job_id: UUID, cv_id: UUID, payload: ContactRequest, user: CurrentUser, db: Database):
    cv = owned_cv(db, job_id, cv_id, user.id)
    cv.screening_contact = {
        **(cv.screening_contact or {}),
        **payload.model_dump(exclude_unset=True),
        "source": "interviewer",
        "confirmed": True,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    db.commit()
    return cv.screening_contact


@router.get("/jobs/{job_id}/ranking/export")
def export(job_id: UUID, user: CurrentUser, db: Database, cohort: UUID | None = None):
    job = owned_job(db, job_id, user.id)
    if cohort and not db.scalar(
        select(ScoringBatch.id).where(ScoringBatch.id == cohort, ScoringBatch.job_id == job.id)
    ):
        raise HTTPException(404, "Scoring cohort not found")
    data = ranking(db, job, cohort)
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["Rank", "Name", "Email", "Phone", "Score", "Match", "Standout", "CV", "Contact confirmed"])

    def safe(value):
        text = str(value or "")
        return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) else text

    for candidate in data["candidates"]:
        contact = candidate["contact"]
        writer.writerow(
            [
                candidate["rank"],
                safe(contact.get("name")),
                safe(contact.get("email")),
                safe(contact.get("phone")),
                candidate["result"]["total_score"],
                candidate["match"]["label"],
                safe(candidate["result"]["exceptional_highlight"]),
                safe(candidate["filename"]),
                "Yes" if contact.get("confirmed") else "No",
            ]
        )
    return Response(
        "\ufeff" + output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="ranked-candidates.csv"', "Cache-Control": "no-store"},
    )


@router.get("/jobs/{job_id}/results/{item_id}")
def result_detail(job_id: UUID, item_id: UUID, user: CurrentUser, db: Database):
    job = owned_job(db, job_id, user.id)
    pair = db.execute(
        select(ScoringItem, ScoringBatch)
        .join(ScoringBatch)
        .where(ScoringItem.id == item_id, ScoringBatch.job_id == job.id, ScoringItem.status == "ready")
    ).first()
    if not pair:
        raise HTTPException(404, "Scored candidate not found")
    item, batch = pair
    cv = owned_cv(db, job_id, item.cv_id, user.id)
    return {
        "id": item.id,
        "cv_id": cv.id,
        "filename": cv.filename,
        "contact": cv.screening_contact or {},
        "result": item.result,
        "sections": cv.sections,
        "match": item.match_snapshot,
        "job_version": batch.job_version,
        "weights": batch.weights,
        "stale": batch.job_version != job.current_version or item.cv_revision != cv.screening_revision,
    }


@router.get("/jobs/{job_id}/files/{cv_id}/score")
def cv_score(job_id: UUID, cv_id: UUID, user: CurrentUser, db: Database):
    job = owned_job(db, job_id, user.id)
    owned_cv(db, job_id, cv_id, user.id)
    identifier = db.scalar(select(ScoringItem.id).join(ScoringBatch).where(ScoringBatch.job_id == job.id,
        ScoringItem.cv_id == cv_id, ScoringItem.status == "ready")
        .order_by(ScoringBatch.created_at.desc(), ScoringItem.created_at.desc(), ScoringItem.id.desc()).limit(1))
    return result_detail(job_id, identifier, user, db) if identifier else None
