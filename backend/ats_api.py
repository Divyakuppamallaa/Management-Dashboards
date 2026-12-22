from collections import Counter
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response
from sqlalchemy import String, and_, cast, delete, func, insert, or_, select, update

from . import contracts as c
from . import schema as t
from .auth import ADMIN, ATS_READ, ATS_WRITE, INTERVIEW_READ, CANDIDATE, Actor, now, require
from .careers import PublicJob, eligible_jobs
from .crm_api import get_or_create
from .db import Db
from .management_dashboard import management_dashboard
from .recruitment_analytics import recruitment_analytics
from .records import Resource, Sort, checked, data, new_id, page, required, resource_router, rows, store


router = APIRouter(prefix="/api/ats", tags=["ATS"])


def manager_jobs(user):
    return select(t.jobs.c.id).where(t.jobs.c.managerId == user.id)


def manager_apps(user):
    return select(t.applications.c.id).where(t.applications.c.jobId.in_(manager_jobs(user)))


def ats_scope(table, user):
    if user.role == "INTERVIEWER":
        if table is t.interviews:
            return (table.c.interviewerId == user.id,)
        raise HTTPException(403, "Access denied")
    if user.role != "HIRING_MANAGER":
        return ()
    if table is t.jobs:
        return (table.c.managerId == user.id,)
    if table in (t.applications, t.referrals):
        return (table.c.jobId.in_(manager_jobs(user)),)
    if table is t.interviews:
        assigned = select(t.screening_attempts.c.applicationId).where(
            t.screening_attempts.c.interviewerId == user.id,
        )
        return (or_(table.c.applicationId.in_(manager_apps(user)),
                    (table.c.interviewerId == user.id) & table.c.applicationId.in_(assigned)),)
    if table is t.candidates:
        return (table.c.id.in_(select(t.applications.c.candidateId).where(t.applications.c.jobId.in_(manager_jobs(user)))),)
    raise AssertionError("Missing hiring manager scope")


def user_with_role(db, user_id, roles, *, lock=False):
    query = select(t.users).where(t.users.c.id == user_id)
    row = db.execute(query.with_for_update() if lock else query).mappings().one_or_none()
    if not row or not row["active"] or row["role"] not in roles:
        raise HTTPException(422, "Choose an active user with an appropriate role")
    return row


def job_rules(db, user, values, old):
    checked(db, t.companies, values["companyId"], "company")
    if old and old["companyId"] != values["companyId"]:
        raise HTTPException(409, "The company is fixed once assigned")
    for key, roles in (("managerId", ADMIN | {"HIRING_MANAGER"}), ("recruiterId", ATS_WRITE)):
        if values.get(key) and (not old or values[key] != old[key]):
            user_with_role(db, values[key], roles)
    if user.role == "RECRUITER" and not old and not values.get("recruiterId"):
        values["recruiterId"] = user.id
    if old and values["openings"] < hired_count(db, old["id"]):
        raise HTTPException(409, "Openings cannot be below the number already filled")
    if values.get("experienceMin") is not None and values.get("experienceMax") is not None:
        if float(values["experienceMin"]) > float(values["experienceMax"]):
            raise HTTPException(422, "Maximum experience must be at least the minimum")
    if values["status"] != "Active" or values.get("internalOnly"):
        values["publishedAt"] = None


def candidate_rules(db, user, values, old):
    if old and old.get("userId") and values.get("email", "") != old.get("email"):
        raise HTTPException(409, "The linked candidate must verify their own email change")
    if values.get("email"):
        query = select(t.candidates.c.id).where(t.candidates.c.emailKey == values["email"].casefold())
        if old:
            query = query.where(t.candidates.c.id != old["id"])
        if db.scalar(query):
            raise HTTPException(409, "A candidate with this email already exists")
    if values["contactId"] != (old or {}).get("contactId"):
        require(user, ADMIN)
    if values["contactId"]:
        checked(db, t.contacts, values["contactId"], "CRM contact")
    if old and old["name"] != values["name"]:
        db.execute(update(t.applications).where(t.applications.c.candidateId == old["id"]).values(
            name=values["name"], searchText=values["name"].casefold(),
        ))


