from uuid import UUID
from fastapi import HTTPException
from sqlalchemy import select
from app.shared.processing.schemas import ProcessingLimits
from app.shared.processing.service import processing_limits
from app.modules.analysis_reports.assessments.service import build_assessment, save_assessment
from app.modules.analysis_reports.analysis.models import InterviewAnalysis
from app.modules.analysis_reports.analysis.schemas import AnalysisInput
from app.modules.analysis_reports.analysis.service import ACTIVE, queue_analysis
from app.modules.analysis_reports.batches.service import INTERVIEW_STEPS, STEP_TERMINAL, review_source, review_state


def advance_interview(db, batch, item, interview, stage):
    if review_source(db, interview, "interview") != item.source_hash:
        raise HTTPException(409, "Interview, job or CV changed while queued; refresh before resuming")
    steps = {key: dict(value) for key, value in (item.steps or {}).items()}
    if stage is not None:
        advance_stage(db, batch, interview, stage, steps)
    item.steps = steps
    if any(steps.get(kind, {}).get("status") not in STEP_TERMINAL for kind in INTERVIEW_STEPS):
        item.status = "running"
        return
    failures = [value.get("message", "Step needs attention") for value in steps.values() if value["status"] != "succeeded"]
    item.status = "failed" if failures else "succeeded"
    item.error_message = "; ".join(failures)[:300] if failures else None


def advance_stage(db, batch, interview, kind, steps):
    previous = steps.get(kind, {})
    if previous.get("status") in STEP_TERMINAL:
        return
    if kind == "assessment":
        try:
            source_hash, _ = build_assessment(db, interview)
            save_assessment(db, interview, source_hash, commit=False, review_batch_id=batch.id)
            steps[kind] = {"status": "succeeded", "progress": 100, "message": "Assessment and printable report saved"}
        except HTTPException as error:
            steps[kind] = {"status": "blocked", "message": str(error.detail)}
        return
    row = db.scalar(select(InterviewAnalysis).where(InterviewAnalysis.interview_id == interview.id,
        InterviewAnalysis.kind == kind))
    if previous.get("run_id"):
        if not row or row.run_id != UUID(previous["run_id"]):
            steps[kind] = {"status": "failed", "message": "Analysis was superseded; refresh before resuming"}
            return
        if row.status in ACTIVE:
            steps[kind] = {**previous, "status": "running", "progress": row.progress}
            return
        if row.status != "succeeded":
            steps[kind] = {**previous, "status": "failed", "message": row.error_message or "Analysis did not complete"}
            return
    state = review_state(db, interview, kind, ignore_reservation=True)
    if state["status"] == "analyzed":
        steps[kind] = {"status": "succeeded", "progress": 100, "message": "Current saved result reused"}
        return
    if not state["source_hash"]:
        steps[kind] = {"status": "blocked", "message": state["message"]}
        return
    settings = AnalysisInput(provider=batch.settings["provider"], model=batch.settings["model"])
    limits = ProcessingLimits(**{key: batch.settings.get(key, value)
        for key, value in processing_limits(db).model_dump().items()})
    queue_analysis(db, interview, kind, settings, commit=False, limits=limits, review_batch_id=batch.id)
    row = db.scalar(select(InterviewAnalysis).where(InterviewAnalysis.interview_id == interview.id,
        InterviewAnalysis.kind == kind))
    steps[kind] = {"status": "queued", "run_id": str(row.run_id), "progress": 0}
