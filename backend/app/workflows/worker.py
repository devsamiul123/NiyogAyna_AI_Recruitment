from app.modules.interviews.identity_retention import IdentityRetentionWorker
import asyncio
import logging
import signal
from datetime import datetime, timezone
from time import monotonic, perf_counter
import httpx
from langsmith.run_helpers import tracing_context
from sqlalchemy import select, update
from app.core.config import get_settings
from app.core.logging import log_event, setup_logging
from app.db.session import SessionLocal, engine
from app.integrations.ai import Providers
from app.modules.ai.models import AIJob, WorkerHeartbeat
from app.modules.ai.service import record_update
from app.workflows.graph import build_graph
from app.modules.documents.worker import DocumentWorker
from app.modules.jobs.generation import GenerationContext, GenerationStopped
from app.modules.jobs.models import Job
from app.workflows.job_description import build_job_graph
from app.integrations.publishing import PostingPlatforms
from app.modules.publishing.worker import PostingWorker
from app.modules.applications.worker import ApplicationWorker
from app.modules.cvs.worker import CVWorker
from app.modules.cvs.drive import DriveWorker, GoogleDrive
from app.modules.screening.worker import ScreeningWorker
from app.modules.screening.embeddings import Embeddings
from app.modules.invitations.worker import InvitationWorker
from app.integrations.mail import Mailer
from app.modules.interviews.transcript_worker import TranscriptWorker
from app.modules.post_interview.worker import AnalysisWorker
from app.modules.reviews.worker import ReviewWorker
from app.modules.cvs.transcript_generation_worker import TranscriptGenerationWorker

class JobRemoved(Exception):
    pass

class Worker:
    def __init__(self, session_factory, providers, settings=None, sleep=asyncio.sleep):
        self.sessions, self.providers = session_factory, providers
        self.settings, self.sleep = settings or get_settings(), sleep

    def heartbeat(self):
        with self.sessions() as db:
            heartbeat = db.get(WorkerHeartbeat, "ai")
            if heartbeat:
                heartbeat.last_seen = datetime.now(timezone.utc)
            else:
                db.add(WorkerHeartbeat(name="ai", last_seen=datetime.now(timezone.utc)))
            db.commit()

    def claim(self):
        with self.sessions() as db:
            job = db.scalar(select(AIJob).where(AIJob.status == "queued").order_by(AIJob.created_at, AIJob.id).limit(1))
            if not job:
                return None
            changed = db.execute(update(AIJob).where(AIJob.id == job.id, AIJob.status == "queued").values(status="running"))
            if changed.rowcount != 1:
                db.rollback()
                return None
            record_update(db, job, "AI worker started", status="running", stage="prepare", progress=5)
            target = db.get(Job, job.target_job_id) if job.target_job_id else None
            return {"workflow": job.workflow, "target_job_id": str(job.target_job_id) if job.target_job_id else None,
                    "owner_id": job.owner_id, "title": job.input_title or (target.title if target else ""), "job_id": str(job.id), "provider": job.provider, "model": job.model,
                    "prompt": job.input_description if job.workflow == "job_revision" else job.prompt,
                    "revision_prompt": job.prompt if job.workflow == "job_revision" else None,
                    "attempts": job.attempts, "max_attempts": job.max_attempts}

    def update(self, job_id, message, **changes):
        from uuid import UUID
        with self.sessions() as db:
            job = db.get(AIJob, UUID(job_id))
            if not job:
                raise JobRemoved()
            record_update(db, job, message, **changes)

    def recover(self):
        with self.sessions() as db:
            jobs = db.scalars(select(AIJob).where(AIJob.status.in_(["running", "retry_wait"]))).all()
            for job in jobs:
                record_update(db, job, "Previous worker stopped before completion", status="failed", stage="interrupted",
                              error_code="interrupted", error_message="Worker was interrupted; retry this request", next_retry_at=None)
            return len(jobs)

    async def execute(self, state):
        started = perf_counter()
        async def report(message, **changes):
            await asyncio.to_thread(self.update, state["job_id"], message, **changes)
        try:
            if state.get("workflow") in {"job_description", "job_revision"}:
                context = GenerationContext(self.sessions, state["target_job_id"], state["owner_id"], state["job_id"])
                graph = build_job_graph(self.providers, report, context, self.settings, self.sleep)
            else:
                graph = build_graph(self.providers, report, self.settings, self.sleep)
            with tracing_context(enabled=False):
                await graph.ainvoke(state, config={"recursion_limit": 40})
        except (JobRemoved, GenerationStopped):
            log_event("WORKFLOW", "deleted_job_discarded", job_id=state["job_id"])
        except asyncio.CancelledError:
            try:
                await report("Worker stopped before completion", status="failed", stage="interrupted", error_code="interrupted",
                             error_message="Worker was interrupted; retry this request", next_retry_at=None)
            except JobRemoved:
                pass
            raise
        except Exception as exc:
            log_event("WORKFLOW", "job_exception", level=logging.ERROR, job_id=state["job_id"], error_code="internal", error_type=type(exc).__name__)
            try:
                await report("AI workflow could not complete", status="failed", stage="failed", error_code="internal",
                             error_message="AI workflow could not complete; retry or check worker logs", next_retry_at=None)
            except JobRemoved:
                pass
        finally:
            log_event("WORKFLOW", "job_finished", job_id=state["job_id"], duration_ms=round((perf_counter() - started) * 1000))

    async def run_one(self):
        await asyncio.to_thread(self.heartbeat)
        state = await asyncio.to_thread(self.claim)
        if state:
            await self.execute(state)
        return state is not None

    async def run(self, stop):
        recovered = await asyncio.to_thread(self.recover)
        log_event("SYSTEM", "worker_started", count=recovered)
        tasks = set()
        last_heartbeat = 0
        try:
            while not stop.is_set():
                if monotonic() - last_heartbeat >= 5:
                    try:
                        await asyncio.to_thread(self.heartbeat)
                        last_heartbeat = monotonic()
                    except Exception as exc:
                        log_event("WORKFLOW", "worker_heartbeat_failed", level=logging.ERROR, error_code="database", error_type=type(exc).__name__)
                for task in list(tasks):
                    if task.done():
                        tasks.remove(task)
                        try:
                            task.result()
                        except Exception as exc:
                            log_event("WORKFLOW", "worker_task_failed", level=logging.ERROR, error_code="database", error_type=type(exc).__name__)
                if len(tasks) < self.settings.ai_worker_concurrency:
                    try:
                        state = await asyncio.to_thread(self.claim)
                        if state:
                            tasks.add(asyncio.create_task(self.execute(state)))
                            continue
                    except Exception as exc:
                        log_event("WORKFLOW", "worker_poll_failed", level=logging.ERROR, error_code="database", error_type=type(exc).__name__)
                try:
                    await asyncio.wait_for(stop.wait(), timeout=0.5)
                except TimeoutError:
                    pass
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            log_event("SYSTEM", "worker_stopped")

