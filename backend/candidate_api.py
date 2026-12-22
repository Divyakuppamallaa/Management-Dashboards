from datetime import UTC, datetime
from decimal import Decimal
import re
from secrets import token_urlsafe
from typing import Annotated, Generic, Literal, TypeVar

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import Numeric, case, cast, delete, func, insert, or_, select, update
from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool

from . import contracts as c
from . import schema as t
from .ats_api import add_application, candidate_rules, interview_rules, list_notices, mark_notices, notify, set_application_stage, without_metadata
from .auth import ADMIN, Actor, CANDIDATE, EmailBody, Preferences, User, digest, mail_ready, new_user, now, require, reset_lifetime, reset_link, send_link, throttle
from .auth import cookiename, retire_account, valid_password
from .candidate_documents import DOCX, PDF, Resume, current_resume, read_resume, resume_response, retire_resume
from .candidate_profiles import candidate_profile
from .careers import PublicJob, published_jobs
from .db import Db
from .outbound_mail import queue_candidate_mail, send_message
from .records import data, new_id, required, store
from .resume_parser import ResumeInformation, ResumeParsing, parse_resume, reviewed_parsing


router = APIRouter(prefix="/api/candidate", tags=["Candidate Portal"])
PageNumber = Annotated[int, Query(alias="page", ge=1, le=1_000_000)]
PageSize = Annotated[int, Query(ge=1, le=100)]
Item = TypeVar("Item")


class Page(BaseModel, Generic[Item]):
    items: list[Item]
    page: int
    pageSize: int
    total: int


class CandidateAddress(EmailBody):
    model_config = ConfigDict(extra="forbid")
    jobId: c.Id | None = None


class CandidateRegistration(CandidateAddress):
    name: c.Name


class Message(BaseModel):
    message: str


class Profile(c.CandidateProfile):
    model_config = ConfigDict(extra="ignore")
    id: c.Id
    email: EmailStr


class CompleteProfile(c.CandidateProfile):
    phone: Annotated[str, Field(pattern=r"^[+()0-9 .-]{7,30}$")]
    qualification: c.Short
    graduationYear: Annotated[int, Field(ge=1950, le=2100)]
    experience: Annotated[Decimal, Field(ge=0, le=40, decimal_places=2)]
    employmentStatus: Literal["Employed", "Unemployed", "Student", "Self-employed", "Other"]
    skills: c.Long


class SubmitApplication(c.Input):
    jobId: c.Id
    resumeId: c.Id
    coverLetter: c.Long | None = None
    consent: Literal[True]


class Application(BaseModel):
    id: c.Id
    jobId: c.Id
    jobTitle: str
    stage: c.Stage
    createdAt: datetime
    updatedAt: datetime
    source: str | None = None
    coverLetter: str | None = None
    resumeId: c.Id | None = None
    resumeName: str | None = None
    consentAt: datetime | None = None
    canWithdraw: bool = False


class StageEvent(BaseModel):
    stage: c.Stage
    createdAt: datetime


class Interview(BaseModel):
    id: c.Id
    applicationId: c.Id
    jobTitle: str
    startsAt: datetime
    endsAt: datetime
    mode: str
    status: str
    interviewType: str | None = None
    interviewerName: str | None = None
    location: str | None = None
    candidateInstructions: str | None = None
    allowCandidateChanges: bool = False
    candidateRescheduleRequested: bool = False


class Notice(BaseModel):
    id: c.Id
    message: str
    path: str
    read: bool
    createdAt: datetime


class Notices(BaseModel):
    items: list[Notice]
    total: int
    unread: int


class Dashboard(BaseModel):
    applications: int
    underReview: int
    upcomingInterviews: int
    offers: int
    recent: list[Application]
    jobs: list[PublicJob]
    profileCompletion: int
    appliedJobIds: list[c.Id]
    notifications: Notices


