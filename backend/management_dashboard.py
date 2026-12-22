"""Role-scoped management dashboard metrics for the ATS workspace.

Every figure is computed from database records visible to the requesting user
through the existing ATS row scope. CRM figures are not mixed in here; the
dashboard reads them separately from the CRM report endpoints.
"""

from collections import Counter, defaultdict
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException
from sqlalchemy import func, select

from . import contracts as c
from . import schema as t
from .auth import ADMIN, now

UNSPECIFIED = "Unspecified"
OPEN_INTERVIEW = ("Scheduled", "Rescheduled", "In Progress")
INTERVIEW_STATUSES = ("Scheduled", "Rescheduled", "In Progress", "Completed", "Cancelled")
ORG_WIDE_PERFORMANCE = ADMIN | {"HR_MANAGER"}


def _zone(user):
    try:
        return ZoneInfo(user.timezone)
    except (ZoneInfoNotFoundError, ValueError):
        return UTC


def _aware(stamp):
    if stamp is None:
        return None
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=UTC)


def _ratio(part, whole):
    return round(100 * part / whole, 1) if whole else None


def _buckets(start, end, observed, zone, monthly):
    """Continuous bucket labels, so a trend line shows quiet periods as zero."""
    stamps = [value.astimezone(zone).date() for value in observed]
    first = start or (min(stamps) if stamps else None)
    last = end or max([datetime.now(zone).date(), *stamps])
    if first is None or first > last:
        return []
    labels = []
    if monthly:
        year, month = first.year, first.month
        while (year, month) <= (last.year, last.month) and len(labels) < 240:
            labels.append(f"{year:04d}-{month:02d}")
            year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    else:
        day = first
        while day <= last and len(labels) < 400:
            labels.append(day.isoformat())
            day += timedelta(days=1)
    return labels


