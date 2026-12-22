from datetime import UTC, datetime, timedelta
from hashlib import scrypt, sha256
from hmac import compare_digest
from secrets import token_bytes, token_urlsafe
from typing import Annotated, Literal
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyCookie
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from sqlalchemy import case, delete, insert, select, update
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError

from .config import Settings
from .contracts import Id
from .db import Db
from .outbound_mail import send_message
from .schema import candidate_email_changes, candidates, login_attempts, reset_tokens, sessions, users


router = APIRouter(prefix="/api/auth", tags=["Authentication"])
admin_router = APIRouter(prefix="/api/users", tags=["User management"])
cookie = "__Host-hireflow"
local_cookie = "hireflow_dev"
cookie_documentation = APIKeyCookie(name=cookie, auto_error=False, description="HttpOnly session cookie. Local HTTP uses hireflow_dev.")
session_lifetime = timedelta(hours=12)
reset_lifetime = timedelta(minutes=45)
role_values = Literal["SUPER_ADMIN", "ADMIN", "RECRUITER", "HIRING_MANAGER", "CRM_USER", "CANDIDATE", "INTERVIEWER", "HR_MANAGER"]
ADMIN = frozenset({"SUPER_ADMIN", "ADMIN"})
CRM = ADMIN | {"CRM_USER"}
ATS_WRITE = ADMIN | {"RECRUITER", "HR_MANAGER"}
ATS_READ = ATS_WRITE | {"HIRING_MANAGER"}
INTERVIEW_READ = ATS_READ | {"INTERVIEWER"}
APPROVE = ADMIN
CANDIDATE = frozenset({"CANDIDATE"})