class EmailProof(c.Input):
    token: Annotated[str, Field(min_length=32, max_length=128)]


def signed_in_candidate(user: Actor):
    require(user, CANDIDATE)
    return user


CandidateActor = Annotated[User, Depends(signed_in_candidate)]


def paged(db, query, order, page, limit, *, serialize=data):
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.execute(query.order_by(*order).offset((page - 1) * limit).limit(limit)).mappings()
    return {"items": [serialize(row) for row in rows], "page": page, "pageSize": limit, "total": total}


def request_registration(body, request, tasks, db, *, resend):
    settings = request.app.state.settings
    if not mail_ready(settings):
        raise HTTPException(503, "Candidate email registration is unavailable")
    email = body.email.casefold()
    if len(email) > 254:
        raise HTTPException(422, "Email is too long")
    client = request.client.host if request.client else "unknown"
    if not throttle(db, f"candidate-ip:{client}", 20) or not throttle(db, f"candidate-email:{email}", 5):
        return JSONResponse({"detail": "Too many registration attempts"}, status_code=429, headers={"Retry-After": "900"})
    result = {"message": "If the address is eligible, a verification link will be requested. Check your inbox or use Resend link."}
    account = db.execute(select(t.users).where(t.users.c.email == email).with_for_update()).mappings().one_or_none()
    if account:
        if resend and account["role"] in CANDIDATE and account["active"] and account["passwordHash"] is None:
            tasks.add_task(send_link, settings, email, reset_link(db, account["id"]), registration=True, candidate=True, job_id=body.jobId)
        return result
    if resend:
        return result
    try:
        with db.begin_nested():
            account = new_user(db, name=body.name, email=email, role="CANDIDATE")
    except IntegrityError:
        return result
    # Only the account exists until the email link proves ownership.
    tasks.add_task(send_link, settings, email, reset_link(db, account["id"]), registration=True, candidate=True, job_id=body.jobId)
    return result


@router.post("/register", response_model=Message, status_code=202)
def register_candidate(body: CandidateRegistration, request: Request, tasks: BackgroundTasks, db: Db):
    return request_registration(body, request, tasks, db, resend=False)


@router.post("/register/resend", response_model=Message, status_code=202)
def resend_candidate(body: CandidateAddress, request: Request, tasks: BackgroundTasks, db: Db):
    return request_registration(body, request, tasks, db, resend=True)


@router.get("/jobs", response_model=Page[PublicJob])
def browse_jobs(db: Db, q: Annotated[str, Query(max_length=200)] = "", location: Annotated[str, Query(max_length=200)] = "",
                employment: c.Employment | None = None, experience: Annotated[Decimal | None, Query(ge=0, le=40, decimal_places=2)] = None,
                page: PageNumber = 1, limit: PageSize = 24):
    jobs = t.jobs
    filters = list(published_jobs())
    if q.strip():
        needle = q.strip().lower()
        fields = (jobs.c.name, t.companies.c.name, *(jobs.c.details[key].as_string() for key in ("description", "department", "skills", "qualification", "location")))
        filters.append(or_(*(func.lower(column).contains(needle, autoescape=True) for column in fields)))
    if location.strip():
        filters.append(func.lower(jobs.c.details["location"].as_string()).contains(location.strip().lower(), autoescape=True))
    if employment:
        filters.append(jobs.c.details["employment"].as_string() == employment)
    if experience is not None:
        minimum = cast(jobs.c.details["experienceMin"].as_string(), Numeric)
        maximum = cast(jobs.c.details["experienceMax"].as_string(), Numeric)
        filters.extend((or_(minimum.is_(None), minimum <= experience), or_(maximum.is_(None), maximum >= experience)))
    query = select(jobs, t.companies.c.name.label("companyName"),
                   t.companies.c.details["logoUrl"].as_string().label("companyLogo")).outerjoin(t.companies, t.companies.c.id == jobs.c.companyId)
    return paged(db, query.where(*filters), (jobs.c.publishedAt.desc(), jobs.c.id), page, limit)