def without_metadata(row):
    return {key: value for key, value in row.items() if key not in {"id", "createdAt", "updatedAt"}}


def notice_category(path):
    return {
        "/ats/applications": "application",
        "/ats/interviews": "interview",
        "/ats/assignments": "interview",
        "/ats/referrals": "referral",
        "/ats/jobs": "job",
    }.get(path.partition("?")[0], "system")


def notify(db, recipients, message, path, actor_id):
    candidates = set(recipients) - {None, actor_id}
    if not candidates:
        return
    category = notice_category(path)
    enabled = db.execute(select(t.users.c.id, t.users.c.role, t.users.c.atsPreferences).where(
        t.users.c.id.in_(candidates), t.users.c.active.is_(True), t.users.c.notify.is_(True),
    )).all()
    interview_category = "interviewAssignment" if path.partition("?")[0] == "/ats/assignments" else "interviewSchedule"
    notices = []
    for user_id, role, preferences in enabled:
        in_app = preferences.get("inApp", {})
        enabled_for_category = in_app.get(category, True)
        if role == "INTERVIEWER" and category == "interview":
            enabled_for_category = in_app.get(interview_category, enabled_for_category)
        if enabled_for_category:
            notices.append({"id": new_id(), "recipientId": user_id, "message": message, "path": path, "read": False})
    if notices:
        db.execute(insert(t.notifications), notices)


def hiring_activity(db, job, application, label, owner):
    payload = c.Activity(name=f"{label} for {job['name']}"[:200], companyId=job["companyId"], kind="Recruitment", status="Done", owner=owner)
    store(db, t.activities, {
        **payload.model_dump(mode="json"), "applicationId": application["id"], "completedAt": now().isoformat(),
    })


def stage_event(db, user, job, application):
    db.execute(insert(t.stage_events).values(
        id=new_id(), applicationId=application["id"], stage=application["stage"], actorId=user.id, createdAt=now(),
    ))
    recipients = (job["managerId"], job["recruiterId"])
    if user.role in CANDIDATE and not any(recipients):
        recipients = db.execute(select(t.users.c.id).where(t.users.c.role.in_(ADMIN))).scalars().all()
    notify(db, recipients,
           f"Application moved to {application['stage']} for {job['name']}"[:300],
           f"/ats/applications?application={application['id']}", user.id)
    hiring_activity(db, job, application, f"Application moved to {application['stage']}", user.name)
    from .candidate_profiles import candidate_notice

    owner_id = db.scalar(select(t.candidates.c.userId).where(t.candidates.c.id == application["candidateId"]))
    candidate_notice(db, owner_id, f"{job['name']}: application status is {application['stage']}.",
                     f"/candidate/applications/{application['id']}")


def add_application(db, user, job, candidate, notes=None, *, resume_id=None, cover_letter=None, source=None):
    if job["status"] != "Active":
        raise HTTPException(409, "Activate the job before adding applications")
    values = {
        "jobId": job["id"], "candidateId": candidate["id"], "name": candidate["name"],
        "notes": notes, "stage": "Applied", "furthestStage": "Applied",
    }
    if source:
        values["source"] = source
    if resume_id:
        values.update(resumeId=resume_id, source="Candidate Portal", coverLetter=cover_letter, consentAt=now().isoformat())
    row = store(db, t.applications, values)
    stage_event(db, user, job, row)
    return row


def hired_count(db, job_id):
    return db.scalar(select(func.count()).select_from(t.applications).where(
        t.applications.c.jobId == job_id, t.applications.c.stage == "Hired",
    ))


