from uuid import UUID
from fastapi import HTTPException
from sqlalchemy import select
from app.modules.admin.schemas import ProcessingLimits
from app.modules.admin.service import processing_limits
from app.modules.assessments.service import build_assessment, save_assessment
from app.modules.post_interview.models import InterviewAnalysis
from app.modules.post_interview.schemas import AnalysisInput
from app.modules.post_interview.service import ACTIVE, queue_analysis
from app.modules.reviews.service import INTERVIEW_STEPS, review_source, review_state


def advance_interview(db, batch, item, interview):
    if review_source(db, interview, "interview") != item.source_hash:
        raise HTTPException(409, "Interview, job or CV changed while queued; refresh before resuming")
    steps = {key: dict(value) for key, value in (item.steps or {}).items()}
    for kind in INTERVIEW_STEPS:
        previous = steps.get(kind, {})
        if previous.get("status") in {"failed", "blocked", "cancelled"}:
            continue
        if kind == "assessment":
            try:
                source_hash, _ = build_assessment(db, interview)
                save_assessment(db, interview, source_hash, commit=False, review_batch_id=batch.id)
                steps[kind] = {"status": "succeeded", "progress": 100, "message": "Assessment and printable report saved"}
            except HTTPException as error:
                steps[kind] = {"status": "blocked", "message": str(error.detail)}
            continue
        row = db.scalar(select(InterviewAnalysis).where(InterviewAnalysis.interview_id == interview.id,
            InterviewAnalysis.kind == kind))
        if previous.get("run_id"):
            if not row or row.run_id != UUID(previous["run_id"]):
                steps[kind] = {"status": "failed", "message": "Analysis was superseded; refresh before resuming"}
                continue
            if row.status in ACTIVE:
                steps[kind] = {**previous, "status": "running", "progress": row.progress}
                item.steps, item.status = steps, "running"
                return
            if row.status != "succeeded":
                steps[kind] = {**previous, "status": "failed", "message": row.error_message or "Analysis did not complete"}
                continue
        state = review_state(db, interview, kind, ignore_reservation=True)
        if state["status"] == "analyzed":
            steps[kind] = {"status": "succeeded", "progress": 100, "message": "Current saved result reused"}
            continue
        if not state["source_hash"]:
            steps[kind] = {"status": "blocked", "message": state["message"]}
            continue
        settings = AnalysisInput(provider=batch.settings["provider"], model=batch.settings["model"])
        limits = ProcessingLimits(**{key: batch.settings.get(key, value)
            for key, value in processing_limits(db).model_dump().items()})
        queue_analysis(db, interview, kind, settings, commit=False, limits=limits, review_batch_id=batch.id)
        row = db.scalar(select(InterviewAnalysis).where(InterviewAnalysis.interview_id == interview.id,
            InterviewAnalysis.kind == kind))
        steps[kind] = {"status": "queued", "run_id": str(row.run_id), "progress": 0}
        item.steps, item.status = steps, "running"
        return
    item.steps = steps
    failures = [value.get("message", "Step needs attention") for value in steps.values() if value["status"] != "succeeded"]
    item.status = "failed" if failures else "succeeded"
    item.error_message = "; ".join(failures)[:300] if failures else None
