from datetime import datetime, timezone
from fastapi import HTTPException
from sqlalchemy import func, select
from app.integrations.mail import mailbox
from app.modules.applications.models import ApplicationCV
from app.modules.invitations.models import InterviewInvitation
from app.modules.screening.models import ScoringBatch, ScoringItem
from app.modules.screening.service import approved_job, ranking


def utc(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def selected_candidate(db, job, score_id):
    item = db.scalar(
        select(ScoringItem).join(ScoringBatch)
        .where(ScoringItem.id == score_id, ScoringBatch.job_id == job.id)
    )
    if not item:
        raise HTTPException(404, "Scored candidate not found")
    rows = ranking(db, job, item.batch_id)["candidates"]
    candidate = next((row for row in rows if row["id"] == score_id and not row["stale"]), None)
    if not candidate:
        raise HTTPException(409, "Reload current scores before inviting this candidate")
    try:
        email = mailbox(candidate["contact"].get("email"))
    except ValueError:
        raise HTTPException(422, "Review and save a valid candidate email before inviting") from None
    return candidate, item, email


def invitation_read(record):
    return {
        "id": record.id, "cv_id": record.cv_id, "score_id": record.score_id,
        "job_version": record.job_version, "recipient": record.recipient,
        "candidate_name": record.candidate_name, "scheduled_at": utc(record.scheduled_at),
        "meeting_url": record.meeting_url, "message": record.message,
        "status": record.status, "attempts": record.attempts,
        "error_message": record.error_message, "sent_at": record.sent_at,
        "created_at": record.created_at,
    }


def ensure_capacity(db, count):
    pending = db.scalar(
        select(func.count()).select_from(InterviewInvitation).where(InterviewInvitation.status.in_(["queued", "sending"]))
    )
    if pending + count > 500:
        raise HTTPException(409, "Invitation queue is full; wait for pending mail")


def queue_invitations(db, job, payload):
    approved_job(job)
    if not payload.contacts_reviewed:
        raise HTTPException(422, "Review the selected recipients before sending")
    if len(set(payload.score_ids)) != len(payload.score_ids):
        raise HTTPException(422, "Select each scored candidate once")
    ensure_capacity(db, len(payload.score_ids))
    records = []
    for score_id in payload.score_ids:
        candidate, item, email = selected_candidate(db, job, score_id)
        existing = db.scalar(select(InterviewInvitation).where(
            InterviewInvitation.cv_id == item.cv_id, InterviewInvitation.job_version == job.current_version
        ).with_for_update())
        if existing and (existing.status != "cancelled" or existing.attempts >= 3):
            raise HTTPException(409, "A selected candidate already has an invitation for this job version")
        values = {
            "job_id": job.id, "cv_id": item.cv_id, "score_id": item.id, "job_version": job.current_version,
            "cv_revision": item.cv_revision, "recipient": email,
            "candidate_name": (candidate["contact"].get("name") or "")[:200], "job_title": job.title,
            "scheduled_at": payload.scheduled_at, "meeting_url": payload.meeting_url, "message": payload.message,
            "status": "queued", "error_message": None,
        }
        if existing:
            for key, value in values.items():
                setattr(existing, key, value)
            records.append(existing)
        else:
            records.append(InterviewInvitation(**values))
    db.add_all(records)
    db.commit()
    return [invitation_read(record) for record in records]


def valid_delivery(db, job, record):
    if (
        job.approved_version != job.current_version or job.current_version != record.job_version
        or utc(record.scheduled_at) <= datetime.now(timezone.utc)
    ):
        return False
    cv = db.scalar(select(ApplicationCV).where(ApplicationCV.id == record.cv_id).with_for_update())
    if not cv or cv.screening_revision != record.cv_revision:
        return False
    try:
        candidate, item, email = selected_candidate(db, job, record.score_id)
    except HTTPException:
        return False
    return email == record.recipient