@router.get("/jobs/locations", response_model=list[str])
def job_locations(db: Db, q: Annotated[str, Query(max_length=200)] = ""):
    location = t.jobs.c.details["location"].as_string()
    query = select(location).where(*published_jobs(), location.is_not(None), location != "")
    if q.strip():
        query = query.where(func.lower(location).contains(q.strip().lower(), autoescape=True))
    return db.scalars(query.distinct().order_by(location).limit(20)).all()


@router.get("/applications/applied-jobs", response_model=list[c.Id])
def applied_jobs(user: CandidateActor, db: Db):
    a = t.applications
    return db.scalars(select(a.c.jobId).where(a.c.candidateId == candidate_profile(db, user.id)["id"]).distinct()).all()


class PortalPreferences(c.Input):
    language: Literal["browser", "en"] = "browser"
    dateStyle: Literal["short", "medium", "long"] = "medium"
    timeFormat: Literal["browser", "12h", "24h"] = "browser"
    applicationUpdates: bool = True
    interviewUpdates: bool = True
    inAppUpdates: bool = True


class PortalSettings(Preferences):
    preferences: PortalPreferences


@router.get("/preferences", response_model=PortalSettings)
def get_preferences(user: CandidateActor, db: Db):
    data = db.scalar(select(t.candidate_options.c.preferences).where(t.candidate_options.c.userId == user.id))
    return {"timezone": user.timezone, "notify": user.notify, "preferences": data or {}}


@router.put("/preferences", response_model=PortalSettings)
def save_preferences(body: PortalSettings, user: CandidateActor, db: Db):
    db.execute(select(t.users.c.id).where(t.users.c.id == user.id).with_for_update()).scalar_one()
    db.execute(update(t.users).where(t.users.c.id == user.id).values(timezone=body.timezone, notify=body.notify))
    fields = body.preferences.model_dump()
    updated = db.execute(update(t.candidate_options).where(t.candidate_options.c.userId == user.id)
                         .values(preferences=fields))
    if not updated.rowcount:
        db.execute(insert(t.candidate_options).values(userId=user.id, preferences=fields))
    return body


@router.get("/saved-jobs", response_model=list[c.Id])
def get_saved_jobs(user: CandidateActor, db: Db):
    return db.scalars(select(t.saved_jobs.c.jobId).where(t.saved_jobs.c.userId == user.id)).all()


class AccountClosure(c.Input):
    action: Literal["deactivate", "delete"]
    password: Annotated[str, Field(min_length=1, max_length=256)]


@router.post("/account/close", status_code=204)
def close_account(body: AccountClosure, request: Request, user: CandidateActor, db: Db):
    if not throttle(db, f"candidate-account-closure:{user.id}", 10):
        return JSONResponse({"detail": "Too many attempts. Try again in 15 minutes."}, 429)
    target = required(db, t.users, user.id, lock=True)
    if not target["active"] or not valid_password(body.password, target["passwordHash"]):
        return JSONResponse({"detail": "Current password is incorrect."}, 422)
    if body.action == "delete":
        db.execute(delete(t.saved_jobs).where(t.saved_jobs.c.userId == user.id))
        db.execute(delete(t.candidate_options).where(t.candidate_options.c.userId == user.id))
    retire_account(db, target, delete_account=body.action == "delete")
    response = Response(status_code=204)
    response.delete_cookie(cookiename(request), path="/", secure=request.app.state.settings.production,
                           httponly=True, samesite="strict")
    return response


