from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.modules.auth.models import User
from app.modules.auth.schemas import Registration
from app.modules.auth.security import hash_password
from app.core.logging import log_event

class AccountExistsError(ValueError):
    pass

def create_account(db: Session, payload: Registration, role: str) -> User:
    if db.scalar(select(User.id).where(User.email == str(payload.email))):
        raise AccountExistsError("An account with that email already exists")
    user = User(email=str(payload.email), full_name=payload.full_name, role=role,
                password_hash=hash_password(payload.password.get_secret_value()))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AccountExistsError("An account with that email already exists") from None
    db.refresh(user)
    log_event("ACCOUNT", "account_created", role=role)
    return user
