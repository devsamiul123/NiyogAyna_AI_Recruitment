from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, SecretStr, Field
from app.core.config import get_settings
from app.core.links import application_origin
from app.modules.auth.dependencies import CurrentUser, Database, require_same_origin
from app.modules.interviews.guest_access import GUEST_COOKIE, guest_user, redeem_access
from app.modules.auth.security import hash_token
from app.modules.interviews.sessions import session_for

router = APIRouter(prefix="/api/v1/interview-sessions", tags=["Interview invitation access"])


class AccessToken(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: SecretStr = Field(min_length=43, max_length=128)


@router.post("/{session_id}/access", dependencies=[Depends(require_same_origin)])
def redeem(session_id: UUID, payload: AccessToken, request: Request, response: Response, db: Database):
    existing = request.cookies.get(GUEST_COOKIE, "")
    if existing and len(existing) <= 128 and guest_user(db, hash_token(existing), session_id):
        return {"interview_id": session_id}
    result = redeem_access(db, session_id, payload.token.get_secret_value())
    if not result:
        raise HTTPException(403, "Invitation link is expired, already used or no longer valid. Ask the interviewer for a new invitation.")
    token, seconds = result
    response.set_cookie(GUEST_COOKIE, token, max_age=seconds, httponly=True, samesite="strict", path="/api",
        secure=get_settings().session_cookie_secure or application_origin().startswith("https://"))
    return {"interview_id": session_id}


@router.get("/{session_id}/access-status")
def access_status(session_id: UUID, user: CurrentUser, db: Database):
    _, role = session_for(db, session_id, user)
    return {"role": role, "guest": bool(getattr(user, "guest", False))}
