from datetime import datetime, timezone
from typing import Annotated
from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.modules.auth.models import AuthSession, User
from app.modules.auth.security import hash_token

COOKIE_NAME = "niyogayna_session"
Database = Annotated[Session, Depends(get_db)]

def require_same_origin(request: Request):
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        if request.headers.get("X-Requested-With") != "NiyogAyna" or request.headers.get("Sec-Fetch-Site") == "cross-site":
            raise HTTPException(403, "Same-origin request required")

def current_user(request: Request, db: Database) -> User:
    require_same_origin(request)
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