async def main():
    setup_logging("worker")
    settings = get_settings()
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in [signal.SIGTERM, signal.SIGINT]:
        try:
            loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, RuntimeError):
            pass
    try:
        with httpx.Client(timeout=30, follow_redirects=False) as drive_client:
            await run_workers(stop, settings, drive_client)
    finally:
        engine.dispose()


async def run_workers(stop, settings, drive_client):
    async with httpx.AsyncClient(timeout=httpx.Timeout(settings.ai_timeout_seconds, connect=10), follow_redirects=False) as client:
        await asyncio.gather(
            Worker(SessionLocal, Providers(client, settings, SessionLocal), settings).run(stop),
            DocumentWorker(SessionLocal).run(stop),
            TranscriptWorker(SessionLocal).run(stop),
            AnalysisWorker(SessionLocal, Providers(client, settings, SessionLocal), settings).run(stop),
            ReviewWorker(SessionLocal).run(stop),
            TranscriptGenerationWorker(SessionLocal, Providers(client, settings, SessionLocal)).run(stop),
            IdentityRetentionWorker(SessionLocal).run(stop),
            InvitationWorker(SessionLocal, Mailer(settings)).run(stop),
            PostingWorker(SessionLocal, PostingPlatforms(client, settings), settings).run(stop),
            ApplicationWorker(SessionLocal).run(stop),
            ScreeningWorker(SessionLocal, Embeddings(client, settings), Providers(client, settings, SessionLocal), settings).run(stop),
            CVWorker(SessionLocal, Providers(client, settings, SessionLocal), settings).run(stop),
            DriveWorker(SessionLocal, GoogleDrive(drive_client, settings)).run(stop),
        )

if __name__ == "__main__":
    asyncio.run(main())
