from uuid import UUID
from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select
from app.core.config import get_settings
from app.integrations.mail import configured
from app.modules.auth.dependencies import CurrentUser, Database
from app.modules.applications.models import ApplicationCV
from app.modules.invitations.models import InterviewInvitation
from app.modules.invitations.schemas import InvitationRequest
from app.modules.invitations.service import (
    ensure_capacity, invitation_read, queue_invitations, valid_delivery,
)
from app.modules.jobs.service import owned_job

router = APIRouter(prefix="/invitations", tags=["Interview invitations"])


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
        "reserved_cv_ids": list(db.scalars(select(InterviewInvitation.cv_id).where(
            InterviewInvitation.job_id == job.id, InterviewInvitation.job_version == job.current_version,
            (InterviewInvitation.status != "cancelled") | (InterviewInvitation.attempts >= 3)
        ))),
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
        raise HTTPException(409, "Job, candidate contact or interview time changed; this invitation cannot retry")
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
