from uuid import UUID
from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select
from app.core.config import get_settings
from app.core.links import interview_link
from app.core.public_links import runtime_public_origin
from app.integrations.mail import configured
from app.shared.auth.dependencies import CurrentUser, Database
from app.shared.applications.models import ApplicationCV
from app.modules.interviews.schedule.invitations.models import InterviewInvitation
from app.modules.interviews.schedule.invitations.schemas import InvitationRequest
from app.modules.interviews.schedule.invitations.service import (
    ensure_capacity, invitation_read, queue_invitations, valid_delivery,
)
from app.modules.jobs.service import owned_job

router = APIRouter(tags=["Interview invitations"])


@router.post("/jobs/{job_id}/{invitation_id}/renew-access", status_code=202)
def renew_access(job_id: UUID, invitation_id: UUID, user: CurrentUser, db: Database):
    from sqlalchemy import delete
    from app.modules.interviews.models import InterviewAccessGrant
    job = owned_job(db, job_id, user.id)
    record = own_invitation(db, job.id, invitation_id)
    if not configured(get_settings()):
        raise HTTPException(503, "Configure SMTP before sending")
    if record.status != "sent" or record.attempts >= 3 or not valid_delivery(db, job, record):
        raise HTTPException(409, "Only a current upcoming sent invitation can receive a replacement link, up to three deliveries")
    ensure_capacity(db, 1)
    db.execute(delete(InterviewAccessGrant).where(InterviewAccessGrant.invitation_id == record.id))
    record.status, record.error_message = "queued", None
    db.commit()
    return invitation_read(record)


@router.get("/jobs/{job_id}")
def list_invitations(
    job_id: UUID, user: CurrentUser, db: Database,
    offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100),
):
    job = owned_job(db, job_id, user.id)
    rows = db.scalars(
        select(InterviewInvitation).where(InterviewInvitation.job_id == job.id)
        .order_by(InterviewInvitation.created_at.desc(), InterviewInvitation.id.desc()).offset(offset).limit(limit)
    ).all()
    return {
        "configured": configured(get_settings()),
        "invitations": [invitation_read(row) for row in rows],
        "total": db.scalar(select(func.count()).select_from(InterviewInvitation).where(InterviewInvitation.job_id == job.id)),
        "reserved_cv_ids": [],
        "default_meeting_url": interview_link(),
        "public_link_ready": not get_settings().quick_tunnel_enabled or bool(runtime_public_origin()),
    }


@router.post("/jobs/{job_id}", status_code=202)
def invite(job_id: UUID, payload: InvitationRequest, user: CurrentUser, db: Database):
    job = owned_job(db, job_id, user.id)
    if not configured(get_settings()):
        raise HTTPException(503, "Configure SMTP before sending interview invitations")
    return queue_invitations(db, job, payload)


def own_invitation(db, job_id, invitation_id):
    query = select(InterviewInvitation).where(
        InterviewInvitation.id == invitation_id, InterviewInvitation.job_id == job_id
    )
    snapshot = db.scalar(query)
    if not snapshot:
        raise HTTPException(404, "Invitation not found")
    db.scalar(select(ApplicationCV).where(ApplicationCV.id == snapshot.cv_id).with_for_update())
    record = db.scalar(query.with_for_update().execution_options(populate_existing=True))
    if not record:
        raise HTTPException(404, "Invitation not found")
    return record


@router.post("/jobs/{job_id}/{invitation_id}/retry", status_code=202)
def retry(job_id: UUID, invitation_id: UUID, user: CurrentUser, db: Database):
    job = owned_job(db, job_id, user.id)
    record = own_invitation(db, job.id, invitation_id)
    if not configured(get_settings()):
        raise HTTPException(503, "Configure SMTP before retrying")
    if record.status != "failed" or record.attempts >= 3:
        raise HTTPException(409, "Only failed invitations with fewer than three attempts can retry")
    if not valid_delivery(db, job, record):
        raise HTTPException(409, "Job, candidate contact, session or interview time changed; this invitation cannot retry")
    ensure_capacity(db, 1)
    record.status, record.error_message = "queued", None
    db.commit()
    return invitation_read(record)


@router.post("/jobs/{job_id}/{invitation_id}/cancel")
def cancel(job_id: UUID, invitation_id: UUID, user: CurrentUser, db: Database):
    job = owned_job(db, job_id, user.id)
    record = own_invitation(db, job.id, invitation_id)
    if record.status != "queued":
        raise HTTPException(409, "Only queued invitations can be cancelled")
    record.status = "cancelled"
    db.commit()
    return invitation_read(record)
