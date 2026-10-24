import asyncio
from datetime import datetime, timezone
from sqlalchemy import select
from app.modules.interviews.room.identity import clear_matches
from app.modules.interviews.models import InterviewIdentityReference


class IdentityRetentionWorker:
    def __init__(self, factory):
        self.factory = factory

    def purge(self):
        with self.factory() as db:
            rows = db.scalars(select(InterviewIdentityReference).where(InterviewIdentityReference.expires_at <= datetime.now(timezone.utc)).with_for_update(skip_locked=True)).all()
            for row in rows:
                clear_matches(db, row.candidate_id)
                db.delete(row)
            db.commit()

    async def run(self, stop):
        while not stop.is_set():
            try:
                await asyncio.to_thread(self.purge)
            except Exception:
                from app.core.logging import log_event
                log_event("INTERVIEW", "identity_retention_failed", error_code="storage")
            try:
                await asyncio.wait_for(stop.wait(), timeout=60)
            except TimeoutError:
                pass