@router.get("/account/export")
def export_account_data(user: CandidateActor, db: Db):
    profile = get_candidate_profile(user, db)
    candidate_id = profile["id"]
    applications = [Application.model_validate(data(row)).model_dump(mode="json")
                    for row in db.execute(application_query(candidate_id)).mappings()]
    interviews = [Interview.model_validate(data(row)).model_dump(mode="json")
                  for row in db.execute(interview_query(candidate_id)).mappings()]
    export = {"profile": Profile.model_validate(profile).model_dump(mode="json"),
              "preferences": get_preferences(user, db), "savedJobs": get_saved_jobs(user, db),
              "applications": applications, "interviews": interviews,
              "currentResume": current_resume(db, candidate_id)}
    return JSONResponse(jsonable_encoder(export), headers={
        "Content-Disposition": 'attachment; filename="hireflow-my-data.json"', "Cache-Control": "no-store",
    })


@router.put("/saved-jobs/{job_id}", status_code=204)
def save_job(job_id: c.Id, user: CandidateActor, db: Db):
    required(db, t.jobs, job_id, filters=published_jobs())
    db.execute(select(t.users.c.id).where(t.users.c.id == user.id).with_for_update()).scalar_one()
    key = (t.saved_jobs.c.userId == user.id, t.saved_jobs.c.jobId == job_id)
    if not db.scalar(select(t.saved_jobs.c.jobId).where(*key)):
        db.execute(insert(t.saved_jobs).values(userId=user.id, jobId=job_id))


@router.delete("/saved-jobs/{job_id}", status_code=204)
def unsave_job(job_id: c.Id, user: CandidateActor, db: Db):
    db.execute(select(t.users.c.id).where(t.users.c.id == user.id).with_for_update()).scalar_one()
    db.execute(delete(t.saved_jobs).where(t.saved_jobs.c.userId == user.id, t.saved_jobs.c.jobId == job_id))


@router.get("/jobs/{job_id}", response_model=PublicJob)
def view_job(job_id: c.Id, db: Db):
    row = required(db, t.jobs, job_id, filters=published_jobs())
    company = db.execute(select(t.companies.c.name, t.companies.c.details["logoUrl"].as_string())
                         .where(t.companies.c.id == row["companyId"])).one_or_none()
    return {**data(row), "companyName": company[0] if company else None, "companyLogo": company[1] if company else None}


def profile_completion(profile):
    fields = ("name", "phone", "qualification", "graduationYear", "experience", "employmentStatus", "skills")
    return round(100 * sum(profile.get(field) not in (None, "") for field in fields) / len(fields))


@router.get("/profile", response_model=Profile)
def get_candidate_profile(user: CandidateActor, db: Db):
    return {**data(candidate_profile(db, user.id)), "email": user.email}


@router.put("/profile", response_model=Profile)
def update_profile(body: c.CandidateProfile, user: CandidateActor, db: Db):
    db.execute(select(t.users.c.id).where(t.users.c.id == user.id).with_for_update()).scalar_one()
    row = data(candidate_profile(db, user.id, lock=True))
    # Retain staff-only details and the verified account link.
    values = {**without_metadata(row), **body.model_dump(mode="json", exclude_unset=True)}
    candidate_rules(db, user, values, row)
    db.execute(update(t.users).where(t.users.c.id == user.id).values(name=values["name"]))
    return {**store(db, t.candidates, values, row["id"]), "email": user.email}


@router.put("/profile/details", response_model=Profile)
def save_complete_profile(body: CompleteProfile, user: CandidateActor, db: Db):
    for label, value in (("Qualification", body.qualification), ("Skills", body.skills)):
        if not value.strip():
            raise HTTPException(422, f"{label} is required")
    if not 7 <= len(re.sub(r"\D", "", body.phone)) <= 15:
        raise HTTPException(422, "Enter a phone number with 7 to 15 digits")
    skills = [skill.strip() for skill in body.skills.split(",") if skill.strip()]
    if not skills or len({skill.casefold() for skill in skills}) != len(skills):
        raise HTTPException(422, "Enter at least one skill and remove duplicates")
    return update_profile(body.model_copy(update={"skills": ", ".join(skills)}), user, db)


