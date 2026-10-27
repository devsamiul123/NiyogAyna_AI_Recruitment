from fastapi import HTTPException
from sqlalchemy import select
from app.modules.analysis_reports.assessments.models import CandidateAssessment
from app.modules.analysis_reports.assessments.service import build_assessment
from app.shared.applications.models import ApplicationCV
from app.modules.analysis_reports.analysis.models import InterviewAnalysis
from app.modules.analysis_reports.analysis.service import ACTIVE, fingerprint, snapshot
from app.modules.analysis_reports.batches.models import ReviewBatch, ReviewItem

INTERVIEW_STEPS = ("qa", "claims", "scores", "quality", "assessment")
KINDS = {*INTERVIEW_STEPS, "assessment", "interview"}
STEP_TERMINAL = {"succeeded", "failed", "blocked", "cancelled"}


def batch_stage(items):
    pending = [item for item in items if item.status in {"queued", "running"}]
    return next((kind for kind in INTERVIEW_STEPS
        if any((item.steps or {}).get(kind, {}).get("status") not in STEP_TERMINAL for item in pending)), None)


def review_source(db, interview, kind):
    if kind == "assessment":
        return build_assessment(db, interview)[0]
    if kind != "interview":
        return fingerprint(snapshot(db, interview, kind))
    source = snapshot(db, interview, "qa")
    cv = db.get(ApplicationCV, interview.cv_id) if interview.cv_id else None
    return fingerprint({"interview": source, "cv": {"id": str(cv.id), "revision": cv.screening_revision,
        "hash": cv.content_hash, "sections": fingerprint(cv.sections)} if cv else None})


def interview_state(db, interview):
    steps = {kind: review_state(db, interview, kind, ignore_reservation=True) for kind in INTERVIEW_STEPS}
    reserved = db.scalar(select(ReviewItem.id).join(ReviewBatch).where(ReviewItem.interview_id == interview.id,
        ReviewBatch.kind.in_([*INTERVIEW_STEPS, "interview"]), ReviewItem.status.in_(["queued", "running"]),
        ReviewBatch.status.in_(["queued", "running"])))
    done = sum(row["status"] == "analyzed" for row in steps.values())
    active = bool(reserved or any(row["status"] == "processing" for row in steps.values()))
    runnable = any(row["source_hash"] and row["status"] != "analyzed" for row in steps.values())
    try:
        source_hash = review_source(db, interview, "interview")
        message = "Current analysis and report saved" if done == len(INTERVIEW_STEPS) else "Run all five steps; current saved steps are reused"
    except HTTPException as error:
        source_hash, message = None, str(error.detail)
    existing = db.scalar(select(InterviewAnalysis.id).where(InterviewAnalysis.interview_id == interview.id).limit(1))
    status = "processing" if active else "analyzed" if done == len(INTERVIEW_STEPS) else "attention" if existing or not source_hash else "not_analyzed"
    return {"status": status, "source_hash": source_hash if runnable and not active else None,
        "message": message, "steps": steps, "completed_steps": done, "progress": round(done / len(INTERVIEW_STEPS) * 100)}


def review_state(db, interview, kind, ignore_reservation=False):
    if kind == "interview":
        return interview_state(db, interview)
    if kind == "assessment":
        query = select(CandidateAssessment).where(CandidateAssessment.interview_id == interview.id)
    else:
        query = select(InterviewAnalysis).where(InterviewAnalysis.interview_id == interview.id, InterviewAnalysis.kind == kind)
    row = db.scalar(query)
    reserved = db.scalar(select(ReviewItem.id).join(ReviewBatch).where(ReviewItem.interview_id == interview.id,
        ReviewBatch.kind.in_([kind, "interview"]),
        ReviewItem.status.in_(["queued", "running"]), ReviewBatch.status.in_(["queued", "running"]))) if not ignore_reservation else None
    if reserved or (kind != "assessment" and row and row.status in ACTIVE):
        return {"status": "processing", "source_hash": None, "progress": row.progress if row and kind != "assessment" else 0,
            "message": "Background work is in progress"}
    try:
        source_hash = review_source(db, interview, kind)
    except HTTPException as exc:
        status = "attention"
        if kind == "assessment" and not row:
            attempt = db.execute(select(ReviewItem, ReviewBatch.kind).join(ReviewBatch).where(
                ReviewItem.interview_id == interview.id, ReviewBatch.kind.in_(["assessment", "interview"])
            ).order_by(ReviewItem.created_at.desc(), ReviewItem.id.desc()).limit(1)).first()
            step_status = None
            if attempt:
                item, batch_kind = attempt
                step_status = (item.steps or {}).get(kind, {}).get("status") if batch_kind == "interview" else item.status
            if step_status not in {"failed", "blocked"}:
                status = "not_analyzed"
        return {"status": status, "source_hash": None, "message": exc.detail}
    if row and row.source_hash == source_hash and (kind == "assessment" or row.status == "succeeded") and row.result:
        message = "Current results saved"
        if kind == "qa" and row.result.get("conversation_status") in {"no_interview", "uncertain"}:
            message = "No interview conversation detected" if row.result["conversation_status"] == "no_interview" else "Insufficient interview evidence; review saved gaps"
        if kind == "assessment" and row.result.get("position") == "Insufficient interview evidence":
            message = "Saved assessment has insufficient interview evidence"
        return {"status": "analyzed", "source_hash": source_hash, "message": message}
    return {"status": "attention" if row else "not_analyzed", "source_hash": source_hash,
            "message": "Sources changed or previous processing needs attention" if row else "Ready to process"}


def batch_read(db, batch):
    items = db.scalars(select(ReviewItem).where(ReviewItem.batch_id == batch.id).order_by(ReviewItem.created_at, ReviewItem.id)).all()
    counts = {status: sum(row.status == status for row in items) for status in ["queued", "running", "succeeded", "failed", "cancelled"]}
    status = batch.status
    if status != "cancelled":
        if counts["queued"] or counts["running"]:
            status = "running" if counts["running"] or counts["succeeded"] or counts["failed"] else "queued"
        else:
            status = "failed" if counts["failed"] else "succeeded"
    return {"id": batch.id, "kind": batch.kind, "status": status, "created_at": batch.created_at,
            "stage": batch_stage(items) if batch.kind == "interview" and status in ACTIVE else None,
            "counts": counts, "total": len(items), "items": [{"interview_id": row.interview_id, "status": row.status,
                "error_message": row.error_message, "steps": row.steps} for row in items]}
