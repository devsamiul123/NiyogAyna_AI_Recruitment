import asyncio
import json
import os
import signal
import queue
import subprocess
import sys
import threading
from datetime import datetime, timezone
from time import monotonic
from sqlalchemy import select, update
from app.core.config import get_settings
from app.core.logging import log_event
from app.integrations.ai import ProviderError
from app.shared.applications.models import ApplicationCV
from app.shared.applications.service import cv_path
from app.modules.cv_workspace.collection.models import CVExtractionBatch, CVExtractionItem
from app.modules.cv_workspace.collection.profile import extract_profile
from app.modules.cv_workspace.collection.service import finish_batch, sync_status
from app.modules.jobs.models import Job


PROFILE_ERRORS = {
    "rate_limit": "Provider rate limit or quota was reached; wait, check the provider account or choose another provider",
    "provider_auth": "Provider credentials or model access were rejected; check the configured API key and permissions",
    "provider_billing": "Provider credits or billing are required; check the account or choose another provider",
    "model_unavailable": "Profile model is unavailable; choose another model and retry",
    "context_limit": "CV exceeds this model's context limit; choose a model with a larger context",
    "response_truncated": "Profile output exceeded the model response limit; retry or choose another model",
    "provider_safety": "Provider safety filters blocked profile extraction; review the CV or choose another model",
    "not_configured": "Profile provider is not configured; choose another provider",
    "connection": "Profile provider connection was interrupted; retry when it is available",
    "invalid_sections": "Provider could not generate a valid profile; retry or choose another model",
    "provider_http": "Provider rejected the profile request parameters; choose another model or check provider limits",
}


class CVRemoved(Exception):
    pass


def read_cv(path, file_type, report, timeout_seconds=120, check=None):
    process = subprocess.Popen([sys.executable, "-m", "app.modules.cv_workspace.collection.extract", str(path), file_type], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=os.name != "nt")
    messages = queue.Queue(maxsize=64)

    def read_lines():
        try:
            for line in process.stdout:
                if len(line) > 12 * 1024 * 1024:
                    messages.put(None)
                    return
                messages.put(line)
        finally:
            messages.put(None)

    reader = threading.Thread(target=read_lines, daemon=True)
    reader.start()
    deadline, sections, error, size = monotonic() + timeout_seconds, None, None, 0
    try:
        while monotonic() < deadline:
            if check:
                check()
            try:
                line = messages.get(timeout=min(1, max(0.01, deadline - monotonic())))
            except queue.Empty:
                continue
            if line is None:
                break
            size += len(line)
            if size > 12 * 1024 * 1024:
                raise ValueError("CV extraction output exceeds processing limits")
            payload = json.loads(line)
            if "stage" in payload:
                stage = payload["stage"]
                report(stage, 30 + min(30, round(payload["current"] / max(payload["total"], 1) * 30)))
            elif "sections" in payload:
                sections = payload["sections"]
            elif "error" in payload:
                error = payload["error"]
        else:
            raise ValueError("CV extraction timed out; simplify the file and upload again")
        process.wait(timeout=max(0.01, deadline - monotonic()))
        if process.returncode != 0 or not sections and not error:
            raise ValueError("CV is unreadable or exceeds processing limits")
        if error:
            raise ValueError(error)
        return sections
    finally:
        if process.poll() is None:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
                if process.poll() is None:
                    process.kill()
            else:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        process.wait()
        reader.join(timeout=1)
        process.stdout.close()


