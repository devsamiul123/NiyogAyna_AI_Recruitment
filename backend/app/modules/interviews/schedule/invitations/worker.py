import asyncio
from datetime import datetime, timezone
from sqlalchemy import select, update
from app.integrations.mail import MailError
from app.modules.interviews.schedule.invitations.models import InterviewInvitation
from app.modules.interviews.schedule.invitations.service import valid_delivery, utc
from app.modules.jobs.models import Job
from app.shared.applications.models import ApplicationCV
from app.core.logging import log_event
from app.core.links import application_origin
from app.core.config import get_settings
from app.core.public_links import runtime_public_origin
from app.modules.interviews.room.guest_access import issue_access


class InvitationWorker:
    def __init__(self, sessions, mailer):
        self.sessions, self.mailer = sessions, mailer

    def recover(self):
        with self.sessions() as db:
            db.execute(update(InterviewInvitation).where(InterviewInvitation.status == "sending").values(
                status="uncertain", error_message="Worker stopped during delivery; check the mail server before sending again"
            ))
            db.commit()

    def claim(self):
        if get_settings().quick_tunnel_enabled and not runtime_public_origin():
            return None
        with self.sessions() as db:
            row = db.scalar(select(InterviewInvitation).where(InterviewInvitation.status == "queued")
                            .order_by(InterviewInvitation.created_at, InterviewInvitation.id).limit(1))
            if not row:
                return None
            if not db.scalar(select(Job).where(Job.id == row.job_id).with_for_update()):
                return None
            changed = db.execute(update(InterviewInvitation).where(
                InterviewInvitation.id == row.id, InterviewInvitation.status == "queued"
            ).values(status="sending", attempts=InterviewInvitation.attempts + 1))
            if changed.rowcount != 1:
                db.rollback()
                return None
            access_token = issue_access(db, row)
            db.commit()
            return row.id, row.job_id, access_token

    def deliver(self, invitation_id, job_id, access_token):
        with self.sessions() as db:
            job = db.scalar(select(Job).where(Job.id == job_id).with_for_update())
            if not job:
                return
            snapshot = db.get(InterviewInvitation, invitation_id)
            if not snapshot:
                return
            db.scalar(select(ApplicationCV).where(ApplicationCV.id == snapshot.cv_id).with_for_update())
            record = db.scalar(select(InterviewInvitation).where(
                InterviewInvitation.id == invitation_id, InterviewInvitation.status == "sending"
            ).with_for_update().execution_options(populate_existing=True))
            if not record:
                return
            if not valid_delivery(db, job, record):
                record.status = "cancelled"
                record.error_message = "Job, CV, contact, session or interview time changed before delivery"
                db.commit()
                return
            if get_settings().quick_tunnel_enabled and not runtime_public_origin():
                record.status, record.attempts = "queued", max(0, record.attempts - 1)
                db.commit()
                return
            state = {
                "id": record.id, "recipient": record.recipient, "candidate_name": record.candidate_name,
                "job_title": record.job_title, "scheduled_at": utc(record.scheduled_at),
                "meeting_url": record.meeting_url, "message": record.message, "body_template": record.body_template,
            }
            record.meeting_url = application_origin() + "/interviews/" + str(record.interview_id)
            state["meeting_url"] = record.meeting_url + "#invite=" + access_token
            try:
                self.mailer.send(state)
                record.status, record.sent_at, record.error_message = "sent", datetime.now(timezone.utc), None
            except MailError as exc:
                record.status = "uncertain" if exc.uncertain else "failed"
                record.error_message = exc.message
            except Exception:
                record.status, record.error_message = "uncertain", "Delivery is uncertain; check the mail server"
            db.commit()
            log_event("INVITATION", "delivery_finished", status=record.status)

    def mark_uncertain(self, invitation_id):
        with self.sessions() as db:
            db.execute(update(InterviewInvitation).where(
                InterviewInvitation.id == invitation_id, InterviewInvitation.status == "sending"
            ).values(status="uncertain", error_message="Delivery could not be recorded; check the mail server before sending again"))
            db.commit()

    async def run_one(self):
        claimed = await asyncio.to_thread(self.claim)
        if claimed:
            try:
                await asyncio.to_thread(self.deliver, *claimed)
            except Exception:
                await asyncio.to_thread(self.mark_uncertain, claimed[0])
                raise
        return claimed is not None

    async def run(self, stop):
        recovery_needed = True
        while not stop.is_set():
            try:
                if recovery_needed:
                    await asyncio.to_thread(self.recover)
                    recovery_needed = False
                if await self.run_one():
                    continue
            except Exception as exc:
                recovery_needed = True
                log_event("INVITATION", "worker_error", error_type=type(exc).__name__)
            try:
                await asyncio.wait_for(stop.wait(), timeout=1)
            except TimeoutError:
                pass
