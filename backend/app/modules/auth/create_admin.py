from argparse import ArgumentParser
from getpass import getpass
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from app.db.session import SessionLocal
from app.modules.auth.accounts import AccountExistsError, create_account
from app.modules.auth.schemas import Registration
from app.core.logging import setup_logging

def main():
    parser = ArgumentParser(description="Create a NiyogAyna admin account")
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", required=True)
    args = parser.parse_args()
    setup_logging("admin_cli")
    password = getpass("Password (12-128 characters): ")
    if password != getpass("Confirm password: "):
        parser.exit(1, "Passwords do not match\n")
    try:
        payload = Registration(email=args.email, full_name=args.name, password=password)
    except ValidationError as exc:
        errors = "; ".join(f"{error['loc'][0]}: {error['msg']}" for error in exc.errors())
        parser.exit(1, f"Invalid account: {errors}\n")
    try:
        with SessionLocal() as db:
            create_account(db, payload, "admin")
    except AccountExistsError as exc:
        parser.exit(1, f"{exc}\n")
    except SQLAlchemyError:
        parser.exit(1, "Database unavailable; apply migrations and check the connection\n")
    print("Admin account created")

if __name__ == "__main__":
    main()
