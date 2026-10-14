import asyncio
from fastapi import HTTPException
from sqlalchemy import select
from app.core.logging import log_event
from app.modules.assessments.service import build_assessment, save_assessment
from app.modules.interviews.models import Interview
from app.modules.jobs.models import Job
from app.modules.post_interview.models import InterviewAnalysis
from app.modules.post_interview.schemas import AnalysisInput
from app.modules.post_interview.service import ACTIVE, fingerprint, queue_analysis, snapshot
from app.modules.reviews.models import ReviewBatch, ReviewItem


class ReviewWorker:
    def __init__(self, sessions):
        self.sessions = sessions

    def run_one(self):
        with self.sessions() as db:
            batches = db.scalars(select(ReviewBatch).where(ReviewBatch.status.in_(["queued", "running"]))
                .order_by(ReviewBatch.created_at, ReviewBatch.id)).all()
            for batch in batches:
                job = db.scalar(select(Job).where(Job.id == batch.job_id).with_for_update())
                batch = db.scalar(select(ReviewBatch).where(ReviewBatch.id == batch.id).with_for_update().execution_options(populate_existing=True))
                if not batch or batch.status == "cancelled":
                    continue
                items = db.scalars(select(ReviewItem).where(ReviewItem.batch_id == batch.id).order_by(ReviewItem.created_at, ReviewItem.id).with_for_update()).all()
                for item in items:
                    if item.status == "running":
                        row = db.scalar(select(InterviewAnalysis).where(InterviewAnalysis.interview_id == item.interview_id, InterviewAnalysis.kind == batch.kind))
                        if not row or row.run_id != item.run_id:
                            item.status, item.error_message = "failed", "Analysis was superseded; refresh before retrying"
                        elif row.status not in ACTIVE:
                            item.status = row.status if row.status in {"succeeded", "cancelled"} else "failed"
                            item.error_message = row.error_message
                    if item.status != "queued":
                        continue
                    if not job or job.owner_id != batch.owner_id:
                        item.status, item.error_message = "failed", "Job ownership changed"
                        continue
                    interview = db.scalar(select(Interview).where(Interview.id == item.interview_id).with_for_update())
                    if not interview:
                        item.status, item.error_message = "failed", "Interview is no longer available"
                        continue
                    try:
                        source_hash = build_assessment(db, interview)[0] if batch.kind == "assessment" else fingerprint(snapshot(db, interview, batch.kind))
                        if source_hash != item.source_hash:
                            raise HTTPException(409, "Sources changed while queued; refresh before retrying")
                        if batch.kind == "assessment":
                            save_assessment(db, interview, item.source_hash, commit=False)
                            item.status = "succeeded"
                        else:
                            queue_analysis(db, interview, batch.kind, AnalysisInput(**batch.settings), commit=False)
                            row = db.scalar(select(InterviewAnalysis).where(InterviewAnalysis.interview_id == interview.id, InterviewAnalysis.kind == batch.kind))
                            item.run_id, item.status = row.run_id, "running"
                    except HTTPException as exc:
                        if exc.status_code == 429:
                            break
                        item.status, item.error_message = "failed", str(exc.detail)[:300]
                    break
                batch.status = "running" if any(row.status in {"queued", "running"} for row in items) else "failed" if any(row.status == "failed" for row in items) else "succeeded"
                db.commit()
            return bool(batches)

    async def run(self, stop):
        while not stop.is_set():
            try:
                await asyncio.to_thread(self.run_one)
            except Exception as error:
                log_event("REVIEW", "worker_failed", error_type=type(error).__name__)
            try:
                await asyncio.wait_for(stop.wait(), timeout=1)
            except TimeoutError:
                pass
