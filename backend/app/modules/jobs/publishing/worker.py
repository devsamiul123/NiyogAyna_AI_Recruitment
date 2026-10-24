import asyncio
from datetime import datetime, timedelta, timezone
from sqlalchemy import or_, select, update
from app.core.logging import log_event
from app.integrations.publishing import PublishingError
from app.modules.jobs.models import Job
from app.modules.jobs.publishing.models import JobPosting, PostingCleanup


class PostingWorker:
    def __init__(self, sessions, platforms, settings):
        self.sessions, self.platforms, self.settings = sessions, platforms, settings

    def recover(self):
        with self.sessions() as db:
            for post in db.scalars(select(JobPosting).where(JobPosting.status == "running")):
                if post.attempts >= post.max_attempts:
                    post.status, post.error_message = "uncertain", "Worker interrupted at the retry limit; reconcile this publication"
                    post.input_title, post.input_body, post.next_retry_at = None, None, None
                else:
                    post.status = "queued"
            db.commit()

    def claim(self):
        with self.sessions() as db:
            post = db.scalar(select(JobPosting).where(JobPosting.status.in_(["queued", "retry_wait"]),
                or_(JobPosting.next_retry_at.is_(None), JobPosting.next_retry_at <= datetime.now(timezone.utc)))
                .order_by(JobPosting.created_at, JobPosting.id).with_for_update(skip_locked=True).limit(1))
            if not post:
                return None
            changed = db.execute(update(JobPosting).where(JobPosting.id == post.id, JobPosting.status.in_(["queued", "retry_wait"]))
                                 .values(status="running", attempts=JobPosting.attempts + 1, next_retry_at=None))
            if changed.rowcount != 1:
                db.rollback()
                return None
            db.commit()
            db.refresh(post)
            db.expunge(post)
            return post

    def mark_sent(self, post_id):
        with self.sessions() as db:
            post = db.get(JobPosting, post_id)
            if not post:
                raise PublishingError("Job was removed before publication")
            job = db.scalar(select(Job).where(Job.id == post.job_id).with_for_update())
            post = db.scalar(select(JobPosting).where(JobPosting.id == post_id).with_for_update().execution_options(populate_existing=True))
            if not post:
                raise PublishingError("Job was removed before publication")
            if not job or job.intake_status != "open" or job.approved_version != post.version or job.current_version != post.version:
                raise PublishingError("Job closed or changed before publication; approve the current JD again")
            post.remote_sent = True
            db.commit()

    def finish(self, post, result=None, error=None):
        with self.sessions() as db:
            current = db.scalar(select(JobPosting).where(JobPosting.id == post.id).with_for_update())
            if not current:
                if (result or error and error.uncertain) and not db.scalar(select(PostingCleanup.id).where(PostingCleanup.posting_key == post.id.hex)):
                    db.add(PostingCleanup(platform=post.platform, destination=post.destination, service_url=post.service_url, posting_key=post.id.hex))
                    db.commit()
                return
            if result:
                current.status, current.error_message = "succeeded", None
                current.remote_id, current.post_url = result["remote_id"], result["post_url"]
            else:
                current.error_message = error.message
                if error.write_rejected:
                    current.remote_sent = False
                if error.uncertain:
                    current.status = "uncertain"
                elif error.retryable and current.attempts < current.max_attempts:
                    current.status = "retry_wait"
                    delay = min(self.settings.ai_retry_max_seconds, self.settings.ai_retry_base_seconds * 2 ** (current.attempts - 1))
                    current.next_retry_at = datetime.now(timezone.utc) + timedelta(seconds=delay)
                else:
                    current.status = "failed"
            if current.status in {"succeeded", "failed", "uncertain"}:
                current.input_title, current.input_body = None, None
                current.next_retry_at = None
            db.commit()

    async def run_one(self):
        post = await asyncio.to_thread(self.claim)
        if not post:
            return False
        try:
            async with asyncio.timeout(self.settings.ai_timeout_seconds):
                result = await self.platforms.publish(post, lambda: asyncio.to_thread(self.mark_sent, post.id))
            await asyncio.to_thread(self.finish, post, result=result)
        except PublishingError as exc:
            await asyncio.to_thread(self.finish, post, error=exc)
        except Exception as exc:
            log_event("WORKFLOW", "posting_failed", job_id=post.id, error_type=type(exc).__name__)
            await asyncio.to_thread(self.finish, post, error=PublishingError("Publication interrupted; reconcile before reposting", uncertain=True))
        return True

    async def cleanup_one(self):
        with self.sessions() as db:
            task = db.scalar(select(PostingCleanup).where(PostingCleanup.error_message.is_(None)).order_by(PostingCleanup.created_at).limit(1))
            if not task:
                return
            db.expunge(task)
        try:
            async with asyncio.timeout(self.settings.ai_timeout_seconds):
                await self.platforms.remove(task)
            with self.sessions() as db:
                current = db.get(PostingCleanup, task.id)
                if current:
                    db.delete(current)
                    db.commit()
        except Exception as exc:
            log_event("WORKFLOW", "posting_cleanup_failed", job_id=task.id, error_type=type(exc).__name__)
            with self.sessions() as db:
                current = db.get(PostingCleanup, task.id)
                if current:
                    current.error_message = "Remote post cleanup could not complete; operator review required"
                    db.commit()

    async def run(self, stop):
        await asyncio.to_thread(self.recover)
        while not stop.is_set():
            try:
                await self.cleanup_one()
                if await self.run_one():
                    continue
            except Exception as exc:
                log_event("WORKFLOW", "posting_worker_failed", error_type=type(exc).__name__)
            try:
                await asyncio.wait_for(stop.wait(), timeout=1)
            except TimeoutError:
                pass