def management_dashboard(db, user, scope, *, start: date | None, end: date | None, job_id=None,
                         department: str | None = None, recruiter_id=None, stage: str | None = None):
    if start and end and start > end:
        raise HTTPException(422, "Start date must be on or before end date")
    if end == date.max:
        raise HTTPException(422, "Choose an earlier end date")
    zone = _zone(user)
    lower = datetime.combine(start, time.min, zone).astimezone(UTC) if start else None
    upper = datetime.combine(end + timedelta(days=1), time.min, zone).astimezone(UTC) if end else None

    def in_period(stamp):
        stamp = _aware(stamp)
        return stamp is not None and (lower is None or stamp >= lower) and (upper is None or stamp < upper)

    jobs, users = t.jobs, t.users
    recruiter = users.alias("recruiter")
    job_department = func.coalesce(func.nullif(func.trim(jobs.c.details["department"].as_string()), ""), UNSPECIFIED)
    scoped_jobs = db.execute(
        select(jobs.c.id, jobs.c.name, jobs.c.status, jobs.c.openings, jobs.c.createdAt, jobs.c.recruiterId,
               job_department.label("department"), recruiter.c.name.label("recruiterName"))
        .outerjoin(recruiter, recruiter.c.id == jobs.c.recruiterId)
        .where(*scope(jobs, user)).order_by(jobs.c.name, jobs.c.id)
    ).mappings().all()

    # Filter options come only from jobs the user can already read.
    departments = sorted({row["department"] for row in scoped_jobs})
    recruiters = {}
    for row in scoped_jobs:
        if row["recruiterId"]:
            recruiters[str(row["recruiterId"])] = row["recruiterName"] or "Unknown user"
    own_only = user.role not in ORG_WIDE_PERFORMANCE | {"HIRING_MANAGER"}
    if own_only:
        recruiters = {key: name for key, name in recruiters.items() if key == str(user.id)}
        if recruiter_id and str(recruiter_id) != str(user.id):
            raise HTTPException(403, "Recruiters can only filter by their own assignments")
    if job_id and not any(str(row["id"]) == str(job_id) for row in scoped_jobs):
        raise HTTPException(404, "Job not found")
    if department and department not in departments:
        raise HTTPException(404, "Department not found")
    if recruiter_id and str(recruiter_id) not in recruiters:
        raise HTTPException(404, "Recruiter not found")

    selected_jobs = [row for row in scoped_jobs if (not job_id or str(row["id"]) == str(job_id))
                     and (not department or row["department"] == department)
                     and (not recruiter_id or str(row["recruiterId"]) == str(recruiter_id))]
    job_by_id = {str(row["id"]): row for row in selected_jobs}

    apps = t.applications
    application_rows = []
    if job_by_id:
        query = select(apps.c.id, apps.c.jobId, apps.c.name, apps.c.stage, apps.c.createdAt,
                       apps.c.details["furthestStage"].as_string().label("furthest")).where(
            *scope(apps, user), apps.c.jobId.in_(list(job_by_id)),
        )
        if stage:
            query = query.where(apps.c.stage == stage)
        application_rows = db.execute(query).mappings().all()
    app_by_id = {str(row["id"]): row for row in application_rows}
    cohort = [row for row in application_rows if in_period(row["createdAt"])]

    interviews = t.interviews
    interviewer = users.alias("interviewer")
    interview_rows = []
    if app_by_id:
        interview_rows = db.execute(
            select(interviews.c.id, interviews.c.applicationId, interviews.c.status, interviews.c.startsAt,
                   interviews.c.details["feedback"].as_string().label("feedback"),
                   interviews.c.details["evaluation"]["submitted"].as_boolean().label("submitted"),
                   interviewer.c.name.label("interviewerName"))
            .outerjoin(interviewer, interviewer.c.id == interviews.c.interviewerId)
            .where(*scope(interviews, user), interviews.c.applicationId.in_(list(app_by_id)))
        ).mappings().all()
    period_interviews = [row for row in interview_rows if in_period(row["startsAt"])]
    stamp = now()
    upcoming = sorted((row for row in period_interviews if row["status"] in ("Scheduled", "Rescheduled")
                       and _aware(row["startsAt"]) >= stamp), key=lambda row: _aware(row["startsAt"]))
    interview_status = Counter(row["status"] for row in period_interviews)

    events = t.stage_events
    hired_ids = [key for key, row in app_by_id.items() if row["stage"] == "Hired"]
    hire_dates = {}
    if hired_ids:
        hire_dates = {str(app_id): _aware(stamp_value) for app_id, stamp_value in db.execute(
            select(events.c.applicationId, func.max(events.c.createdAt))
            .where(events.c.applicationId.in_(hired_ids), events.c.stage == "Hired")
            .group_by(events.c.applicationId)
        ).all()}
    period_hires = {key: value for key, value in hire_dates.items() if in_period(value)}

    # Conversion uses the application cohort received in the period.
    interview_index = c.stage_order.index("Interview")
    interviewed_apps = {str(row["applicationId"]) for row in interview_rows if row["status"] != "Cancelled"}

    def reached_interview(row):
        furthest = row["furthest"] if row["furthest"] in c.stage_order else row["stage"]
        return (furthest in c.stage_order and c.stage_order.index(furthest) >= interview_index) \
            or str(row["id"]) in interviewed_apps

    cohort_interviewed = [row for row in cohort if reached_interview(row)]
    cohort_hired = [row for row in cohort_interviewed if row["stage"] == "Hired"]

    # Current workload, independent of the date range: these are open items today.
    open_by_app = defaultdict(int)
    completed_by_app = defaultdict(int)
    for row in interview_rows:
        if row["status"] in OPEN_INTERVIEW:
            open_by_app[str(row["applicationId"])] += 1
        elif row["status"] == "Completed":
            completed_by_app[str(row["applicationId"])] += 1
    awaiting_decision = [row for key, row in app_by_id.items() if row["stage"] == "Interview"
                         and completed_by_app[key] and not open_by_app[key]]
    pending = {
        "awaitingScreening": sum(row["stage"] == "Applied" for row in application_rows),
        "inScreening": sum(row["stage"] == "Screening" for row in application_rows),
        "awaitingDecision": len(awaiting_decision),
        "offersPending": sum(row["stage"] == "Offer" for row in application_rows),
        "feedbackPending": sum(row["status"] == "Completed" and not row["submitted"]
                               and not (row["feedback"] or "").strip() for row in interview_rows),
    }
    pending["total"] = sum(pending.values())
    decisions = sorted(
        [{"id": str(row["id"]), "candidate": row["name"], "job": job_by_id[str(row["jobId"])]["name"],
          "stage": row["stage"]} for row in (*awaiting_decision,
                                              *(row for row in application_rows if row["stage"] == "Offer"))],
        key=lambda row: (row["stage"], row["job"], row["candidate"]),
    )[:8]

    # Breakdowns.
    def blank():
        return {"applications": 0, "interviewed": 0, "interviews": 0, "completedInterviews": 0, "hires": 0}

    per_job = defaultdict(blank)
    for row in cohort:
        per_job[str(row["jobId"])]["applications"] += 1
        per_job[str(row["jobId"])]["interviewed"] += reached_interview(row)
    for row in period_interviews:
        job_key = str(app_by_id[str(row["applicationId"])]["jobId"])
        per_job[job_key]["interviews"] += 1
        per_job[job_key]["completedInterviews"] += row["status"] == "Completed"
    for app_id in period_hires:
        per_job[str(app_by_id[app_id]["jobId"])]["hires"] += 1
    total_hired = Counter(str(app_by_id[key]["jobId"]) for key in hire_dates)
    job_rows = [{
        "id": key, "name": row["name"], "status": row["status"], "department": row["department"],
        "recruiter": row["recruiterName"], "openings": row["openings"], "filled": total_hired[key],
        **per_job[key],
    } for key, row in job_by_id.items()]
    job_rows.sort(key=lambda row: (-row["applications"], row["name"]))

    def roll_up(key_of, name_of):
        groups = {}
        for row in job_rows:
            key = key_of(row)
            group = groups.setdefault(key, {"key": key, "name": name_of(row), "jobs": 0, "activeJobs": 0,
                                            "openings": 0, **blank()})
            group["jobs"] += 1
            group["activeJobs"] += row["status"] == "Active"
            if row["status"] == "Active":
                group["openings"] += row["openings"]
            for metric in blank():
                group[metric] += row[metric]
        result = sorted(groups.values(), key=lambda row: (-row["applications"], -row["hires"], row["name"]))
        for row in result:
            row["interviewRate"] = _ratio(row["interviewed"], row["applications"])
            row["hireRate"] = _ratio(row["hires"], row["applications"])
        return result

    by_department = roll_up(lambda row: row["department"], lambda row: row["department"])
    by_recruiter = roll_up(lambda row: str(job_by_id[row["id"]]["recruiterId"] or ""),
                           lambda row: row["recruiter"] or "Unassigned")
    if own_only:
        by_recruiter = [row for row in by_recruiter if row["key"] == str(user.id)]

    # Trends over time in the viewer's time zone.
    series = {
        "applications": [_aware(row["createdAt"]) for row in cohort],
        "interviews": [_aware(row["startsAt"]) for row in period_interviews if row["status"] != "Cancelled"],
        "hires": list(period_hires.values()),
    }
    observed = [value for values in series.values() for value in values]
    # Daily points when the shown span is short (explicit range, or the data itself), monthly otherwise.
    first_day = start or (min(observed).astimezone(zone).date() if observed else None)
    last_day = end or max([datetime.now(zone).date(), *(value.astimezone(zone).date() for value in observed)])
    monthly = not (first_day and (last_day - first_day).days <= 92)
    pattern = "%Y-%m" if monthly else "%Y-%m-%d"
    counts = {name: Counter(value.astimezone(zone).strftime(pattern) for value in values)
              for name, values in series.items()}
    labels = _buckets(start, end, observed, zone, monthly)
    trend = [{"period": label, **{name: counts[name][label] for name in series}} for label in labels]

    # Recent recruitment activity within the filtered records.
    recent = []
    if app_by_id:
        actor = users.alias("actor")
        query = (select(events.c.id, events.c.stage, events.c.createdAt, events.c.applicationId,
                        actor.c.name.label("actor"))
                 .join(actor, actor.c.id == events.c.actorId)
                 .where(events.c.applicationId.in_(list(app_by_id))))
        if lower:
            query = query.where(events.c.createdAt >= lower)
        if upper:
            query = query.where(events.c.createdAt < upper)
        for row in db.execute(query.order_by(events.c.createdAt.desc(), events.c.id).limit(8)).mappings():
            application = app_by_id[str(row["applicationId"])]
            recent.append({"id": str(row["id"]), "kind": "stage", "stage": row["stage"], "actor": row["actor"],
                           "candidate": application["name"], "job": job_by_id[str(application["jobId"])]["name"],
                           "at": _aware(row["createdAt"]).isoformat(), "applicationId": str(application["id"])})

    active_jobs = [row for row in selected_jobs if row["status"] == "Active"]
    result = {
        "summary": {
            "totalJobs": len(selected_jobs),
            "activeJobs": len(active_jobs),
            "newJobs": sum(in_period(row["createdAt"]) for row in selected_jobs),
            "openings": sum(row["openings"] for row in active_jobs),
            "filledOpenings": sum(total_hired[str(row["id"])] for row in active_jobs),
            "departments": len({row["department"] for row in selected_jobs} - {UNSPECIFIED}),
            "applications": len(cohort),
            "interviewsScheduled": len(upcoming),
            "interviewsCompleted": interview_status["Completed"],
            "interviewsTotal": len(period_interviews),
            "hires": len(period_hires),
            "pendingDecisions": pending["awaitingDecision"] + pending["offersPending"],
        },
        "conversion": {
            "applications": len(cohort), "interviewed": len(cohort_interviewed), "hired": len(cohort_hired),
            "applicationToInterview": _ratio(len(cohort_interviewed), len(cohort)),
            "interviewToHire": _ratio(len(cohort_hired), len(cohort_interviewed)),
        },
        "pipeline": [{"name": name, "count": sum(row["stage"] == name for row in cohort)}
                     for name in (*c.stage_order, "Rejected", "Withdrawn")],
        "interviewStatus": [{"name": name, "count": interview_status[name]} for name in INTERVIEW_STATUSES],
        "trend": trend, "trendInterval": "month" if monthly else "day",
        "byJob": job_rows, "byDepartment": by_department, "byRecruiter": by_recruiter,
        "pending": pending, "decisions": decisions,
        "upcomingInterviews": [{
            "id": str(row["id"]), "startsAt": _aware(row["startsAt"]).isoformat(), "status": row["status"],
            "candidate": app_by_id[str(row["applicationId"])]["name"],
            "job": job_by_id[str(app_by_id[str(row["applicationId"])]["jobId"])]["name"],
            "interviewer": row["interviewerName"],
        } for row in upcoming[:6]],
        "recentActivity": recent,
        "scope": {
            "role": user.role,
            "organizationWide": user.role in ORG_WIDE_PERFORMANCE | {"RECRUITER"},
            "recruiterPerformance": "organization" if user.role in ORG_WIDE_PERFORMANCE
            else "assigned jobs" if user.role == "HIRING_MANAGER" else "own",
        },
        "options": {
            "jobs": [{"id": str(row["id"]), "name": row["name"]} for row in scoped_jobs],
            "departments": departments,
            "recruiters": [{"id": key, "name": name} for key, name in sorted(recruiters.items(), key=lambda item: item[1])],
            "stages": [*c.stage_order, "Rejected", "Withdrawn"],
        },
        "filters": {
            "start": start.isoformat() if start else None, "end": end.isoformat() if end else None,
            "job_id": str(job_id) if job_id else None, "department": department or None,
            "recruiter_id": str(recruiter_id) if recruiter_id else None, "stage": stage or None,
            "timezone": str(zone),
        },
    }
    if user.role in ADMIN:
        result["users"] = user_statistics(db, in_period)
    return result


def user_statistics(db, in_period):
    """Organization user accounts. Only called for administrators."""
    users = t.users
    rows = db.execute(select(users.c.id, users.c.name, users.c.role, users.c.active, users.c.createdAt)
                      .where(users.c.deletedAt.is_(None))).mappings().all()
    roles = Counter(row["role"] for row in rows)
    order = ("SUPER_ADMIN", "ADMIN", "HR_MANAGER", "RECRUITER", "HIRING_MANAGER", "INTERVIEWER", "CRM_USER", "CANDIDATE")
    recent = sorted(rows, key=lambda row: _aware(row["createdAt"]), reverse=True)[:5]
    return {
        "total": len(rows),
        "active": sum(row["active"] for row in rows),
        "inactive": sum(not row["active"] for row in rows),
        "staff": sum(row["role"] != "CANDIDATE" for row in rows),
        "newInPeriod": sum(in_period(row["createdAt"]) for row in rows),
        "byRole": [{"role": role, "count": roles[role]} for role in order if roles[role]],
        "recent": [{"id": str(row["id"]), "name": row["name"], "role": row["role"], "active": row["active"],
                    "at": _aware(row["createdAt"]).isoformat()} for row in recent],
    }