@router.post("/email", response_model=Message, status_code=202)
def request_email_change(body: EmailBody, user: CandidateActor, db: Db, request: Request, tasks: BackgroundTasks):
    settings = request.app.state.settings
    if not mail_ready(settings):
        raise HTTPException(503, "Email verification is unavailable")
    email = body.email.casefold()
    if len(email) > 254:
        raise HTTPException(422, "Email is too long")
    if not throttle(db, f"candidate-change:{user.id}", 3) or not throttle(db, f"candidate-change-address:{email}", 3):
        return JSONResponse({"detail": "Too many email change requests"}, status_code=429, headers={"Retry-After": "900"})
    result = {"message": "If the new address is available, a verification link will be requested."}
    db.execute(select(t.users.c.id).where(t.users.c.id == user.id).with_for_update()).scalar_one()
    if db.scalar(select(t.users.c.id).where(t.users.c.email == email)):
        return result
    token = token_urlsafe(32)
    changes = t.candidate_email_changes
    db.execute(delete(changes).where(changes.c.userId == user.id))
    db.execute(insert(changes).values(userId=user.id, email=email, digest=digest(token), expiresAt=now() + reset_lifetime))
    tasks.add_task(send_message, settings, email, "Verify your new HireFlow email", f"Open {settings.public_url}/candidate/profile#email-token={token} to verify your new address. This link expires in 45 minutes.")
    return result


@router.post("/email/confirm", response_model=Profile)
def confirm_email_change(body: EmailProof, user: CandidateActor, db: Db):
    db.execute(select(t.users.c.id).where(t.users.c.id == user.id).with_for_update()).scalar_one()
    changes = t.candidate_email_changes
    email = db.scalar(delete(changes).where(changes.c.userId == user.id, changes.c.digest == digest(body.token),
                                           changes.c.expiresAt > now()).returning(changes.c.email))
    if not email:
        raise HTTPException(400, "This email verification link is invalid or expired")
    row = data(candidate_profile(db, user.id, lock=True))
    db.execute(update(t.users).where(t.users.c.id == user.id).values(email=email))
    db.execute(delete(t.reset_tokens).where(t.reset_tokens.c.userId == user.id))
    return store(db, t.candidates, {**without_metadata(row), "email": email}, row["id"])


@router.post("/resume", response_model=Resume, status_code=201, openapi_extra={"requestBody": {"required": True, "content": {
    media: {"schema": {"type": "string", "format": "binary"}} for media in (PDF, DOCX)
}}})
async def upload_resume(request: Request, user: CandidateActor, db: Db, filename: Annotated[str, Query(min_length=1, max_length=180)]):
    media, content = await read_resume(request, filename)
    parsing = await run_in_threadpool(parse_resume, content, media)
    candidate = candidate_profile(db, user.id, lock=True)
    current = current_resume(db, candidate["id"])
    if current:
        retire_resume(db, current["id"])
    document = {"id": new_id(), "fileName": filename, "mimeType": media, "size": len(content), "uploadedAt": now(),
                "parseResult": parsing}
    db.execute(insert(t.candidate_documents).values(**document, candidateId=candidate["id"], content=content))
    return document


@router.get("/resume/options")
def resume_options(request: Request):
    return {"maxBytes": request.app.state.settings.resume_max_bytes}


@router.get("/resume", response_model=Resume | None)
def get_resume(user: CandidateActor, db: Db):
    return current_resume(db, candidate_profile(db, user.id)["id"])


def check_resume_version(document, resume_id):
    if document is None:
        raise HTTPException(404, "Resume not found")
    if resume_id is not None and document["id"] != resume_id:
        raise HTTPException(409, "Your current resume has changed. Refresh the page and try again.")


