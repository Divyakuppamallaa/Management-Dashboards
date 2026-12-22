from argparse import ArgumentParser
from getpass import getpass

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError

from .auth import new_user, now
from .config import Settings
from .db import build_engine
from .schema import login_attempts, reset_tokens, sessions


def main():
    parser = ArgumentParser(prog="python -m backend")
    commands = parser.add_subparsers(dest="command", required=True)
    user = commands.add_parser("create-user", help="Create a local account without an email invitation")
    user.add_argument("--name", required=True)
    user.add_argument("--email", required=True)
    user.add_argument("--role", required=True, choices=["SUPER_ADMIN", "ADMIN", "RECRUITER", "HIRING_MANAGER", "CRM_USER"])
    commands.add_parser("prune-auth", help="Remove expired session, reset and login attempt rows")
    args = parser.parse_args()
    settings = Settings.from_env()
    if not settings.database_url:
        parser.error("Configure DATABASE_URL before using this command")
    engine = build_engine(settings.database_url)
    try:
        if args.command == "create-user":
            try:
                email = TypeAdapter(EmailStr).validate_python(args.email)
            except ValidationError:
                parser.error("Enter a valid email address")
            if not 1 <= len(args.name.strip()) <= 200:
                parser.error("Names must contain 1 to 200 characters")
            password = getpass("Password (12 to 256 characters): ")
            if not 12 <= len(password) <= 256:
                parser.error("Passwords must contain 12 to 256 characters")
            if password != getpass("Confirm password: "):
                parser.error("Passwords do not match")
            try:
                with engine.begin() as db:
                    new_user(db, name=args.name, email=email, role=args.role, password=password)
            except IntegrityError:
                parser.error("An account with that email already exists")
            print("HireFlow account created")
        else:
            timestamp = now()
            with engine.begin() as db:
                for table, expiry in [(sessions, sessions.c.expiresAt), (reset_tokens, reset_tokens.c.expiresAt), (login_attempts, login_attempts.c.until)]:
                    result = db.execute(delete(table).where(expiry < timestamp))
                    print(f"{table.name}: removed {result.rowcount} expired rows")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
