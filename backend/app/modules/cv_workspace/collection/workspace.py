from sqlalchemy import select
from app.shared.applications.models import ApplicationCV
from app.shared.applications.service import cv_read
from app.modules.cv_workspace.screening.models import ScoringBatch
from app.modules.cv_workspace.screening.service import batch_read, ranking


def collection_rows(db, job, query, offset, limit):
    scores = {str(row["cv_id"]): row for row in ranking(db, job)["candidates"]}
    files = db.scalars(query.order_by(ApplicationCV.created_at.desc(), ApplicationCV.id)).all()
    files.sort(key=lambda cv: (bool(scores.get(str(cv.id), {}).get("stale", True)), -scores.get(str(cv.id), {}).get("result", {}).get("total_score", -1)))
    return [{**cv_read(cv), "screening": {
        "name": scores[str(cv.id)]["contact"].get("name"), "email": scores[str(cv.id)]["contact"].get("email"),
        "score": scores[str(cv.id)]["result"]["total_score"], "rank": scores[str(cv.id)]["rank"],
        "stale": scores[str(cv.id)]["stale"],
    } if str(cv.id) in scores else None} for cv in files[offset:offset + limit]]


def scoring_queue(db, job_id):
    rows = db.scalars(select(ScoringBatch).where(ScoringBatch.job_id == job_id, ScoringBatch.status.in_(["queued", "running"])))
    return [batch_read(db, row) for row in rows]
