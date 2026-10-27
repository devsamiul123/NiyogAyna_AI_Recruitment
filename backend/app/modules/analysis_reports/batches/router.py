from datetime import datetime, timezone
from uuid import UUID
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import case, func, select
from app.integrations.ai import ProviderError
from app.shared.ai.dependencies import ProviderClient
from app.shared.processing.service import processing_limits
from app.shared.auth.dependencies import CurrentUser, Database
from app.modules.candidates.models import Candidate
from app.modules.interviews.models import Interview
from app.modules.jobs.service import owned_job, read_owned_job
from app.modules.analysis_reports.analysis.models import InterviewAnalysis
from app.modules.analysis_reports.analysis.schemas import AnalysisInput
from app.modules.analysis_reports.analysis.service import ACTIVE
from app.modules.analysis_reports.batches.models import ReviewBatch, ReviewItem
from app.modules.analysis_reports.batches.service import INTERVIEW_STEPS, KINDS, batch_read, review_state

router = APIRouter(tags=["Analysis and report workflows"])


@router.get("/jobs/{job_id}/batches/history", include_in_schema=False)
@router.get("/jobs/{job_id}/batches")
def list_review_batches(job_id: UUID, user: CurrentUser, db: Database):
    read_owned_job(db, job_id, user)
    rows = db.scalars(select(ReviewBatch).where(ReviewBatch.job_id == job_id, ReviewBatch.owner_id == user.id)
        .order_by(case((ReviewBatch.status.in_(["queued", "running"]), 0), else_=1), ReviewBatch.created_at.desc(), ReviewBatch.id).limit(30)).all()
    return [batch_read(db, row) for row in rows]


