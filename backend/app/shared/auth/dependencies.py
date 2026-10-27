from datetime import datetime, timezone
import re
from uuid import UUID
from typing import Annotated
from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.shared.auth.models import AuthSession, User
from app.shared.auth.security import hash_token

COOKIE_NAME = "niyogayna_session"
Database = Annotated[Session, Depends(get_db)]

def require_same_origin(request: Request):
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        if request.headers.get("X-Requested-With") != "NiyogAyna" or request.headers.get("Sec-Fetch-Site") == "cross-site":
            raise HTTPException(403, "Same-origin request required")

def current_user(request: Request, db: Database) -> User:
    require_same_origin(request)
    from app.modules.interviews.room.guest_access import GUEST_COOKIE, guest_user
    match = re.fullmatch(r"/api/v1/(?:interviews/sessions|interview-sessions)/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})(/(access-status|join|rtc-config|signal-ticket|livekit-token|transcription-consent))?", request.url.path, re.I)
    guest_token = request.cookies.get(GUEST_COOKIE, "")
    if match and guest_token and len(guest_token) <= 128:
        guest = guest_user(db, hash_token(guest_token), UUID(match[1]))
        if guest:
            return guest
    token = request.cookies.get(COOKIE_NAME)
    if token and len(token) <= 128:
        user = db.scalar(select(User).join(AuthSession, AuthSession.user_id == User.id).where(
            AuthSession.token_hash == hash_token(token), AuthSession.expires_at > datetime.now(timezone.utc),
        ))
        if user:
            return user
    raise HTTPException(401, "Please sign in")

CurrentUser = Annotated[User, Depends(current_user)]

def require_interviewer(user: CurrentUser) -> User:
    if user.role != "interviewer":
        raise HTTPException(403, "Interviewer access required")
    return user

def require_admin(user: CurrentUser) -> User:
    if user.role != "admin":
        raise HTTPException(403, "Admin access required")
    return user
