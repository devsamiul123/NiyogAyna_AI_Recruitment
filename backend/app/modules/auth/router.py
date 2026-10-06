from datetime import datetime, timedelta, timezone
from secrets import token_urlsafe
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import delete, select, update
from app.core.config import get_settings
from app.core.logging import log_event
from app.modules.auth.dependencies import COOKIE_NAME, CurrentUser, Database, require_same_origin
from app.modules.auth.models import AuthSession, User
from app.modules.auth.accounts import AccountExistsError, create_account
from app.modules.auth.schemas import AccountDelete, Login, ProfileUpdate, Registration, UserRead
from app.modules.auth.deletion import delete_account
from app.modules.candidates.models import Candidate
from app.modules.auth.security import hash_password, hash_token, verify_password

router = APIRouter(prefix="/api/v1/auth", tags=["Login and access"])
dummy_hash = hash_password(token_urlsafe(32))

@router.post("/register", response_model=UserRead, status_code=201, dependencies=[Depends(require_same_origin)])
def register(payload: Registration, db: Database):
    try:
        return create_account(db, payload, "candidate")
    except AccountExistsError as exc:
        raise HTTPException(409, str(exc)) from None

@router.post("/login", response_model=UserRead, dependencies=[Depends(require_same_origin)])
def login(payload: Login, request: Request, response: Response, db: Database):
    user = db.scalar(select(User).where(User.email == str(payload.email)))
    valid = verify_password(payload.password.get_secret_value(), user.password_hash if user else dummy_hash)
    if not user or not valid:
        log_event("AUTH", "login_rejected")
        raise HTTPException(401, "Invalid email or password")
    settings = get_settings()
    now = datetime.now(timezone.utc)
    token = token_urlsafe(32)
    previous = request.cookies.get(COOKIE_NAME, "")
    db.execute(delete(AuthSession).where((AuthSession.expires_at <= now) | (AuthSession.token_hash == hash_token(previous))))
    db.add(AuthSession(token_hash=hash_token(token), user_id=user.id, expires_at=now + timedelta(hours=settings.session_hours)))
    db.commit()
    log_event("AUTH", "login_succeeded", role=user.role)
    response.set_cookie(COOKIE_NAME, token, max_age=settings.session_hours * 3600, httponly=True,
                        secure=settings.session_cookie_secure, samesite="strict", path="/api")
    return user

@router.get("/me", response_model=UserRead)
def me(user: CurrentUser):
    return user

@router.patch("/me", response_model=UserRead)
def update_profile(payload: ProfileUpdate, user: CurrentUser, db: Database):
    email = str(payload.email)
    if db.scalar(select(User.id).where(User.email == email, User.id != user.id)):
        raise HTTPException(409, "An account with that email already exists")
    user.email, user.full_name = email, payload.full_name
    if user.role == "candidate":
        db.execute(update(Candidate).where(Candidate.user_id == user.id).values(email=email, full_name=payload.full_name))
    db.commit()
    db.refresh(user)
    log_event("ACCOUNT", "profile_updated", role=user.role)
    return user

@router.delete("/me", status_code=204)
def delete_own_account(payload: AccountDelete, user: CurrentUser, db: Database, response: Response):
    if user.role != "candidate":
        raise HTTPException(403, "Only candidates can delete their own account")
    if not verify_password(payload.password.get_secret_value(), user.password_hash):
        raise HTTPException(403, "Password is incorrect")
    delete_account(db, user)
    response.delete_cookie(COOKIE_NAME, path="/api", httponly=True, secure=get_settings().session_cookie_secure, samesite="strict")

@router.post("/logout", status_code=204, dependencies=[Depends(require_same_origin)])
def logout(request: Request, response: Response, db: Database):
    token = request.cookies.get(COOKIE_NAME, "")
    db.execute(delete(AuthSession).where(AuthSession.token_hash == hash_token(token)))
    db.commit()
    log_event("AUTH", "logout")
    response.delete_cookie(COOKIE_NAME, path="/api", httponly=True,
                           secure=get_settings().session_cookie_secure, samesite="strict")
