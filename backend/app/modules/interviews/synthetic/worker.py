import asyncio
from sqlalchemy import select
from fastapi import HTTPException
from app.core.logging import log_event
from app.integrations.ai import ProviderError
from app.modules.interviews.synthetic.models import SyntheticTranscriptBatch, SyntheticTranscriptItem
from app.modules.interviews.synthetic.service import ACTIVE, GeneratedTranscript, current_source, generation_schema, prompt_for, save_transcript
from app.modules.jobs.models import Job
from app.modules.cv_workspace.screening.analysis import completion


class GenerationStopped(Exception):
    pass


def sync_batch(db, batch):
    if batch.status == "cancelled":
        return
    statuses = db.scalars(select(SyntheticTranscriptItem.status).where(SyntheticTranscriptItem.batch_id == batch.id)).all()
    batch.status = "running" if any(status in ACTIVE for status in statuses) else "failed" if "failed" in statuses else "succeeded"


class TranscriptGenerationWorker:
    def __init__(self, sessions, providers, sleep=asyncio.sleep):
        self.sessions, self.providers, self.sleep = sessions, providers, sleep

    def recover(self):
        with self.sessions() as db:
            for batch in db.scalars(select(SyntheticTranscriptBatch).where(SyntheticTranscriptBatch.status.in_(ACTIVE))):
                for item in db.scalars(select(SyntheticTranscriptItem).where(SyntheticTranscriptItem.batch_id == batch.id, SyntheticTranscriptItem.status == "running")):
                    item.status = "queued" if item.attempts < batch.settings["max_attempts"] else "failed"
                    item.stage = item.status
                    if item.status == "failed":
                        item.error_message = "Worker interrupted at the attempt limit; queue a new generation"
                db.flush()
                sync_batch(db, batch)
            db.commit()

    def claim(self):
        with self.sessions() as db:
            item = db.scalar(select(SyntheticTranscriptItem).join(SyntheticTranscriptBatch).where(
                SyntheticTranscriptItem.status == "queued", SyntheticTranscriptBatch.status.in_(ACTIVE))
                .order_by(SyntheticTranscriptBatch.created_at, SyntheticTranscriptItem.created_at, SyntheticTranscriptItem.id)
                .limit(1).with_for_update(skip_locked=True))
            if not item:
                return None
            batch = db.get(SyntheticTranscriptBatch, item.batch_id)
            item.status, item.stage = "running", "prepare"
            batch.status = "running"
            state = {"id": item.id, "batch_id": batch.id, "source": item.source, "scenario": item.scenario,
                     "settings": batch.settings, "attempts": item.attempts}
            db.commit()
            return state

    def alive(self, identifier):
        with self.sessions() as db:
            return bool(db.scalar(select(SyntheticTranscriptItem.id).join(SyntheticTranscriptBatch)
                .join(Job, Job.id == SyntheticTranscriptBatch.job_id).where(SyntheticTranscriptItem.id == identifier,
                    SyntheticTranscriptItem.status == "running", SyntheticTranscriptBatch.status.in_(ACTIVE),
                    Job.owner_id == SyntheticTranscriptBatch.owner_id)))

    def change(self, identifier, **values):
        with self.sessions() as db:
            item = db.scalar(select(SyntheticTranscriptItem).where(SyntheticTranscriptItem.id == identifier).with_for_update())
            if not item or item.status != "running":
                raise GenerationStopped()
            for key, value in values.items():
                setattr(item, key, value)
            db.flush()
            sync_batch(db, db.get(SyntheticTranscriptBatch, item.batch_id))
            db.commit()

    def save(self, state, generated):
        with self.sessions() as db:
            snapshot = db.get(SyntheticTranscriptBatch, state["batch_id"])
            if not snapshot:
                raise GenerationStopped()
            job = db.scalar(select(Job).where(Job.id == snapshot.job_id).with_for_update())
            batch = db.scalar(select(SyntheticTranscriptBatch).where(SyntheticTranscriptBatch.id == snapshot.id).with_for_update())
            item = db.scalar(select(SyntheticTranscriptItem).where(SyntheticTranscriptItem.id == state["id"]).with_for_update())
            if not batch or batch.status not in ACTIVE or not item or item.status != "running":
                raise GenerationStopped()
            if not job or job.owner_id != batch.owner_id:
                raise HTTPException(409, "Job ownership changed; generation was not saved")
            save_transcript(db, batch, item, job, generated)
            db.flush()
            sync_batch(db, batch)
            db.commit()

    def prepare(self, identifier):
        with self.sessions() as db:
            item = db.get(SyntheticTranscriptItem, identifier)
            batch = db.get(SyntheticTranscriptBatch, item.batch_id) if item else None
            job = db.get(Job, batch.job_id) if batch else None
            if not item or item.status != "running" or not batch or batch.status not in ACTIVE:
                raise GenerationStopped()
            if not job or job.owner_id != batch.owner_id:
                raise HTTPException(409, "Job ownership changed; generation was not saved")
            current_source(db, item, job)

    def abandon(self, identifier):
        with self.sessions() as db:
            item = db.scalar(select(SyntheticTranscriptItem).where(SyntheticTranscriptItem.id == identifier).with_for_update())
            if item and item.status == "running":
                item.status, item.stage = "failed", "failed"
                item.error_message = "Generation access changed; reload before queueing again"
                db.flush()
                sync_batch(db, db.get(SyntheticTranscriptBatch, item.batch_id))
                db.commit()

    async def generate(self, state):
        settings = state["settings"]
        task = asyncio.create_task(completion(self.providers, settings["provider"], settings["model"],
            prompt_for(state["source"], state["scenario"], settings), generation_schema(), settings["timeout_seconds"], 12000))
        try:
            async with asyncio.timeout(settings["timeout_seconds"]):
                while not task.done():
                    await asyncio.wait([task], timeout=0.5)
                    if not await asyncio.to_thread(self.alive, state["id"]):
                        raise GenerationStopped()
                return task.result()
        finally:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def run_one(self):
        state = await asyncio.to_thread(self.claim)
        if not state:
            return False
        settings = state["settings"]
        try:
            for attempt in range(state["attempts"] + 1, settings["max_attempts"] + 1):
                await asyncio.to_thread(self.change, state["id"], attempts=attempt, stage="generate", error_message=None)
                if not await asyncio.to_thread(self.alive, state["id"]):
                    raise GenerationStopped()
                retry = True
                try:
                    await asyncio.to_thread(self.prepare, state["id"])
                    raw = await self.generate(state)
                    await asyncio.to_thread(self.change, state["id"], stage="validate")
                    generated = GeneratedTranscript.model_validate_json(raw)
                    if len(generated.exchanges) != settings["questions"] or (not settings["follow_ups"] and any(pair.follow_ups for pair in generated.exchanges)):
                        raise ValueError("Requested exchange count or follow-up setting was not respected")
                    await asyncio.to_thread(self.save, state, generated)
                    return True
                except ProviderError as error:
                    message = {
                        "provider_auth": "Provider credentials or model access were rejected",
                        "provider_billing": "Provider credits are required",
                        "rate_limit": "Provider rate limit reached; retry later",
                        "model_unavailable": "Selected model is unavailable; choose another text model",
                        "timeout": "Generation timed out; choose another model or ask an admin to adjust processing limits",
                    }.get(error.code, "AI provider could not generate the transcript; check its settings")
                    retry = error.retryable and error.retry_after <= 30
                    delay = max(2, min(30, error.retry_after))
                except TimeoutError:
                    message, delay = "Generation timed out; choose another model or ask an admin to adjust processing limits", 2
                except HTTPException as error:
                    message, delay, retry = str(error.detail)[:300], 0, False
                except ValueError:
                    message, delay = "AI returned an invalid conversation; retry or choose another model", 2
                if attempt == settings["max_attempts"] or not retry:
                    await asyncio.to_thread(self.change, state["id"], status="failed", stage="failed", error_message=message)
                    return True
                await asyncio.to_thread(self.change, state["id"], stage="retry_wait", error_message=message)
                await self.sleep(delay)
        except GenerationStopped:
            await asyncio.to_thread(self.abandon, state["id"])
            return True
        except Exception as error:
            log_event("SYNTHETIC", "generation_failed", error_type=type(error).__name__)
            try:
                await asyncio.to_thread(self.change, state["id"], status="failed", stage="failed",
                    error_message="Generation could not complete; retry after checking worker health")
            except GenerationStopped:
                pass
            return True
        return True

    async def run(self, stop):
        await asyncio.to_thread(self.recover)
        while not stop.is_set():
            try:
                if await self.run_one():
                    continue
            except Exception as error:
                log_event("SYNTHETIC", "generation_worker_failed", error_type=type(error).__name__)
                try:
                    await asyncio.to_thread(self.recover)
                except Exception as recovery_error:
                    log_event("SYNTHETIC", "generation_recovery_failed", error_type=type(recovery_error).__name__)
            try:
                await asyncio.wait_for(stop.wait(), timeout=0.5)
            except TimeoutError:
                pass
