from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from uuid import UUID
from app.modules.auth.deletion import delete_account
from app.modules.auth.accounts import AccountExistsError, create_account
from app.modules.auth.dependencies import CurrentUser, Database, require_admin
from app.modules.auth.models import User
from app.modules.auth.schemas import StaffCreate, UserRead

router = APIRouter(prefix="/api/v1/admin", tags=["Admin"], dependencies=[Depends(require_admin)])

@router.get("/users", response_model=list[UserRead])
def list_users(db: Database, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    return db.scalars(select(User).order_by(User.created_at.desc(), User.id).offset(offset).limit(limit)).all()

@router.post("/users", response_model=UserRead, status_code=201)
def create_user(payload: StaffCreate, db: Database):
    try:
        return create_account(db, payload, payload.role)
    except AccountExistsError as exc:
        raise HTTPException(409, str(exc)) from None

@router.delete("/users/{user_id}", status_code=204)
def delete_user(user_id: UUID, user: CurrentUser, db: Database):
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(404, "Account not found")
    if target.id == user.id:
        raise HTTPException(409, "You cannot delete your current admin account")
    delete_account(db, target)
