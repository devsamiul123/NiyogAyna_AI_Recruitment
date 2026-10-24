from datetime import datetime, timezone
from fastapi import HTTPException
from sqlalchemy import func, select
from app.integrations.mail import mailbox
from app.core.links import application_origin
from app.core.config import get_settings
from app.core.public_links import runtime_public_origin
from app.shared.applications.models import ApplicationCV, JobApplication
from app.modules.candidates.models import Candidate
from app.modules.interviews.models import Interview
from app.modules.interviews.schedule.invitations.models import InterviewInvitation
from app.modules.cv_workspace.screening.models import ScoringBatch, ScoringItem
from app.modules.cv_workspace.screening.service import approved_job, ranking


def utc(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def selected_candidate(db, job, score_id, rankings=None):
    item = db.scalar(
        select(ScoringItem).join(ScoringBatch)
        .where(ScoringItem.id == score_id, ScoringBatch.job_id == job.id)
    )
    if not item:
        raise HTTPException(404, "Scored candidate not found")
    if rankings is None:
        rankings = {}
    if item.batch_id not in rankings:
        rankings[item.batch_id] = ranking(db, job, item.batch_id)["candidates"]
    rows = rankings[item.batch_id]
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
        "id": record.id, "cv_id": record.cv_id, "score_id": record.score_id, "interview_id": record.interview_id,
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


def schedule_invited_candidate(db, job, item, contact, email, scheduled_at):
    cv = db.get(ApplicationCV, item.cv_id)
    application = db.get(JobApplication, cv.application_id) if cv.application_id else None
    candidate = db.get(Candidate, application.candidate_id) if application and application.candidate_id else None
    if not candidate:
        earlier = db.scalar(select(Interview).where(Interview.job_id == job.id, Interview.cv_id == cv.id)
                            .order_by(Interview.created_at.desc(), Interview.id.desc()).limit(1))
        if earlier:
            candidate = db.get(Candidate, earlier.candidate_id)
    if not candidate:
        candidate = Candidate(job_id=job.id, full_name=(contact.get("name") or cv.filename)[:200], email=email)
        db.add(candidate)
        db.flush()
    if candidate.job_id != job.id:
        raise HTTPException(409, "The scored CV application belongs to another job")
    account_id = application.user_id if application else candidate.user_id
    if application and candidate.user_id not in {None, application.user_id}:
        raise HTTPException(409, "The CV application and candidate account links disagree")
    appointments = db.scalars(select(Interview).where(
        Interview.job_id == job.id, Interview.candidate_id == candidate.id,
        Interview.scheduled_at == scheduled_at
    ).with_for_update()).all()
    if len(appointments) > 1:
        raise HTTPException(409, "Multiple sessions already exist at this appointment time; choose another time")
    record = appointments[0] if appointments else None
    if record:
        if record.status != "scheduled" or record.cv_id not in {None, cv.id}:
            raise HTTPException(409, "The candidate already has another interview at this exact appointment time")
        record.cv_id = cv.id
        if account_id:
            if record.candidate_user_id not in {None, account_id}:
                raise HTTPException(409, "The existing session belongs to another candidate account")
            record.candidate_user_id = account_id
    else:
        record = Interview(job_id=job.id, candidate_id=candidate.id, candidate_user_id=account_id,
                           cv_id=cv.id, scheduled_at=scheduled_at)
        db.add(record)
    db.flush()
    return record


def queue_invitations(db, job, payload):
    if get_settings().quick_tunnel_enabled and not runtime_public_origin():
        raise HTTPException(503, "Start the public tunnel in Admin before sending invitations")
    approved_job(job)
    if not payload.contacts_reviewed:
        raise HTTPException(422, "Review the selected recipients before sending")
    if len(set(payload.score_ids)) != len(payload.score_ids):
        raise HTTPException(422, "Select each scored candidate once")
    ensure_capacity(db, len(payload.score_ids))
    records = []
    selected = []
    rankings = {}
    for score_id in payload.score_ids:
        candidate, item, email = selected_candidate(db, job, score_id, rankings)
        selected.append((candidate, item, email))
    candidate_ids = set()
    from app.shared.scheduling.service import schedule_times
    slots = schedule_times(db, payload.scheduled_at, len(selected), payload.interval_minutes, payload.calendar_version)
    for index, (candidate, item, email) in enumerate(selected):
        scheduled_at = slots[index]
        session = schedule_invited_candidate(db, job, item, candidate["contact"], email, scheduled_at)
        if session.candidate_id in candidate_ids:
            raise HTTPException(409, "Select only one scored CV per candidate for this interview batch")
        candidate_ids.add(session.candidate_id)
        existing = db.scalar(select(InterviewInvitation).where(
            InterviewInvitation.interview_id == session.id
        ).with_for_update())
        if not existing:
            existing = db.scalar(select(InterviewInvitation).where(
                InterviewInvitation.interview_id.is_(None), InterviewInvitation.cv_id == item.cv_id,
                InterviewInvitation.job_version == job.current_version, InterviewInvitation.scheduled_at == scheduled_at
            ).with_for_update())
        if existing and (existing.status != "cancelled" or existing.attempts >= 3):
            raise HTTPException(409, "This appointment already has an invitation; use delivery history for email retries")
        values = {
            "job_id": job.id, "cv_id": item.cv_id, "score_id": item.id, "job_version": job.current_version,
            "cv_revision": item.cv_revision, "recipient": email,
            "candidate_name": (candidate["contact"].get("name") or "")[:200], "job_title": job.title,
            "scheduled_at": scheduled_at, "interview_id": session.id, "meeting_url": application_origin() + "/interviews/" + str(session.id), "message": payload.message,
            "body_template": payload.body_template,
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
    session = db.scalar(select(Interview).where(Interview.id == record.interview_id).with_for_update()) if record.interview_id else None
    if not session or session.job_id != job.id or session.cv_id != record.cv_id or session.status != "scheduled" or utc(session.scheduled_at) != utc(record.scheduled_at):
        return False
    cv = db.scalar(select(ApplicationCV).where(ApplicationCV.id == record.cv_id).with_for_update())
    if not cv or cv.screening_revision != record.cv_revision:
        return False
    try:
        candidate, item, email = selected_candidate(db, job, record.score_id)
    except HTTPException:
        return False
    return email == record.recipient