@router.post("/resume/parse", response_model=ResumeParsing)
def parse_current_resume(user: CandidateActor, db: Db, resume_id: c.Id):
    profile = candidate_profile(db, user.id, lock=True)
    documents = t.candidate_documents
    row = db.execute(select(documents).where(documents.c.candidateId == profile["id"],
                     documents.c.origin == "portal", documents.c.retiredAt.is_(None)).with_for_update()).mappings().one_or_none()
    check_resume_version(row, resume_id)
    result = parse_resume(row["content"], row["mimeType"])
    if row["parseResult"] and row["parseResult"].get("reviewed"):
        result.update(reviewed=row["parseResult"]["reviewed"], reviewedAt=row["parseResult"].get("reviewedAt"))
    db.execute(update(documents).where(documents.c.id == row["id"]).values(parseResult=result))
    return result


@router.put("/resume/extraction", response_model=ResumeParsing)
def review_current_resume(body: ResumeInformation, user: CandidateActor, db: Db, resume_id: c.Id):
    row = current_resume(db, candidate_profile(db, user.id, lock=True)["id"])
    check_resume_version(row, resume_id)
    result = reviewed_parsing(row["parseResult"], body, now())
    db.execute(update(t.candidate_documents).where(t.candidate_documents.c.id == row["id"]).values(parseResult=result))
    return result


@router.get("/resume/download")
def download_resume(user: CandidateActor, db: Db, inline: bool = False, resume_id: c.Id | None = None):
    candidate_id = candidate_profile(db, user.id)["id"]
    document = current_resume(db, candidate_id)
    check_resume_version(document, resume_id)
    return resume_response(db, document["id"], candidate_id, inline=inline)


@router.delete("/resume", status_code=204)
def delete_resume(user: CandidateActor, db: Db, resume_id: c.Id | None = None):
    current = current_resume(db, candidate_profile(db, user.id, lock=True)["id"])
    if resume_id is not None:
        check_resume_version(current, resume_id)
    if current:
        retire_resume(db, current["id"])
    return Response(status_code=204)


def application_query(candidate_id):
    applications = t.applications
    return select(applications, t.jobs.c.name.label("jobTitle"), t.candidate_documents.c.fileName.label("resumeName")).join(
        t.jobs, t.jobs.c.id == applications.c.jobId,
    ).outerjoin(t.candidate_documents, t.candidate_documents.c.id == applications.c.resumeId).where(applications.c.candidateId == candidate_id)


def owned_application(row_id, user, db):
    statement = application_query(candidate_profile(db, user.id)["id"]).where(t.applications.c.id == row_id)
    row = db.execute(statement).mappings().one_or_none()
    if not row:
        raise HTTPException(404, "Application not found")
    result = data(row)
    result["canWithdraw"] = can_withdraw(db, result)
    return result


def can_withdraw(db, row):
    return (row["stage"] in ("Applied", "Screening")
            and not db.scalar(select(t.screening_attempts.c.id).where(t.screening_attempts.c.applicationId == row["id"]))
            and not db.scalar(select(t.interviews.c.id).where(t.interviews.c.applicationId == row["id"])))


@router.post("/applications", response_model=Application, status_code=201)
def submit_application(body: SubmitApplication, user: CandidateActor, db: Db):
    job = required(db, t.jobs, body.jobId, lock=True)
    if not db.scalar(select(t.jobs.c.id).where(t.jobs.c.id == body.jobId, *published_jobs())):
        raise HTTPException(409, "This job is no longer accepting public applications")
    candidate = candidate_profile(db, user.id, lock=True)
    resume = current_resume(db, candidate["id"])
    if not resume or resume["id"] != body.resumeId:
        raise HTTPException(422, "Choose your current resume before applying")
    if db.scalar(select(t.applications.c.id).where(t.applications.c.jobId == job["id"], t.applications.c.candidateId == candidate["id"])):
        raise HTTPException(409, "You have already applied for this job")
    application = add_application(db, user, job, candidate, resume_id=resume["id"], cover_letter=body.coverLetter)
    queue_candidate_mail(db, user.id, "HireFlow application received", f"We received your application for {job['name']}.",
                         f"/candidate/applications/{application['id']}")
    return {**application, "jobTitle": job["name"], "resumeName": resume["fileName"]}