@router.get("/applications")
def applications(
    user: Actor, db: Db, q: Annotated[str, Query(max_length=200)] = "",
    status: c.Stage | None = None, job_id: c.Id | None = None, sort: Sort = "newest",
    source: Annotated[str | None, Query(max_length=300)] = None,
    candidate_id: c.Id | None = None,
    page_number: Annotated[int, Query(alias="page", ge=1, le=1_000_000)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
):
    require(user, ATS_READ)
    filters = ats_scope(t.applications, user)
    if job_id:
        filters += (t.applications.c.jobId == job_id,)
    if candidate_id:
        filters += (t.applications.c.candidateId == candidate_id,)
    if source:
        application_source = func.coalesce(func.nullif(t.applications.c.details["source"].as_string(), ""), "ATS")
        filters += (application_source == source,)
    return page(db, t.applications, filters, q=q, status=status, sort=sort, page_number=page_number, limit=limit)


@router.post("/applications", response_model=c.ApplicationView, status_code=201)
def create_application(payload: c.ApplicationCreate, user: Actor, db: Db):
    require(user, ATS_WRITE)
    job = required(db, t.jobs, payload.jobId, lock=True)
    candidate = checked(db, t.candidates, payload.candidateId, "candidate")
    return add_application(db, user, job, candidate, payload.notes)


@router.get("/applications/{row_id}", response_model=c.ApplicationView)
def get_application(row_id: c.Id, user: Actor, db: Db):
    require(user, ATS_READ)
    return data(required(db, t.applications, row_id, filters=ats_scope(t.applications, user)))


@router.get("/applications/{row_id}/resume")
def application_resume(row_id: c.Id, user: Actor, db: Db, inline: bool = False):
    from .candidate_documents import resume_response

    application = get_application(row_id, user, db)
    return resume_response(db, application["resumeId"], application["candidateId"], inline=inline)


@router.put("/applications/{row_id}", response_model=c.ApplicationView)
def update_application(row_id: c.Id, body: c.ApplicationNotes, user: Actor, db: Db):
    require(user, ATS_WRITE)
    record = data(required(db, t.applications, row_id, lock=True))
    return store(db, t.applications, {**without_metadata(record), **body.model_dump()}, row_id)


@router.get("/applications/{row_id}/history")
def history(row_id: c.Id, user: Actor, db: Db):
    get_application(row_id, user, db)
    return db.execute(select(t.stage_events.c.stage, t.stage_events.c.createdAt, t.users.c.name.label("actor"))
                      .join(t.users, t.users.c.id == t.stage_events.c.actorId)
                      .where(t.stage_events.c.applicationId == row_id)
                      .order_by(t.stage_events.c.createdAt, t.stage_events.c.id)).mappings().all()


@router.put("/applications/{row_id}/stage", response_model=c.ApplicationView)
def move_application(row_id: c.Id, payload: c.ApplicationMove, user: Actor, db: Db):
    require(user, ATS_WRITE)
    application = required(db, t.applications, row_id)
    job = required(db, t.jobs, application["jobId"], lock=True)
    record = data(required(db, t.applications, row_id, lock=True))
    return set_application_stage(db, user, job, record, payload.stage)


def set_application_stage(db, user, job, record, stage):
    if record["stage"] == stage:
        return record
    if record["stage"] == "Withdrawn":
        raise HTTPException(409, "A withdrawn application cannot be advanced")
    if stage != "Withdrawn" and job["status"] != "Active":
        raise HTTPException(409, "Activate the job before moving applications")
    if stage == "Hired" and hired_count(db, job["id"]) >= job["openings"]:
        raise HTTPException(409, "All openings are already filled")
    furthest = record["furthestStage"]
    if stage in c.stage_order and c.stage_order.index(stage) > c.stage_order.index(furthest):
        furthest = stage
    result = store(db, t.applications, {
        **without_metadata(record), "stage": stage, "furthestStage": furthest,
    }, record["id"])
    stage_event(db, user, job, result)
    return result


@router.delete("/applications/{row_id}", status_code=204)
def delete_application(row_id: c.Id, request: Request, user: Actor, db: Db):
    require(user, ATS_WRITE)
    row = required(db, t.applications, row_id)
    required(db, t.jobs, row["jobId"], lock=True)
    current = required(db, t.applications, row_id, lock=True)
    if current["stage"] == "Hired":
        raise HTTPException(409, "Move a hired application before deleting it")
    settings = request.app.state.settings
    if settings.exam_recordings_dir or settings.exam_recordings_bucket:
        attempt = db.scalar(select(t.screening_attempts.c.content).where(t.screening_attempts.c.applicationId == row_id))
        if attempt and any(attempt.get("recordings", {}).values()):
            raise HTTPException(409, "Download and confirm deletion of the exam recordings before deleting the application")
    db.execute(delete(t.applications).where(t.applications.c.id == row_id))
    return Response(status_code=204)


def interview_rules(db, user, values, old):
    if old and old["applicationId"] != values["applicationId"]:
        raise HTTPException(409, "An interview belongs to its original application")
    app = required(db, t.applications, values["applicationId"], lock=True)
    if app["stage"] == "Withdrawn":
        raise HTTPException(409, "A withdrawn application cannot be scheduled")
    job = checked(db, t.jobs, app["jobId"], "job")
    start = datetime.fromisoformat(values["startsAt"]).astimezone(UTC)
    end = datetime.fromisoformat(values["endsAt"]).astimezone(UTC)
    if end <= start:
        raise HTTPException(422, "The interview must end after it starts")
    if values["status"] in ("Scheduled", "Rescheduled"):
        checked_schedule = (
            not old or old["status"] != values["status"] or
            start != old["startsAt"] or end != old["endsAt"] or values["interviewerId"] != old["interviewerId"]
        )
        if checked_schedule:
            if start <= now():
                raise HTTPException(422, "Choose a future start time")
            user_with_role(db, values["interviewerId"], INTERVIEW_READ, lock=True)
            query = select(t.interviews.c.id).where(
                t.interviews.c.status.in_(("Scheduled", "Rescheduled", "In Progress")), t.interviews.c.startsAt < end, t.interviews.c.endsAt > start,
                or_(t.interviews.c.interviewerId == values["interviewerId"], t.interviews.c.applicationId == app["id"]),
            )
            if old:
                query = query.where(t.interviews.c.id != old["id"])
            if db.execute(query.limit(1)).first():
                raise HTTPException(409, "The interviewer or application has a conflicting interview")
    elif not old:
        raise HTTPException(422, "New interviews must be scheduled")
    values.update(name=f"Interview · {app['name']}"[:200], startsAt=start, endsAt=end)
    if old and old.get("evaluation"):
        values["evaluation"] = old["evaluation"]
        values["evaluationHistory"] = old.get("evaluationHistory", [])
        if old.get("submittedEvaluation"):
            values["submittedEvaluation"] = old["submittedEvaluation"]
    values["candidateRescheduleRequested"] = False
    if (old and old.get("candidateRescheduleRequested") and values["status"] in ("Scheduled", "Rescheduled")
            and start == old["startsAt"] and end == old["endsAt"]):
        values["candidateRescheduleRequested"] = True
    changed = not old or any(values.get(key) != old.get(key) for key in (
        "status", "startsAt", "endsAt", "interviewerId", "mode", "location", "candidateInstructions", "interviewType",
    ))
    if changed:
        event = "scheduled" if not old else {"Scheduled": "rescheduled", "Cancelled": "cancelled", "Completed": "completed", "In Progress": "started", "Rescheduled": "rescheduled"}[values["status"]]
        message = f"Interview {event} for {job['name']}"[:300]
        recipients = {values["interviewerId"], job["recruiterId"], job["managerId"]}
        notify(db, recipients, message, f"/ats/interviews?record={(old or values)['id']}", user.id)
        if old and old["interviewerId"] not in recipients:
            notify(db, (old["interviewerId"],), message, "/ats/interviews", user.id)
        hiring_activity(db, job, app, f"Interview {event}", user.name)
        from .candidate_profiles import candidate_notice
        from .outbound_mail import queue_candidate_mail

        candidate_user = db.scalar(select(t.candidates.c.userId).where(t.candidates.c.id == app["candidateId"]))
        if candidate_user:
            message = f"Your interview for {job['name']} was {event}."
            path = f"/candidate/interviews?application={app['id']}"
            candidate_notice(db, candidate_user, message, path)
            queue_candidate_mail(db, candidate_user, "HireFlow interview update", message, path)


@router.post("/interviews/{row_id}/feedback")
def interview_feedback(row_id: c.Id, body: dict[str, c.Long], user: Actor, db: Db):
    require(user, INTERVIEW_READ)
    row = required(db, t.interviews, row_id, lock=True, filters=ats_scope(t.interviews, user))
    if user.role not in ATS_WRITE and row["interviewerId"] != user.id:
        raise HTTPException(403, "Only the assigned interviewer may submit feedback")
    if user.role == "INTERVIEWER" and row["status"] != "Completed":
        raise HTTPException(409, "Complete the interview before saving feedback")
    feedback = body.get("feedback", "").strip()
    if not feedback or row["status"] == "Cancelled":
        raise HTTPException(422, "Enter feedback for a scheduled or completed interview")
    record = data(row)
    return store(db, t.interviews, {**without_metadata(record), "feedback": feedback, "status": "Completed"}, row_id)


def personal_interview_query(user):
    return (select(t.interviews, t.jobs.c.name.label("jobTitle"), t.candidates.c.name.label("candidateName"),
                   t.users.c.name.label("interviewerName"))
            .join(t.applications, t.applications.c.id == t.interviews.c.applicationId)
            .join(t.jobs, t.jobs.c.id == t.applications.c.jobId)
            .join(t.candidates, t.candidates.c.id == t.applications.c.candidateId)
            .join(t.users, t.users.c.id == t.interviews.c.interviewerId)
            .where(t.interviews.c.interviewerId == user.id))


def personal_interview(row):
    record = data(row)
    return {key: record.get(key) for key in (
        "id", "candidateName", "jobTitle", "interviewerName", "startsAt", "endsAt", "mode", "status",
        "location", "candidateInstructions", "notes", "interviewType", "feedback", "evaluation",
    )}


@router.get("/interviewer/interviews")
def list_personal_interviews(user: Actor, db: Db, q: Annotated[str, Query(max_length=200)] = "",
                             status: Annotated[str, Query(max_length=40)] = "", sort: Sort = "newest",
                             start: date | None = None, end: date | None = None,
                             page_number: Annotated[int, Query(alias="page", ge=1, le=1_000_000)] = 1):
    require(user, {"INTERVIEWER"})
    interviews = t.interviews
    query = personal_interview_query(user)
    if (start or end) and (not start or not end or end < start or (end - start).days > 31 or end == date.max):
        raise HTTPException(422, "Choose a valid calendar range of at most 32 days")
    if start and end:
        zone = ZoneInfo(user.timezone)
        lower = datetime.combine(start, time.min, zone).astimezone(UTC)
        upper = datetime.combine(end + timedelta(days=1), time.min, zone).astimezone(UTC)
        query = query.where(interviews.c.startsAt >= lower, interviews.c.startsAt < upper)
    if q.strip():
        search = q.strip().casefold()
        identity = func.replace(func.lower(cast(interviews.c.id, String)), "-", "")
        filters = [func.lower(column).contains(search, autoescape=True)
                   for column in (t.candidates.c.name, t.jobs.c.name)]
        if search.replace("-", ""):
            filters.append(identity.contains(search.replace("-", ""), autoescape=True))
        query = query.where(or_(*filters))
    if status:
        query = query.where(interviews.c.status == status)
    order = {"newest": interviews.c.startsAt.desc(), "oldest": interviews.c.startsAt,
             "name": func.lower(t.candidates.c.name), "-name": func.lower(t.candidates.c.name).desc()}[sort]
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    page_number = min(page_number, max(1, (total + 5) // 6))
    result = db.execute(query.order_by(order, interviews.c.id).offset((page_number - 1) * 6).limit(6)).mappings()
    return {"items": [personal_interview(row) for row in result], "total": total, "pageSize": 6, "page": page_number}


@router.get("/interviewer/interviews/summary")
def personal_interview_summary(user: Actor, db: Db):
    require(user, {"INTERVIEWER"})
    interviews = t.interviews
    zone = ZoneInfo(user.timezone)
    stamp = now()
    local_day = stamp.astimezone(zone).date()
    monday = local_day - timedelta(days=local_day.weekday())
    start = datetime.combine(monday, time.min, zone).astimezone(UTC)
    end = datetime.combine(monday + timedelta(days=7), time.min, zone).astimezone(UTC)
    completed = interviews.c.status == "Completed"
    scheduled = interviews.c.status.in_(("Scheduled", "Rescheduled", "In Progress"))
    submitted = func.coalesce(interviews.c.details["evaluation"]["submitted"].as_boolean(), False)
    legacy = func.trim(func.coalesce(interviews.c.details["feedback"].as_string(), "")) != ""
    counts = db.execute(select(
        func.count().filter(scheduled, interviews.c.startsAt >= stamp).label("upcoming"),
        func.count().filter(completed).label("completed"),
        func.count().filter(completed, ~or_(submitted, legacy)).label("pendingFeedback"),
        func.count().filter(interviews.c.status != "Cancelled",
                            and_(interviews.c.startsAt >= start, interviews.c.startsAt < end)).label("thisWeek"),
    ).where(interviews.c.interviewerId == user.id)).mappings().one()
    return dict(counts)


@router.get("/interviewer/interviews/{row_id}")
def get_personal_interview(row_id: c.Id, user: Actor, db: Db):
    require(user, {"INTERVIEWER"})
    row = db.execute(personal_interview_query(user).where(t.interviews.c.id == row_id)).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "Interview not found")
    return personal_interview(row)


@router.post("/interviewer/interviews/{row_id}/complete")
def complete_personal_interview(row_id: c.Id, user: Actor, db: Db):
    require(user, {"INTERVIEWER"})
    record = data(required(db, t.interviews, row_id, lock=True, filters=ats_scope(t.interviews, user)))
    if record["status"] == "Cancelled":
        raise HTTPException(409, "A cancelled interview cannot be completed")
    if record["status"] != "Completed":
        fields = {key: record[key] for key in c.Interview.model_fields if key in record}
        values = c.Interview.model_validate(fields).model_dump(mode="json")
        values["status"] = "Completed"
        interview_rules(db, user, values, record)
        store(db, t.interviews, values, row_id)
    return get_personal_interview(row_id, user, db)


Rating = Literal["Strong Hire", "Hire", "Hold", "Reject"]


class InterviewEvaluation(c.Input):
    technical: Rating | None = None
    communication: Rating | None = None
    problemSolving: Rating | None = None
    practical: Rating | None = None
    roleSkills: Rating | None = None
    overall: Rating | None = None
    comments: c.Long | None = None
    submitted: bool


@router.put("/interviewer/interviews/{row_id}/evaluation")
def save_personal_evaluation(row_id: c.Id, body: InterviewEvaluation, user: Actor, db: Db):
    require(user, {"INTERVIEWER"})
    record = data(required(db, t.interviews, row_id, lock=True, filters=ats_scope(t.interviews, user)))
    if record["status"] != "Completed":
        raise HTTPException(409, "Complete the interview before saving feedback")

    values = body.model_dump()

    if body.submitted and any(
        values[field] is None
        for field in (
            "technical",
            "communication",
            "problemSolving",
            "practical",
            "roleSkills",
            "overall",
        )
    ):
        raise HTTPException(
            422,
            "Select a rating for each skill before submitting feedback",
        )

    if (record.get("feedback") or "").strip():
        raise HTTPException(
            409,
            "Submitted feedback is final and cannot be changed",
        )

    previous = record.get("evaluation")
    if previous and previous.get("submitted"):
        if any(previous.get(key) != value for key, value in values.items()):
            raise HTTPException(
                409,
                "Submitted evaluation is final and cannot be changed",
            )
        return get_personal_interview(row_id, user, db)

    if not previous or any(previous.get(key) != value for key, value in values.items()):
        timestamp = now().isoformat()
        evaluation = {**values, "savedAt": timestamp}
        history = [*record.get("evaluationHistory", []), {**evaluation, "actor": user.id}]
        update_fields = {**without_metadata(record), "evaluationHistory": history, "evaluation": evaluation}
        if body.submitted:
            update_fields["submittedEvaluation"] = evaluation
        store(db, t.interviews, update_fields, row_id)

    return get_personal_interview(row_id, user, db)
def referral_rules(db, user, values, old):
    if old and (old["jobId"] != values["jobId"] or old["email"].casefold() != values["email"].casefold()):
        raise HTTPException(409, "The job and referred email are fixed after submission")
    if not old and values["status"] != "Submitted":
        raise HTTPException(422, "New referrals start as Submitted")
    if old and old["status"] == "Accepted" and values["status"] != "Accepted":
        raise HTTPException(409, "Accepted referrals are linked to an application")
    job = required(db, t.jobs, values["jobId"], lock=True)
    values["referrerId"] = old["referrerId"] if old else user.id
    if values["status"] == "Accepted" and (not old or not old["candidateId"]):
        candidate = get_or_create(db, t.candidates, [t.candidates.c.emailKey == values["email"].casefold()], c.Candidate, {
            "name": values["name"], "email": values["email"],
        })
        values["candidateId"] = candidate["id"]
        if not db.execute(select(t.applications.c.id).where(
            t.applications.c.jobId == job["id"], t.applications.c.candidateId == candidate["id"],
        )).first():
            add_application(db, user, job, candidate, values["notes"], source="Referral")
    if not old or old["status"] != values["status"]:
        notify(db, (job["recruiterId"], values["referrerId"]), f"Referral {values['status'].lower()} for {job['name']}"[:300], f"/ats/referrals?record={(old or values)['id']}", user.id)


def protect_linked_candidate(db, row):
    if row["userId"]:
        raise HTTPException(409, "This profile is linked to a candidate portal account")
    for documents in (t.s3_candidate_documents, t.candidate_documents):
        if db.scalar(select(documents.c.id).where(documents.c.candidateId == row["id"]).limit(1)):
            raise HTTPException(409, "This candidate has stored documents and cannot be deleted")


class Publication(c.Input):
    published: bool


@router.put("/jobs/{row_id}/publication")
def job_publication(row_id: c.Id, payload: Publication, user: Actor, db: Db):
    require(user, ATS_WRITE)
    job = required(db, t.jobs, row_id, lock=True)
    if payload.published and not db.scalar(select(t.jobs.c.id).where(t.jobs.c.id == row_id, *eligible_jobs())):
        raise HTTPException(409, "Publish an active public job with open positions and a valid deadline")
    stamp = (job["publishedAt"] or now()) if payload.published else None
    db.execute(update(t.jobs).where(t.jobs.c.id == row_id).values(publishedAt=stamp, updatedAt=now()))
    if bool(stamp) != bool(job["publishedAt"]):
        event = "published" if stamp else "unpublished"
        notify(db, (job["recruiterId"], job["managerId"]), f"Job {event}: {job['name']}"[:300],
               f"/ats/jobs?record={row_id}", user.id)
    return {"publishedAt": stamp}


@router.get("/jobs/{row_id}/public-preview", response_model=PublicJob)
def preview_job(row_id: c.Id, user: Actor, db: Db):
    require(user, ATS_READ)
    return data(required(db, t.jobs, row_id, filters=ats_scope(t.jobs, user)))


for path, table, model, rules, extras in (
    ("candidates", t.candidates, c.Candidate, candidate_rules, {"userId": (c.Id | None, None)}),
    ("jobs", t.jobs, c.Job, job_rules, {"requirementId": (c.Id | None, None), "publishedAt": (datetime | None, None)}),
    ("interviews", t.interviews, c.Interview, interview_rules,
     {"name": (str, ...), "submittedEvaluation": (dict | None, None)}),
    ("referrals", t.referrals, c.Referral, referral_rules, {"candidateId": (c.Id | None, None), "referrerId": (c.Id, ...)}),
):
    router.include_router(resource_router(f"/{path}", Resource(table, model, INTERVIEW_READ if table is t.interviews else ATS_READ, ATS_WRITE, rules,
        before_delete=protect_linked_candidate if table is t.candidates else None, scope=ats_scope, fields=extras),
        include_list=table is not t.candidates))


@router.get("/options")
def options(user: Actor, db: Db):
    require(user, INTERVIEW_READ)
    if user.role == "INTERVIEWER":
        return {"users": [], "jobs": []}
    active_users = db.execute(select(t.users.c.id, t.users.c.name, t.users.c.role).where(
        t.users.c.active.is_(True), t.users.c.role.in_(INTERVIEW_READ),
    ).order_by(t.users.c.name, t.users.c.id)).mappings().all()
    jobs = db.execute(select(t.jobs.c.id, t.jobs.c.name, t.jobs.c.status).where(*ats_scope(t.jobs, user)).order_by(t.jobs.c.name)).mappings().all()
    return {"users": active_users if user.role in ATS_WRITE else [], "jobs": jobs}


@router.get("/reports")
def reports(user: Actor, db: Db):
    require(user, ATS_READ)
    jobs = rows(db, t.jobs, *ats_scope(t.jobs, user))
    applications = rows(db, t.applications, *ats_scope(t.applications, user))
    interviews = rows(db, t.interviews, *ats_scope(t.interviews, user))
    stages = Counter(row["stage"] for row in applications)
    return {
        "activeJobs": sum(job["status"] == "Active" for job in jobs),
        "openings": sum(job["openings"] for job in jobs if job["status"] == "Active"),
        "applications": len(applications), "hired": stages["Hired"],
        "scheduled": sum(row["status"] == "Scheduled" and row["startsAt"] >= now() for row in interviews),
        "stages": [{"name": name, "count": stages[name]} for name in [*c.stage_order, "Rejected"]],
    }


@router.get("/reports/analytics")
def analytics(user: Actor, db: Db, start: date | None = None, end: date | None = None, job_id: c.Id | None = None):
    require(user, ATS_READ)
    return recruitment_analytics(db, user, ats_scope, start, end, job_id)


@router.get("/reports/dashboard")
def dashboard(user: Actor, db: Db, start: date | None = None, end: date | None = None,
              job_id: c.Id | None = None, recruiter_id: c.Id | None = None,
              department: Annotated[str | None, Query(max_length=300)] = None, stage: c.Stage | None = None):
    """Management dashboard metrics, scoped by role through the ATS row scope."""
    require(user, ATS_READ)
    return management_dashboard(db, user, ats_scope, start=start, end=end, job_id=job_id,
                                department=department.strip() if department else None,
                                recruiter_id=recruiter_id, stage=stage)


@router.get("/notifications")
def notifications(user: Actor, db: Db, unread: bool = False, page_number: Annotated[int, Query(alias="page", ge=1)] = 1,
                  limit: Annotated[int, Query(ge=1, le=25)] = 25):
    require(user, INTERVIEW_READ)
    return list_notices(db, user.id, unread, page_number, limit)


def list_notices(db, user_id, unread, page_number, limit=25):
    filters = [t.notifications.c.recipientId == user_id]
    if unread:
        filters.append(t.notifications.c.read.is_(False))
    query = select(t.notifications.c.id, t.notifications.c.message, t.notifications.c.path, t.notifications.c.read, t.notifications.c.createdAt)
    total = db.scalar(select(func.count()).select_from(t.notifications).where(*filters))
    return {
        "items": db.execute(query.where(*filters).order_by(t.notifications.c.createdAt.desc(), t.notifications.c.id)
                            .offset((page_number - 1) * limit).limit(limit)).mappings().all(),
        "total": total,
        "unread": db.scalar(select(func.count()).select_from(t.notifications).where(
            t.notifications.c.recipientId == user_id, t.notifications.c.read.is_(False))),
    }


@router.post("/notifications/read-all", status_code=204)
def read_all(user: Actor, db: Db):
    require(user, INTERVIEW_READ)
    mark_notices(db, user.id)
    return Response(status_code=204)


@router.post("/notifications/{row_id}/read", status_code=204)
def read_notice(row_id: c.Id, user: Actor, db: Db):
    require(user, INTERVIEW_READ)
    mark_notices(db, user.id, row_id)
    return Response(status_code=204)


def mark_notices(db, user_id, row_id=None):
    query = update(t.notifications).where(t.notifications.c.recipientId == user_id)
    if row_id:
        query = query.where(t.notifications.c.id == row_id)
    result = db.execute(query.values(read=True))
    if row_id and not result.rowcount:
        raise HTTPException(404, "Notification not found")
