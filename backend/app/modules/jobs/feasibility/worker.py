import asyncio
from datetime import datetime, timezone
from fastapi import HTTPException
from sqlalchemy import select, update
from app.core.logging import log_event
from app.integrations.ai import ProviderError
from app.modules.cv_workspace.screening.analysis import completion, wire_schema
from app.modules.jobs.feasibility.evidence import evidence_prompt, evidence_source, fingerprint, ground_original, normalize_evidence
from app.modules.jobs.feasibility.models import FeasibilityConfiguration, RequirementEvidence
from app.modules.jobs.feasibility.schemas import EvidenceOutput
from app.modules.jobs.models import Job
from app.shared.applications.models import ApplicationCV


class FeasibilityEvidenceWorker:
    def __init__(self, sessions, providers):
        self.sessions, self.providers = sessions, providers

    def recover(self):
        with self.sessions() as db:
            for row in db.scalars(select(RequirementEvidence).where(RequirementEvidence.status == "running")):
                row.status = "queued" if row.attempts < row.max_attempts else "failed"
                if row.status == "failed":
                    row.error_message = "Evidence extraction interrupted at the attempt limit; retry explicitly"
            db.commit()

    def claim(self):
        with self.sessions() as db:
            row = db.scalar(select(RequirementEvidence).where(RequirementEvidence.status == "queued")
                .order_by(RequirementEvidence.created_at, RequirementEvidence.id).limit(1).with_for_update(skip_locked=True))
            if not row:
                return None
            claimed = db.execute(update(RequirementEvidence).where(RequirementEvidence.id == row.id,
                RequirementEvidence.status == "queued").values(status="running", attempts=row.attempts + 1))
            if claimed.rowcount != 1:
                db.rollback()
                return None
            state = {key: getattr(row, key) for key in ["id", "run_id", "source", "source_hash", "provider", "model", "timeout_seconds", "max_attempts"]}
            state["attempts"] = row.attempts
            db.commit()
            return state

    def current(self, db, state):
        row = db.get(RequirementEvidence, state["id"])
        if not row or row.run_id != state["run_id"] or row.status != "running":
            return None
        configuration, cv = db.get(FeasibilityConfiguration, row.configuration_id), db.get(ApplicationCV, row.cv_id)
        job = db.get(Job, configuration.job_id) if configuration else None
        if not job or not cv or not job.owner_id or job.current_version != configuration.job_version or cv.text_status != "ready":
            raise ValueError("Source changed")
        if fingerprint(evidence_source(configuration, cv, job.owner_id)) != state["source_hash"]:
            raise ValueError("Source changed")
        return row

    def source_ready(self, state):
        with self.sessions() as db:
            return self.current(db, state) is not None

    def finish(self, state, result=None, error=None, retry=False):
        with self.sessions() as db:
            try:
                row = self.current(db, state)
            except ValueError:
                row = db.get(RequirementEvidence, state["id"])
                if not row or row.run_id != state["run_id"] or row.status != "running":
                    return
                error, retry = "Sources changed during extraction; confirm requirements and retry", False
            if not row:
                return
            if result and not error:
                result = ground_original(result, db.get(ApplicationCV, row.cv_id).sections or [])
            row.status = "queued" if retry else "failed" if error else "ready"
            row.result, row.error_message = result if not error else None, error
            row.completed_at = None if retry else datetime.now(timezone.utc)
            db.commit()

    async def run_one(self):
        state = await asyncio.to_thread(self.claim)
        if not state:
            return False
        try:
            if not await asyncio.to_thread(self.source_ready, state):
                return True
            async with asyncio.timeout(state["timeout_seconds"]):
                output = await completion(self.providers, state["provider"], state["model"], evidence_prompt(state["source"]),
                    wire_schema(EvidenceOutput), state["timeout_seconds"], 4096)
                result = normalize_evidence(output, state["source"])
            await asyncio.to_thread(self.finish, state, result)
        except (ProviderError, TimeoutError, ValueError, HTTPException) as error:
            code = getattr(error, "code", "timeout" if isinstance(error, TimeoutError) else "invalid_evidence")
            retry = state["attempts"] < state["max_attempts"] and getattr(error, "retryable", True)
            if (getattr(error, "retry_after", 0) or 0) > 5:
                retry, code = False, "provider_cooldown"
            if isinstance(error, ValueError) and str(error) == "Source changed":
                retry = False
            wait = min(max(getattr(error, "retry_after", 0) or 0, 0.5), 5) if retry else 0
            if wait:
                await asyncio.sleep(wait)
            await asyncio.to_thread(self.finish, state, None,
                "Evidence extraction could not finish (" + code + "); retry or review the selected model and sources", retry)
        except Exception as error:
            log_event("FEASIBILITY", "evidence_failed", error_type=type(error).__name__)
            await asyncio.to_thread(self.finish, state, None, "Evidence extraction failed; retry or contact the administrator")
        return True

    async def run(self, stop):
        await asyncio.to_thread(self.recover)
        while not stop.is_set():
            try:
                if await self.run_one():
                    continue
            except Exception as error:
                log_event("FEASIBILITY", "worker_failed", error_type=type(error).__name__)
            try:
                await asyncio.wait_for(stop.wait(), timeout=0.5)
            except TimeoutError:
                pass