@router.get("/applications", response_model=Page[Application])
def get_applications(user: CandidateActor, db: Db, stage: c.Stage | None = None, page: PageNumber = 1,
                     limit: PageSize = 25, q: Annotated[str, Query(max_length=200)] = ""):
    query = application_query(candidate_profile(db, user.id)["id"])
    if stage:
        query = query.where(t.applications.c.stage == stage)
    if q.strip():
        query = query.where(func.lower(t.jobs.c.name).contains(q.strip().lower(), autoescape=True))
    return paged(db, query, (t.applications.c.createdAt.desc(), t.applications.c.id), page, limit)


@router.get("/applications/{row_id}", response_model=Application)
def get_application(row_id: c.Id, user: CandidateActor, db: Db):
    return owned_application(row_id, user, db)


@router.post("/applications/{row_id}/withdraw", response_model=Application)
def withdraw_application(row_id: c.Id, user: CandidateActor, db: Db):
    owned = owned_application(row_id, user, db)
    job = required(db, t.jobs, owned["jobId"], lock=True)
    row = data(required(db, t.applications, row_id, lock=True))
    if row["stage"] == "Withdrawn":
        return owned_application(row_id, user, db)
    if not can_withdraw(db, row):
        raise HTTPException(409, "Contact the hiring team to withdraw this application")
    set_application_stage(db, user, job, row, "Withdrawn")
    return owned_application(row_id, user, db)


@router.get("/applications/{row_id}/history", response_model=Page[StageEvent])
def get_history(row_id: c.Id, user: CandidateActor, db: Db, page: PageNumber = 1, limit: PageSize = 25):
    owned_application(row_id, user, db)
    events = t.stage_events
    query = select(events.c.stage, events.c.createdAt).where(events.c.applicationId == row_id)

    def stage_event(row):
        stamp = row["createdAt"]
        return {"stage": row["stage"], "createdAt": stamp if stamp.tzinfo else stamp.replace(tzinfo=UTC)}

    return paged(db, query, (events.c.createdAt, events.c.id), page, limit, serialize=stage_event)


@router.get("/applications/{row_id}/resume")
def submitted_resume(row_id: c.Id, user: CandidateActor, db: Db, inline: bool = False):
    row = owned_application(row_id, user, db)
    return resume_response(db, row["resumeId"], row["candidateId"], inline=inline)


def interview_query(candidate_id):
    return select(t.interviews, t.jobs.c.name.label("jobTitle"), t.users.c.name.label("interviewerName")).join(
        t.applications, t.applications.c.id == t.interviews.c.applicationId,
    ).join(t.jobs, t.jobs.c.id == t.applications.c.jobId).outerjoin(
        t.users, t.users.c.id == t.interviews.c.interviewerId,
    ).where(t.applications.c.candidateId == candidate_id)


def upcoming_interviews(at):
    return (t.interviews.c.endsAt > at) & t.interviews.c.status.in_(("Scheduled", "Rescheduled", "In Progress"))


@router.get("/interviews", response_model=Page[Interview])
def get_interviews(user: CandidateActor, db: Db, application: c.Id | None = None, page: PageNumber = 1, limit: PageSize = 25):
    query = interview_query(candidate_profile(db, user.id)["id"])
    if application:
        query = query.where(t.interviews.c.applicationId == application)
    upcoming = upcoming_interviews(now())
    starts = t.interviews.c.startsAt
    order = (case((upcoming, 0), else_=1), case((upcoming, starts)).asc(),
             case((~upcoming, starts)).desc(), t.interviews.c.id)
    return paged(db, query, order, page, limit)


