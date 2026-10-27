from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from secrets import token_urlsafe
from uuid import UUID
from sqlalchemy import delete, select, update
from app.shared.applications.models import ApplicationCV
from app.shared.auth.security import hash_token
from app.modules.candidates.models import Candidate
from app.modules.interviews.models import Interview, InterviewAccessGrant, InterviewGuestSession
from app.modules.interviews.schedule.invitations.models import InterviewInvitation

GUEST_COOKIE = "niyogayna_interview"


def aware(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


@dataclass(frozen=True)
class GuestParticipant:
    id: UUID
    interview_id: UUID
    role: str = "candidate"
    guest: bool = True


def issue_access(db, invitation):
    interview = db.get(Interview, invitation.interview_id)
    candidate = db.get(Candidate, interview.candidate_id) if interview else None
    if not interview or not candidate:
        return None
    db.execute(delete(InterviewAccessGrant).where(InterviewAccessGrant.invitation_id == invitation.id))
    token = token_urlsafe(32)
    db.add(InterviewAccessGrant(token_hash=hash_token(token), invitation_id=invitation.id, interview_id=interview.id,
        candidate_id=interview.candidate_id, account_id=interview.candidate_user_id or candidate.user_id,
        scheduled_at=interview.scheduled_at, expires_at=aware(interview.scheduled_at) + timedelta(hours=24)))
    return token


def valid_grant(db, grant):
    if not grant or aware(grant.expires_at) <= datetime.now(timezone.utc):
        return False
    interview = db.get(Interview, grant.interview_id)
    invitation = db.get(InterviewInvitation, grant.invitation_id)
    if not interview or not invitation or interview.status not in {"scheduled", "in_progress"}:
        return False
    if invitation.status not in {"sending", "sent", "uncertain"} or invitation.interview_id != interview.id or invitation.cv_id != interview.cv_id:
        return False
    candidate = db.get(Candidate, interview.candidate_id)
    cv = db.get(ApplicationCV, invitation.cv_id)
    return bool(candidate and cv and interview.candidate_id == grant.candidate_id
        and (interview.candidate_user_id or candidate.user_id) == grant.account_id
        and aware(interview.scheduled_at) == aware(grant.scheduled_at)
        and ((cv.screening_contact or {}).get("email") or "").strip().lower() == invitation.recipient.lower())


def redeem_access(db, session_id, token):
    grant_hash = hash_token(token)
    grant = db.get(InterviewAccessGrant, grant_hash)
    if not grant or grant.interview_id != session_id or not valid_grant(db, grant):
        return None
    now = datetime.now(timezone.utc)
    changed = db.execute(update(InterviewAccessGrant).where(InterviewAccessGrant.token_hash == grant_hash,
        InterviewAccessGrant.used_at.is_(None), InterviewAccessGrant.expires_at > now).values(used_at=now)
        .execution_options(synchronize_session=False))
    if changed.rowcount != 1:
        return None
    cookie = token_urlsafe(32)
    expires = min(aware(grant.expires_at), now + timedelta(hours=8))
    db.add(InterviewGuestSession(token_hash=hash_token(cookie), grant_hash=grant_hash, expires_at=expires))
    db.commit()
    return cookie, int((expires - now).total_seconds())


def guest_user(db, token_hash, session_id):
    session = db.scalar(select(InterviewGuestSession).where(InterviewGuestSession.token_hash == token_hash,
        InterviewGuestSession.expires_at > datetime.now(timezone.utc)))
    grant = db.get(InterviewAccessGrant, session.grant_hash) if session else None
    if grant and grant.interview_id == session_id and valid_grant(db, grant):
        return GuestParticipant(id=grant.candidate_id, interview_id=grant.interview_id)
    return None
