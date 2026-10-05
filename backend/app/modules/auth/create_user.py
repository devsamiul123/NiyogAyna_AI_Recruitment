from argparse import ArgumentParser
from getpass import getpass
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from app.db.session import SessionLocal
from app.modules.auth.models import User
from app.modules.auth.schemas import UserCreate
from app.modules.auth.security import hash_password

def main():
    parser = ArgumentParser(description="Create a NiyogAyna login account")
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--role", required=True, choices=["interviewer", "candidate"])
    args = parser.parse_args()
    password = getpass("Password (12–128 characters): ")
    if password != getpass("Confirm password: "):
        parser.exit(1, "Passwords do not match\n")
    try:
        payload = UserCreate(email=args.email, full_name=args.name, role=args.role, password=password)
    except ValidationError as exc:
        errors = "; ".join(f"{error['loc'][0]}: {error['msg']}" for error in exc.errors())
        parser.exit(1, f"Invalid account: {errors}\n")
    try:
        with SessionLocal() as db:
            if db.scalar(select(User.id).where(User.email == str(payload.email))):
                parser.exit(1, "An account with that email already exists\n")
            db.add(User(email=str(payload.email), full_name=payload.full_name, role=payload.role,
                        password_hash=hash_password(payload.password.get_secret_value())))
            db.commit()
    except IntegrityError:
        parser.exit(1, "An account with that email already exists\n")
    except SQLAlchemyError:
        parser.exit(1, "Database unavailable; apply migrations and check the connection\n")
    print("Account created")

if __name__ == "__main__":
    main()
