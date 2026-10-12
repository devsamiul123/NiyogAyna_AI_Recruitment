import asyncio
from datetime import datetime, timezone
from sqlalchemy import select, update
from app.core.config import get_settings
from app.core.logging import log_event
from app.modules.interviews.models import Interview
from app.modules.post_interview.analysis import output_schema, prompt_for, validate_output
from app.modules.post_interview.models import InterviewAnalysis
from app.modules.post_interview.service import ACTIVE, fingerprint, snapshot
from app.modules.screening.analysis import completion
from app.workflows.interview_analysis import build_analysis_graph


class AnalysisStopped(Exception):
    pass


class AnalysisContext:
    def __init__(self, sessions, providers, state):
        self.sessions, self.providers, self.state = sessions, providers, state

    def change(self, **values):
        with self.sessions() as db:
            row = db.scalar(select(InterviewAnalysis).where(InterviewAnalysis.id == self.state["id"]).with_for_update())
            if not row or row.status not in ACTIVE or row.run_id != self.state["run_id"]:
                raise AnalysisStopped()
            for key, value in values.items():
                setattr(row, key, value)
            db.commit()

    async def progress(self, stage, progress, attempt=None):
        values = {"stage": stage, "progress": progress, "status": "running"}
        if attempt is not None:
            values["attempts"] = attempt
        await asyncio.to_thread(self.change, **values)

    async def generate(self):
        state = self.state
        async with asyncio.timeout(state["timeout_seconds"]):
            return await completion(self.providers, state["provider"], state["model"], prompt_for(state["kind"], state["source"]),
                                    output_schema(state["kind"]), state["timeout_seconds"], 12000)

    def validate(self, output):
        return validate_output(self.state["kind"], output, self.state["source"])

    async def retry(self, attempt):
        await asyncio.to_thread(self.change, status="retry_wait", stage="retry", progress=35)
        await asyncio.sleep(min(10, 2 ** attempt))

    async def save(self, result):
        def persist():
            with self.sessions() as db:
                interview = db.scalar(select(Interview).where(Interview.id == self.state["interview_id"]).with_for_update())
                row = db.scalar(select(InterviewAnalysis).where(InterviewAnalysis.id == self.state["id"]).with_for_update())
                if not interview or not row or row.status not in ACTIVE or row.run_id != self.state["run_id"]:
                    raise AnalysisStopped()
                from fastapi import HTTPException
                try:
                    current_hash = fingerprint(snapshot(db, interview, row.kind))
                except HTTPException:
                    current_hash = None
                if current_hash != row.source_hash:
                    row.status, row.stage, row.error_message = "failed", "failed", "Source changed during analysis; review and run again"
                else:
                    row.result, row.status, row.stage, row.progress = result, "succeeded", "complete", 100
                row.finished_at = datetime.now(timezone.utc)
                db.commit()
        await asyncio.to_thread(persist)

    async def fail(self, error):
        message = "The AI response could not be grounded in the transcript; retry or choose another model" if error == "invalid_evidence" else "Analysis timed out; retry or increase the time limit" if error == "timeout" else "AI provider could not complete analysis; check its settings or choose another model"
        await asyncio.to_thread(self.change, status="failed", stage="failed", error_message=message, finished_at=datetime.now(timezone.utc))


class AnalysisWorker:
    def __init__(self, sessions, providers, settings=None):
        self.sessions, self.providers = sessions, providers
        self.settings = settings or get_settings()

    def recover(self):
        with self.sessions() as db:
            for row in db.scalars(select(InterviewAnalysis).where(InterviewAnalysis.status.in_(["running", "retry_wait"]))):
                row.status, row.stage = ("queued", "queued") if row.attempts < row.max_attempts else ("failed", "failed")
                if row.status == "failed":
                    row.error_message = "Worker interrupted after the attempt limit; retry analysis"
            db.commit()

    def claim(self):
        with self.sessions() as db:
            row = db.scalar(select(InterviewAnalysis).where(InterviewAnalysis.status == "queued").order_by(
                InterviewAnalysis.created_at, InterviewAnalysis.id).limit(1).with_for_update(skip_locked=True))
            if not row:
                return None
            changed = db.execute(update(InterviewAnalysis).where(InterviewAnalysis.id == row.id, InterviewAnalysis.status == "queued").values(
                status="running", stage="prepare", started_at=datetime.now(timezone.utc)))
            if changed.rowcount != 1:
                db.rollback()
                return None
            state = {key: getattr(row, key) for key in ["id", "run_id", "interview_id", "kind", "provider", "model", "source", "timeout_seconds", "max_attempts", "attempts"]}
            db.commit()
            return state

    async def run_one(self):
        state = await asyncio.to_thread(self.claim)
        if not state:
            return False
        context = AnalysisContext(self.sessions, self.providers, state)
        try:
            await build_analysis_graph(context).ainvoke({"attempt": state["attempts"], "max_attempts": state["max_attempts"]})
        except AnalysisStopped:
            pass
        except Exception as exc:
            log_event("INTERVIEW_ANALYSIS", "analysis_failed", error_type=type(exc).__name__)
            try:
                await context.fail("processing")
            except AnalysisStopped:
                pass
        return True

    async def run(self, stop):
        await asyncio.to_thread(self.recover)
        async def channel():
            while not stop.is_set():
                try:
                    if await self.run_one():
                        continue
                except Exception as exc:
                    log_event("INTERVIEW_ANALYSIS", "worker_failed", error_type=type(exc).__name__)
                try:
                    await asyncio.wait_for(stop.wait(), timeout=0.5)
                except TimeoutError:
                    pass
        await asyncio.gather(*(channel() for _ in range(self.settings.ai_worker_concurrency)))
