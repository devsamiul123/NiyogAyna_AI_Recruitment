import asyncio
from fastapi import HTTPException
from sqlalchemy import select
from app.core.logging import log_event
from app.shared.processing.schemas import ProcessingLimits
from app.shared.processing.service import processing_limits
from app.modules.analysis_reports.assessments.service import build_assessment, save_assessment
from app.modules.interviews.models import Interview
from app.modules.jobs.models import Job
from app.modules.analysis_reports.analysis.models import InterviewAnalysis
from app.modules.analysis_reports.analysis.schemas import AnalysisInput
from app.modules.analysis_reports.analysis.service import ACTIVE, fingerprint, queue_analysis, snapshot
from app.modules.analysis_reports.batches.models import ReviewBatch, ReviewItem
from app.modules.analysis_reports.batches.interview_workflow import advance_interview
from app.modules.analysis_reports.batches.service import STEP_TERMINAL, batch_stage


class InterviewReviewWorker:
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
                stage = batch_stage(items) if batch.kind == "interview" else None
                for item in items:
                    if batch.kind == "interview" and item.status in {"queued", "running"}:
                        if (item.steps or {}).get(stage, {}).get("status") in STEP_TERMINAL:
                            continue
                        try:
                            interview = db.scalar(select(Interview).where(Interview.id == item.interview_id).with_for_update())
                            if not job or job.owner_id != batch.owner_id or not interview:
                                raise HTTPException(409, "Job or interview access changed")
                            advance_interview(db, batch, item, interview, stage)
                        except HTTPException as error:
                            if error.status_code == 429:
                                break
                            item.status, item.error_message = "failed", str(error.detail)[:300]
                        break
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
                            save_assessment(db, interview, item.source_hash, commit=False, review_batch_id=batch.id)
                            item.status = "succeeded"
                        else:
                            limits = ProcessingLimits(**{key: batch.settings.get(key, value)
                                for key, value in processing_limits(db).model_dump().items()})
                            queue_analysis(db, interview, batch.kind, AnalysisInput(provider=batch.settings["provider"],
                                model=batch.settings["model"]), commit=False, limits=limits, review_batch_id=batch.id)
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