@router.get("/jobs/{job_id}/{kind}", include_in_schema=False)
@router.get("/jobs/{job_id}/reviews/{kind}")
def list_reviews(job_id: UUID, kind: str, user: CurrentUser, db: Database,
                 status: str = "not_analyzed", search: str = Query("", max_length=200),
                 offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    read_owned_job(db, job_id, user)
    if kind not in KINDS or status not in {"all", "analyzed", "not_analyzed", "attention"}:
        raise HTTPException(422, "Choose a supported review and filter")
    records = db.execute(select(Interview, Candidate.full_name).join(Candidate).where(
        Interview.job_id == job_id, Interview.status == "completed").order_by(Interview.scheduled_at.desc(), Interview.id)).all()
    counts = {key: 0 for key in ["analyzed", "not_analyzed", "attention", "processing"]}
    entries = []
    ready = 0
    step_counts = {key: 0 for key in INTERVIEW_STEPS}
    for interview, name in records:
        state = review_state(db, interview, kind)
        counts[state["status"]] += 1
        ready += state["status"] in {"not_analyzed", "attention"} and bool(state["source_hash"])
        for key, step in state.get("steps", {}).items():
            step_counts[key] += step["status"] == "analyzed"
        if search.casefold() not in name.casefold():
            continue
        if status != "all" and state["status"] != status and not (status == "not_analyzed" and state["status"] == "processing"):
            continue
        entries.append({"id": interview.id, "name": name, "scheduled_at": interview.scheduled_at, "synthetic": interview.synthetic,
                        "selectable": state["status"] in {"not_analyzed", "attention"} and bool(state["source_hash"]), **state})
    return {"entries": entries[offset:offset + limit], "total": len(entries), "counts": counts,
        "interview_total": len(records), "ready": ready, "step_counts": step_counts}


class BatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    interview_ids: list[UUID] | None = Field(default=None, min_length=1, max_length=100)
    settings: AnalysisInput | None = None


@router.post("/jobs/{job_id}/{kind}", status_code=202, include_in_schema=False)
@router.post("/jobs/{job_id}/reviews/{kind}", status_code=202)
async def queue_review_batch(job_id: UUID, kind: str, payload: BatchInput, user: CurrentUser, db: Database, providers: ProviderClient):
    read_owned_job(db, job_id, user)
    if kind not in KINDS or (payload.interview_ids and len(set(payload.interview_ids)) != len(payload.interview_ids)):
        raise HTTPException(422, "Choose a supported review and unique interviews")
    if kind != "assessment":
        if not payload.settings:
            raise HTTPException(422, "Choose a text AI model")
        try:
            if payload.settings.model not in {row["id"] for row in await providers.models(payload.settings.provider)}:
                raise HTTPException(422, "Choose an available text generation model")
        except ProviderError:
            raise HTTPException(503, "Model discovery failed; check provider settings") from None
    owned_job(db, job_id, user.id)
    identifiers = payload.interview_ids
    if identifiers is None:
        if kind != "interview":
            raise HTTPException(422, "Select interviews to process")
        candidates = db.scalars(select(Interview).where(Interview.job_id == job_id, Interview.status == "completed")
            .order_by(Interview.created_at, Interview.id)).all()
        identifiers = [record.id for record in candidates if (state := review_state(db, record, kind))["source_hash"]][:100]
        if not identifiers:
            raise HTTPException(409, "No new or retryable interviews are ready for analysis")
    if db.scalar(select(func.count()).select_from(ReviewBatch).where(ReviewBatch.status.in_(["queued", "running"]))) >= 20:
        raise HTTPException(429, "Review queue is full; wait for active batches")
    records = db.scalars(select(Interview).where(Interview.id.in_(identifiers), Interview.job_id == job_id).with_for_update()).all()
    if len(records) != len(identifiers):
        raise HTTPException(404, "Interview not found for this job")
    states = [(row, review_state(db, row, kind)) for row in records]
    if any(state["status"] in {"analyzed", "processing"} or not state["source_hash"] for _, state in states):
        raise HTTPException(409, "Selection changed or prerequisites are missing; refresh and select eligible interviews")
    batch = ReviewBatch(job_id=job_id, owner_id=user.id, kind=kind,
        settings={**payload.settings.model_dump(), **processing_limits(db).model_dump()} if payload.settings else {})
    db.add(batch)
    db.flush()
    db.add_all([ReviewItem(batch_id=batch.id, interview_id=row.id, source_hash=state["source_hash"]) for row, state in states])
    db.commit()
    return batch_read(db, batch)


@router.post("/batches/{batch_id}/cancel")
def cancel_review_batch(batch_id: UUID, user: CurrentUser, db: Database):
    batch = db.get(ReviewBatch, batch_id)
    if not batch or batch.owner_id != user.id:
        raise HTTPException(404, "Review batch not found")
    owned_job(db, batch.job_id, user.id)
    batch = db.scalar(select(ReviewBatch).where(ReviewBatch.id == batch_id).with_for_update())
    for item in db.scalars(select(ReviewItem).where(ReviewItem.batch_id == batch.id, ReviewItem.status.in_(["queued", "running"])).with_for_update()):
        if batch.kind == "interview":
            for key, step in (item.steps or {}).items():
                if not step.get("run_id"):
                    continue
                analysis = db.scalar(select(InterviewAnalysis).where(InterviewAnalysis.interview_id == item.interview_id,
                    InterviewAnalysis.kind == key, InterviewAnalysis.run_id == UUID(step["run_id"])).with_for_update())
                if analysis and analysis.status in ACTIVE:
                    analysis.status, analysis.stage, analysis.finished_at = "cancelled", "cancelled", datetime.now(timezone.utc)
            item.steps = {key: {**step, "status": "cancelled"} if step.get("status") in {"queued", "running"} else step
                for key, step in (item.steps or {}).items()}
        elif item.run_id:
            analysis = db.scalar(select(InterviewAnalysis).where(InterviewAnalysis.interview_id == item.interview_id,
                InterviewAnalysis.kind == batch.kind, InterviewAnalysis.run_id == item.run_id).with_for_update())
            if analysis and analysis.status in ACTIVE:
                analysis.status, analysis.stage, analysis.finished_at = "cancelled", "cancelled", datetime.now(timezone.utc)
        item.status = "cancelled"
    batch.status = "cancelled"
    db.commit()
    return batch_read(db, batch)