class Login(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class EmailBody(BaseModel):
    email: EmailStr


class Reset(BaseModel):
    token: str = Field(min_length=32, max_length=128)
    password: str = Field(min_length=12, max_length=256)


class PasswordChange(BaseModel):
    currentPassword: str = Field(min_length=1, max_length=256)
    newPassword: str = Field(min_length=12, max_length=256)
    confirmPassword: str = Field(min_length=12, max_length=256)


DateFormat = Literal["DD/MM/YYYY", "MM/DD/YYYY", "YYYY-MM-DD"]
NoticeCategory = Literal["application", "interview", "referral", "job", "system", "interviewAssignment", "interviewSchedule"]


class AtsPreferences(BaseModel):
    dateFormat: DateFormat | None = None
    inApp: dict[NoticeCategory, bool] = Field(default_factory=dict)
    timeFormat: Literal["12h", "24h"] | None = None


class User(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: Id
    name: str
    email: EmailStr
    role: role_values
    active: bool
    timezone: str
    notify: bool
    atsPreferences: AtsPreferences = Field(default_factory=AtsPreferences)


class Invitation(EmailBody):
    name: str = Field(min_length=1, max_length=200)
    role: role_values


class UserAccess(BaseModel):
    role: role_values
    active: bool


class Preferences(BaseModel):
    timezone: str = Field(max_length=64)
    notify: bool

    @field_validator("timezone")
    @classmethod
    def timezone_exists(cls, value):
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Enter an IANA time zone such as Asia/Kolkata") from exc
        return value


class AtsWorkspacePreferences(Preferences):
    atsPreferences: AtsPreferences | None = None


def now():
    return datetime.now(UTC)


def digest(value):
    return sha256(value.encode("utf-8")).hexdigest()


def password_hash(password, salt=None):
    if salt is None:
        salt = token_bytes(16)
    result = scrypt(password.encode("utf-8"), salt=salt, n=2**15, r=8, p=1, maxmem=64 * 1024 * 1024, dklen=64)
    return "$".join(("scrypt", salt.hex(), result.hex()))


placeholder_hash = "scrypt$" + "0" * 32 + "$" + "0" * 128


def valid_password(password, stored):
    if stored and stored.startswith("$argon2"):
        from argon2 import PasswordHasher
        from argon2.exceptions import VerificationError, InvalidHashError
        try:
            return PasswordHasher().verify(stored, password)
        except (VerificationError, InvalidHashError):
            return False

    saved = stored or placeholder_hash
    try:
        algorithm, salt, _ = saved.split("$")
        if algorithm != "scrypt":
            return False
        return compare_digest(
            password_hash(password, bytes.fromhex(salt)), saved
        ) and bool(stored)
    except ValueError:
        return False


def cookiename(request):
    return cookie if request.app.state.settings.production else local_cookie


def actor(request: Request, db: Db, _documented_cookie: Annotated[str | None, Depends(cookie_documentation)] = None):
    token = request.cookies.get(cookiename(request))
    if not token or len(token) > 128:
        raise HTTPException(401, "Sign in to continue")
    row = db.execute(
        select(users).join(sessions, sessions.c.userId == users.c.id)
        .where(sessions.c.digest == digest(token), sessions.c.expiresAt > now(),
               users.c.active.is_(True), users.c.deletedAt.is_(None))
    ).mappings().one_or_none()
    if row is None:
        raise HTTPException(401, "Your session has expired")
    return User.model_validate(row)


Actor = Annotated[User, Depends(actor)]


def require(user, roles):
    if user.role not in roles:
        raise HTTPException(403, "You do not have permission for this action")


def throttle(db, key, limit):
    # Upsert counts atomically so parallel attempts use the same window.
    timestamp = now()
    deadline = timestamp + timedelta(minutes=15)
    dialect_insert = postgres_insert if db.dialect.name == "postgresql" else sqlite_insert
    expired = login_attempts.c.until <= timestamp
    count = db.execute(
        dialect_insert(login_attempts).values(key=digest(key), count=1, until=deadline)
        .on_conflict_do_update(index_elements=[login_attempts.c.key], set_={
            "count": case((expired, 1), else_=login_attempts.c.count + 1),
            "until": case((expired, deadline), else_=login_attempts.c.until),
        }).returning(login_attempts.c.count)
    ).scalar_one()
    return count <= limit


def mail_ready(settings: Settings):
    return bool(settings.smtp_host and settings.mail_from)


def send_link(settings: Settings, recipient: str, token: str, *, registration=False, candidate=False, job_id=None):
    subject = "Register your HireFlow account" if registration else "Set your HireFlow password"
    path = "/register" if registration else "/reset-password"
    if candidate:
        path = "/candidate/verify" if registration else "/candidate/reset-password"
        if job_id:
            path += f"?job={job_id}"
    action_url = f"{settings.public_url}{path}#token={token}"
    action_label = ("Verify Email & Set Password" if candidate else "Activate Account") if registration else "Reset Password"
    send_message(settings, recipient, subject,
        f"Open {settings.public_url}{path}#token={token} to set a HireFlow password. "
        "This link expires in 45 minutes and works once. If you did not request this email, you can ignore it.",
        action_url=action_url, action_label=action_label,
    )


def reset_link(db, user_id):
    db.execute(delete(reset_tokens).where(reset_tokens.c.userId == user_id))
    token = token_urlsafe(32)
    db.execute(insert(reset_tokens).values(digest=digest(token), userId=user_id, expiresAt=now() + reset_lifetime))
    return token


@router.post("/login", response_model=User)
def login(body: Login, request: Request, response: Response, db: Db):
    email = body.email.casefold()
    client = request.client.host if request.client else "unknown"
    if not throttle(db, f"login-ip:{client}", 60) or not throttle(db, f"login-account:{email}", 10):
        return JSONResponse({"detail": "Too many attempts. Try again in 15 minutes."}, 429, headers={"Retry-After": "900"})
    row = db.execute(select(users).where(users.c.email == email, users.c.deletedAt.is_(None))
                     .with_for_update()).mappings().one_or_none()
    stored = row["passwordHash"] if row else None
    if not valid_password(body.password, stored) or not row["active"]:
        return JSONResponse({"detail": "Email or password is incorrect"}, 401)
    db.execute(delete(login_attempts).where(login_attempts.c.key == digest(f"login-account:{email}")))
    previous = request.cookies.get(cookiename(request))
    if previous:
        db.execute(delete(sessions).where(sessions.c.digest == digest(previous)))
    token = token_urlsafe(32)
    db.execute(insert(sessions).values(userId=row["id"], digest=digest(token), expiresAt=now() + session_lifetime))
    response.set_cookie(
        cookiename(request), token, path="/", max_age=int(session_lifetime.total_seconds()),
        secure=request.app.state.settings.production, httponly=True, samesite="strict",
    )
    return row


@router.get("/me", response_model=User)
def me(user: Actor):
    return user


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, db: Db):
    token = request.cookies.get(cookiename(request))
    if token:
        db.execute(delete(sessions).where(sessions.c.digest == digest(token)))
    response.delete_cookie(cookiename(request), path="/", secure=request.app.state.settings.production, httponly=True, samesite="strict")


@router.post("/logout-all", status_code=204)
def logout_all(request: Request, response: Response, user: Actor, db: Db):
    require(user, CANDIDATE)
    db.execute(select(users.c.id).where(users.c.id == user.id).with_for_update()).scalar_one()
    db.execute(delete(sessions).where(sessions.c.userId == user.id))
    response.delete_cookie(cookiename(request), path="/", secure=request.app.state.settings.production, httponly=True, samesite="strict")


@router.post("/forgot-password", status_code=202)
def forgot(body: EmailBody, request: Request, tasks: BackgroundTasks, db: Db):
    email = body.email.casefold()
    settings = request.app.state.settings
    client = request.client.host if request.client else "unknown"
    if mail_ready(settings) and throttle(db, f"reset-ip:{client}", 30) and throttle(db, f"reset:{email}", 3):
        row = db.execute(select(users.c.id, users.c.role, users.c.passwordHash).where(users.c.email == email, users.c.active.is_(True),
                                                 users.c.deletedAt.is_(None)).with_for_update()).one_or_none()
        if row:
            token = reset_link(db, row.id)
            if row.role in CANDIDATE:
                tasks.add_task(send_link, settings, email, token, candidate=True, registration=row.passwordHash is None)
            else:
                tasks.add_task(send_link, settings, email, token)
    return {"message": "If the account is eligible, a password link will be emailed."}


def set_password_from_link(db, body: Reset, *, registration=False):
    key = digest(body.token)
    target = db.execute(select(reset_tokens.c.userId).where(reset_tokens.c.digest == key)).scalar_one_or_none()
    if not target:
        return False
    account = db.execute(select(users).where(users.c.id == target, users.c.deletedAt.is_(None))
                         .with_for_update()).mappings().one_or_none()
    if not account or not account["active"] or (registration and account["passwordHash"] is not None):
        return False
    used = db.execute(
        delete(reset_tokens).where(reset_tokens.c.digest == key, reset_tokens.c.expiresAt > now())
        .returning(reset_tokens.c.userId)
    ).scalar_one_or_none()
    if not used:
        return False
    if account["role"] in CANDIDATE and account["passwordHash"] is None:
        from .candidate_profiles import claim_verified_profile

        claim_verified_profile(db, account)
    db.execute(update(users).where(users.c.id == target).values(passwordHash=password_hash(body.password)))
    db.execute(delete(sessions).where(sessions.c.userId == target))
    db.execute(delete(reset_tokens).where(reset_tokens.c.userId == target))
    return True


@router.post("/register", status_code=204)
def register(body: Reset, db: Db):
    if not set_password_from_link(db, body, registration=True):
        raise HTTPException(400, "The invitation link is invalid or has expired")


@router.post("/reset-password", status_code=204)
def reset(body: Reset, db: Db):
    if not set_password_from_link(db, body):
        raise HTTPException(400, "The password link is invalid or has expired")


@router.put("/preferences", response_model=User)
def preferences(body: AtsWorkspacePreferences, user: Actor, db: Db):
    values = body.model_dump(exclude_none=True)
    if "atsPreferences" in values:
        require(user, {"HR_MANAGER", "INTERVIEWER"})
    saved = db.execute(update(users).where(users.c.id == user.id).values(**values).returning(users)).mappings().one()
    return saved


@router.put("/password", status_code=204)
def change_workspace_password(body: PasswordChange, user: Actor, db: Db, request: Request):
    require(user, CANDIDATE | {"INTERVIEWER"})
    if body.newPassword != body.confirmPassword or body.newPassword == body.currentPassword:
        raise HTTPException(422, "Enter a different new password and confirm it.")
    key = f"password-change:{user.id}"
    if not throttle(db, key, 10):
        return JSONResponse({"detail": "Too many attempts. Try again in 15 minutes."}, 429,
                            headers={"Retry-After": "900"})
    password = db.scalar(select(users.c.passwordHash).where(users.c.id == user.id).with_for_update())
    if not valid_password(body.currentPassword, password):
        return JSONResponse({"detail": "Current password is incorrect."}, 422)
    db.execute(update(users).where(users.c.id == user.id).values(passwordHash=password_hash(body.newPassword)))
    token = request.cookies.get(cookiename(request))
    db.execute(delete(sessions).where(sessions.c.userId == user.id, sessions.c.digest != digest(token)))
    db.execute(delete(reset_tokens).where(reset_tokens.c.userId == user.id))
    db.execute(delete(login_attempts).where(login_attempts.c.key == digest(key)))


def new_user(db, *, name, email, role, password=None):
    values = {
        "id": str(uuid4()), "name": name.strip(), "email": email.casefold(),
        "role": role, "active": True, "timezone": "UTC", "notify": True,
        "passwordHash": password_hash(password) if password else None,
    }
    if not values["name"]:
        raise HTTPException(422, "Enter a display name")
    return db.execute(insert(users).values(values).returning(users)).mappings().one()


@admin_router.get("", response_model=list[User])
def list_users(user: Actor, db: Db):
    require(user, ADMIN)
    return db.execute(select(users).where(users.c.deletedAt.is_(None)).order_by(users.c.name, users.c.id)).mappings().all()


@admin_router.post("", response_model=User, status_code=201)
def invite(body: Invitation, user: Actor, db: Db, request: Request, tasks: BackgroundTasks):
    require(user, ADMIN)
    if body.role in CANDIDATE or body.role == "SUPER_ADMIN" or (body.role == "ADMIN" and user.role != "SUPER_ADMIN"):
        raise HTTPException(403, "This role cannot be assigned")
    settings = request.app.state.settings
    if not mail_ready(settings):
        raise HTTPException(503, "Configure SMTP before inviting users")
    try:
        with db.begin_nested():
            row = new_user(db, name=body.name, email=body.email, role=body.role)
    except IntegrityError as exc:
        if db.scalar(select(users.c.id).where(users.c.email == body.email.casefold())):
            raise HTTPException(409, "An existing account already uses this email") from exc
        raise
    tasks.add_task(send_link, settings, row["email"], reset_link(db, row["id"]), registration=True)
    return row


def lock_managed_accounts(db, user, user_id):
    require(user, ADMIN)
    if user_id == user.id:
        raise HTTPException(403, "You cannot manage your own account here")
    # Lock in a consistent order and recheck the caller after any concurrent account changes.
    rows = db.execute(select(users).where(users.c.id.in_((user.id, user_id)), users.c.deletedAt.is_(None))
                      .order_by(users.c.id).with_for_update()).mappings()
    accounts = {row["id"]: row for row in rows}
    caller = accounts.get(user.id)
    if not caller or not caller["active"]:
        raise HTTPException(401, "Your session has expired")
    if caller["role"] not in ADMIN:
        raise HTTPException(403, "You do not have permission for this action")
    target = accounts.get(user_id)
    if not target:
        raise HTTPException(404, "User not found")
    return caller, target


@admin_router.put("/{user_id}", response_model=User)
def change_access(user_id: Id, body: UserAccess, user: Actor, db: Db):
    caller, target = lock_managed_accounts(db, user, user_id)
    if target["role"] == "SUPER_ADMIN" or body.role == "SUPER_ADMIN":
        raise HTTPException(403, "This account cannot be changed here")
    if (target["role"] in CANDIDATE) != (body.role in CANDIDATE):
        raise HTTPException(403, "Candidate accounts keep their candidate role")
    if caller["role"] == "ADMIN" and "ADMIN" in {target["role"], body.role}:
        raise HTTPException(403, "Only a Super Admin can change administrator access")
    if target["role"] != body.role or not body.active:
        db.execute(delete(sessions).where(sessions.c.userId == user_id))
    return db.execute(update(users).where(users.c.id == user_id).values(**body.model_dump()).returning(users)).mappings().one()


@admin_router.delete("/{user_id}", status_code=204)
def delete_user(user_id: Id, user: Actor, db: Db):
    caller, target = lock_managed_accounts(db, user, user_id)
    if target["role"] in ADMIN and caller["role"] != "SUPER_ADMIN":
        raise HTTPException(403, "Only a Super Admin can delete an administrator account")
    retire_account(db, target, delete_account=True)
    return Response(status_code=204)


def retire_account(db, target, *, delete_account):
    user_id = target["id"]
    values = {"active": False}
    if delete_account:
        values.update(deletedAt=now(), passwordHash=None,
                      archivedEmail=target["email"], email=f"{user_id}@deleted.invalid")
    db.execute(update(users).where(users.c.id == user_id).values(**values))
    db.execute(delete(sessions).where(sessions.c.userId == user_id))
    db.execute(delete(reset_tokens).where(reset_tokens.c.userId == user_id))
    if target["role"] in CANDIDATE:
        db.execute(delete(candidate_email_changes).where(candidate_email_changes.c.userId == user_id))
    if delete_account and target["role"] in CANDIDATE:
        db.execute(update(candidates).where(candidates.c.userId == user_id).values(userId=None))