@router.post("/interviews/{row_id}/{action}", status_code=204)
def change_candidate_interview(row_id: c.Id, action: Literal["cancel", "request-reschedule"], user: CandidateActor, db: Db):
    profile = candidate_profile(db, user.id)
    owned = interview_query(profile["id"]).where(t.interviews.c.id == row_id)
    if not db.execute(owned).first():
        raise HTTPException(404, "Interview not found")
    interview = data(required(db, t.interviews, row_id, lock=True))
    application = required(db, t.applications, interview["applicationId"], lock=True)
    if application["candidateId"] != profile["id"]:
        raise HTTPException(404, "Interview not found")
    if application["stage"] in ("Hired", "Rejected", "Withdrawn"):
        raise HTTPException(409, "Contact the hiring team regarding this closed application")
    if (not interview.get("allowCandidateChanges") or interview["status"] not in ("Scheduled", "Rescheduled")
            or interview["startsAt"] <= now()):
        raise HTTPException(409, "Contact the hiring team to change this interview")
    values = without_metadata(interview)
    if action == "cancel":
        values = c.Interview.model_validate({key: value for key, value in values.items()
                                             if key in c.Interview.model_fields}).model_dump(mode="json")
        values["status"] = "Cancelled"
        interview_rules(db, user, values, interview)
        store(db, t.interviews, values, row_id)
    elif not interview.get("candidateRescheduleRequested"):
        job = required(db, t.jobs, application["jobId"])
        recipients = (job["managerId"], job["recruiterId"])
        if not any(recipients):
            recipients = db.scalars(select(t.users.c.id).where(t.users.c.role.in_(ADMIN))).all()
        notify(db, recipients, f"Candidate requested a new interview time for {job['name']}"[:300],
               f"/ats/interviews?record={row_id}", user.id)
        store(db, t.interviews, {**values, "candidateRescheduleRequested": True}, row_id)


@router.get("/notifications", response_model=Notices)
def get_notifications(user: CandidateActor, db: Db, unread: bool = False, page: PageNumber = 1):
    return list_notices(db, user.id, unread, page)


@router.post("/notifications/read-all", status_code=204)
def read_all_notifications(user: CandidateActor, db: Db):
    mark_notices(db, user.id)
    return Response(status_code=204)


@router.post("/notifications/{row_id}/read", status_code=204)
def read_notification(row_id: c.Id, user: CandidateActor, db: Db):
    mark_notices(db, user.id, row_id)
    return Response(status_code=204)


@router.get("/dashboard", response_model=Dashboard)
def dashboard(user: CandidateActor, db: Db):
    profile = data(candidate_profile(db, user.id))
    a = t.applications
    counts = dict(db.execute(select(a.c.stage, func.count()).where(a.c.candidateId == profile["id"]).group_by(a.c.stage)).all())
    offers = db.scalar(select(func.count(func.distinct(t.stage_events.c.applicationId))).join(
        a, a.c.id == t.stage_events.c.applicationId,
    ).where(a.c.candidateId == profile["id"], t.stage_events.c.stage == "Offer"))
    interviews = interview_query(profile["id"]).where(upcoming_interviews(now()))
    upcoming = db.scalar(select(func.count()).select_from(interviews.subquery()))
    recent = paged(db, application_query(profile["id"]), (a.c.createdAt.desc(), a.c.id), 1, 5)["items"]
    complete = profile_completion(profile)
    applied = db.scalars(select(a.c.jobId).where(a.c.candidateId == profile["id"]).distinct()).all()
    return {"applications": sum(counts.values()), "appliedJobIds": applied, "underReview": sum(counts.get(stage, 0) for stage in ("Applied", "Screening", "Interview")),
            "upcomingInterviews": upcoming, "offers": offers, "recent": recent, "jobs": browse_jobs(db, limit=4)["items"],
            "profileCompletion": complete, "notifications": list_notices(db, user.id, True, 1)}
