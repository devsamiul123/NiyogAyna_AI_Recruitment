from fastapi import HTTPException
from sqlalchemy import select
from app.modules.assessments.models import CandidateAssessment
from app.modules.assessments.service import build_assessment
from app.modules.post_interview.models import InterviewAnalysis
from app.modules.post_interview.service import ACTIVE, fingerprint, snapshot
from app.modules.reviews.models import ReviewBatch, ReviewItem

KINDS = {"qa", "claims", "scores", "quality", "assessment"}


def review_state(db, interview, kind):
    if kind == "assessment":
        query = select(CandidateAssessment).where(CandidateAssessment.interview_id == interview.id)
    else:
        query = select(InterviewAnalysis).where(InterviewAnalysis.interview_id == interview.id, InterviewAnalysis.kind == kind)
    row = db.scalar(query)
    reserved = db.scalar(select(ReviewItem.id).join(ReviewBatch).where(ReviewItem.interview_id == interview.id,
        ReviewBatch.kind == kind, ReviewItem.status.in_(["queued", "running"]), ReviewBatch.status.in_(["queued", "running"])))
    if reserved or (kind != "assessment" and row and row.status in ACTIVE):
        return {"status": "processing", "source_hash": None, "message": "Background work is in progress"}
    try:
        source_hash = build_assessment(db, interview)[0] if kind == "assessment" else fingerprint(snapshot(db, interview, kind))
    except HTTPException as exc:
        return {"status": "attention", "source_hash": None, "message": exc.detail}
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
            "counts": counts, "total": len(items), "items": [{"interview_id": row.interview_id, "status": row.status,
                "error_message": row.error_message} for row in items]}