class CVWorker:
    def __init__(self, sessions, providers, settings=None):
        self.sessions, self.providers = sessions, providers
        self.settings = settings or get_settings()

    def recover(self):
        with self.sessions() as db:
            for batch in db.scalars(select(CVExtractionBatch).where(CVExtractionBatch.status == "running")).all():
                db.scalar(select(Job.id).where(Job.id == batch.job_id).with_for_update())
                db.refresh(batch, with_for_update=True)
                if batch.status != "running":
                    continue
                for item in db.scalars(select(CVExtractionItem).where(CVExtractionItem.batch_id == batch.id, CVExtractionItem.status == "running")):
                    status = "failed" if item.attempts >= batch.max_attempts else "queued"
                    item.status, item.stage, item.progress = status, status, 100 if status == "failed" else 0
                    item.error_message = "Worker stopped at the attempt limit; retry this CV in a new batch" if status == "failed" else None
                    if cv := db.get(ApplicationCV, item.cv_id):
                        sync_status(cv, batch.operation, status, error=item.error_message)
                db.flush()
                if not finish_batch(db, batch):
                    batch.status = "queued"
            db.commit()

    def claim(self):
        with self.sessions() as db:
            existing = db.scalar(select(CVExtractionBatch.id).where(CVExtractionBatch.status == "running").limit(1))
            if existing:
                return existing
            candidate = db.execute(select(CVExtractionBatch.id, CVExtractionBatch.job_id).where(CVExtractionBatch.status == "queued")
                                   .order_by(CVExtractionBatch.created_at, CVExtractionBatch.sequence, CVExtractionBatch.id).limit(1)).first()
            if not candidate:
                return None
            if not db.scalar(select(Job.id).where(Job.id == candidate.job_id).with_for_update(skip_locked=True)):
                return None
            batch = db.scalar(select(CVExtractionBatch).where(CVExtractionBatch.id == candidate.id, CVExtractionBatch.status == "queued")
                              .with_for_update(skip_locked=True))
            if not batch:
                return None
            changed = db.execute(update(CVExtractionBatch).where(CVExtractionBatch.id == batch.id, CVExtractionBatch.status == "queued")
                                 .values(status="running", started_at=datetime.now(timezone.utc)))
            if changed.rowcount != 1:
                db.rollback()
                return None
            db.commit()
            return batch.id

    def next_item(self, batch_id):
        with self.sessions() as db:
            job_id = db.scalar(select(CVExtractionBatch.job_id).where(CVExtractionBatch.id == batch_id))
            if not job_id:
                return None
            db.scalar(select(Job.id).where(Job.id == job_id).with_for_update())
            batch = db.scalar(select(CVExtractionBatch).where(CVExtractionBatch.id == batch_id).with_for_update())
            if not batch or batch.status != "running":
                return None
            item = db.scalar(select(CVExtractionItem).where(CVExtractionItem.batch_id == batch_id, CVExtractionItem.status == "queued")
                             .order_by(CVExtractionItem.created_at, CVExtractionItem.id).limit(1).with_for_update())
            if not item:
                finish_batch(db, batch)
                db.commit()
                return None
            cv = db.get(ApplicationCV, item.cv_id)
            if not cv:
                return None
            item.status, item.stage, item.progress = "running", "prepare", 10
            sync_status(cv, batch.operation, "running", "prepare", 10)
            db.commit()
            return {"item_id": item.id, "cv_id": cv.id, "file_type": cv.file_type, "sections": cv.sections,
                    "provider": batch.provider, "model": batch.model, "operation": batch.operation,
                    "timeout_seconds": batch.timeout_seconds, "max_attempts": batch.max_attempts, "attempts": item.attempts}

    def check(self, state):
        with self.sessions() as db:
            item = db.get(CVExtractionItem, state["item_id"])
            if not item or item.status != "running" or not db.get(ApplicationCV, state["cv_id"]):
                raise CVRemoved()

    def progress(self, state, stage, progress, sections=None, attempt=False):
        with self.sessions() as db:
            item = db.scalar(select(CVExtractionItem).where(CVExtractionItem.id == state["item_id"]).with_for_update())
            cv = db.scalar(select(ApplicationCV).where(ApplicationCV.id == state["cv_id"]).with_for_update())
            if not item or not cv or item.status != "running" or cv.status != "running":
                raise CVRemoved()
            item.stage, item.progress = stage, max(item.progress, progress)
            cv.stage, cv.progress = stage, max(cv.progress, progress)
            if sections is not None:
                if cv.sections != sections:
                    cv.screening_revision += 1
                cv.sections = sections
            if attempt:
                if item.attempts >= state["max_attempts"]:
                    raise ValueError("CV attempt limit reached; retry in a new batch")
                item.attempts += 1
                cv.attempts += 1
            db.commit()

    def finish(self, state, sections=None, profile=None, error=None):
        with self.sessions() as db:
            item = db.scalar(select(CVExtractionItem).where(CVExtractionItem.id == state["item_id"]).with_for_update())
            cv = db.scalar(select(ApplicationCV).where(ApplicationCV.id == state["cv_id"]).with_for_update())
            if not item or not cv or item.status != "running" or cv.status != "running":
                return
            item.status, item.stage, item.progress, item.error_message = ("failed", "failed", 100, error) if error else ("ready", "complete", 100, None)
            sync_status(cv, state["operation"], item.status, item.stage, 100, error)
            if sections is not None:
                if cv.sections != sections:
                    cv.screening_revision += 1
                cv.sections = sections
            if profile is not None:
                cv.screening_revision += 1
                cv.profile = {**profile, "provider": state["provider"], "model": state["model"], "extracted_at": datetime.now(timezone.utc).isoformat()}
            db.commit()
        log_event("WORKFLOW", "cv_extraction_finished", job_id=state["cv_id"], status="failed" if error else "ready", operation=state["operation"])

    async def monitored(self, state, awaitable):
        task = asyncio.create_task(awaitable)
        try:
            while not task.done():
                await asyncio.wait({task}, timeout=0.5)
                await asyncio.to_thread(self.check, state)
            return await task
        finally:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def analyze(self, state):
        async with asyncio.timeout(state["timeout_seconds"]):
            return await extract_profile(self.providers, state["provider"], state["model"], state["sections"], state["timeout_seconds"])

    async def process(self, state):
        error = None
        for attempt in range(state["attempts"], state["max_attempts"]):
            delay = min(self.settings.ai_retry_base_seconds * 2 ** attempt, self.settings.ai_retry_max_seconds)
            try:
                stage = "reading" if state["operation"] == "text" else "profile"
                await asyncio.to_thread(self.progress, state, stage, 20, attempt=True)
                if state["operation"] == "text":
                    sections = state["sections"] or await asyncio.to_thread(
                        read_cv, cv_path(state["cv_id"], state["file_type"]), state["file_type"],
                        lambda stage, value: self.progress(state, stage, value), state["timeout_seconds"], lambda: self.check(state))
                    await asyncio.to_thread(self.progress, state, "saving", 95, sections=sections)
                    await asyncio.to_thread(self.finish, state, sections=sections)
                else:
                    if not state["sections"]:
                        raise ValueError("Extract text before starting AI analysis")
                    await asyncio.to_thread(self.progress, state, "profile", 30)
                    profile = await self.monitored(state, self.analyze(state))
                    await asyncio.to_thread(self.progress, state, "saving", 95)
                    await asyncio.to_thread(self.finish, state, profile=profile)
                return
            except CVRemoved:
                return
            except ProviderError as exc:
                error = PROFILE_ERRORS.get(exc.code, "AI analysis could not complete; retry or choose another model")
                if exc.code == "timeout":
                    error = f"AI model did not finish within {state['timeout_seconds']} seconds per attempt"
                log_event("WORKFLOW", "cv_profile_provider_failed", job_id=state["cv_id"], provider=state["provider"], error_code=exc.code, attempt=attempt + 1)
                delay = min(max(delay, exc.retry_after or (30 if exc.code == "rate_limit" else 0)), self.settings.ai_retry_max_seconds)
                if not exc.retryable:
                    break
            except TimeoutError:
                error = f"AI model did not finish within {state['timeout_seconds']} seconds per attempt"
            except ValueError as exc:
                error = str(exc) if state["operation"] == "text" else "AI output must contain only nullable text categories; extracted text is saved"
                if state["operation"] == "analysis" and len(json.dumps(state["sections"])) > 80_000:
                    error = "CV exceeds the AI input limit; extracted text is saved"
                    break
            except Exception as exc:
                log_event("WORKFLOW", "cv_extraction_error", job_id=state["cv_id"], error_type=type(exc).__name__)
                error = "CV processing could not complete; retry this file"
                break
            if attempt + 1 < state["max_attempts"]:
                try:
                    await asyncio.to_thread(self.progress, state, "retry_wait", 20)
                    await self.monitored(state, asyncio.sleep(delay))
                except CVRemoved:
                    return
        await asyncio.to_thread(self.finish, state, error=error or "Attempt limit reached")

    async def run_one(self):
        batch_id = await asyncio.to_thread(self.claim)
        if not batch_id:
            return False
        state = await asyncio.to_thread(self.next_item, batch_id)
        if state:
            await self.process(state)
        return True

    async def run(self, stop):
        await asyncio.to_thread(self.recover)
        while not stop.is_set():
            try:
                if await self.run_one():
                    continue
            except Exception as exc:
                log_event("WORKFLOW", "cv_worker_failed", error_type=type(exc).__name__)
                await asyncio.to_thread(self.recover)
            try:
                await asyncio.wait_for(stop.wait(), timeout=1)
            except TimeoutError:
                pass
