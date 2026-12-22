from collections import Counter
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import func, select

from . import contracts as c
from . import schema as t
from .auth import now


def recruitment_analytics(db, user, scope, start: date | None, end: date | None, job_id):
    zone = ZoneInfo(user.timezone)
    if start and end and start > end:
        raise HTTPException(422, "Start date must be on or before end date")
    if end == date.max:
        raise HTTPException(422, "Choose an earlier end date")

    def period(column):
        conditions = []
        if start:
            conditions.append(column >= datetime.combine(start, time.min, zone).astimezone(UTC))
        if end:
            conditions.append(column < datetime.combine(end + timedelta(days=1), time.min, zone).astimezone(UTC))
        return conditions

    jobs = t.jobs
    apps = t.applications
    interviews = t.interviews
    events = t.stage_events
    job_query = select(jobs.c.id, jobs.c.name).where(*scope(jobs, user))
    job_options = db.execute(job_query.order_by(jobs.c.name, jobs.c.id)).mappings().all()
    if job_id and not any(str(job["id"]) == str(job_id) for job in job_options):
        raise HTTPException(404, "Job not found")
    if job_id:
        job_query = job_query.where(jobs.c.id == job_id)
    job_ids = job_query.with_only_columns(jobs.c.id)
    app_query = select(apps.c.id).where(*scope(apps, user), apps.c.jobId.in_(job_ids))
    cohort = db.execute(
        select(apps.c.jobId, apps.c.stage, apps.c.details).where(
            apps.c.id.in_(app_query), *period(apps.c.createdAt),
        )
    ).mappings().all()
    stages = Counter(row["stage"] for row in cohort)
    by_job = Counter(row["jobId"] for row in cohort)
    by_source = Counter(row["details"].get("source") or "Unspecified" for row in cohort)

    active_jobs, openings = db.execute(
        select(func.count(), func.coalesce(func.sum(jobs.c.openings), 0)).where(
            jobs.c.id.in_(job_ids), jobs.c.status == "Active", *period(jobs.c.createdAt),
        )
    ).one()

    last_hires = select(func.max(events.c.createdAt).label("createdAt")).join(
        apps, apps.c.id == events.c.applicationId,
    ).where(apps.c.id.in_(app_query), apps.c.stage == "Hired", events.c.stage == "Hired").group_by(apps.c.id).subquery()
    hire_dates = db.scalars(select(last_hires.c.createdAt).where(*period(last_hires.c.createdAt))).all()
    monthly = not (start and end and (end - start).days <= 90)
    trend = Counter((stamp if stamp.tzinfo else stamp.replace(tzinfo=UTC)).astimezone(zone).strftime(
        "%Y-%m" if monthly else "%Y-%m-%d",
    ) for stamp in hire_dates)

    stamp = now()
    interview_scope = [
        *scope(interviews, user), interviews.c.applicationId.in_(app_query), *period(interviews.c.startsAt),
    ]
    upcoming = db.scalar(select(func.count()).select_from(interviews).where(
        *interview_scope, interviews.c.status.in_(("Scheduled", "Rescheduled")), interviews.c.startsAt >= stamp,
    ))
    completed = select(interviews.c.applicationId).where(*interview_scope, interviews.c.status == "Completed")
    interviewed = db.execute(select(apps.c.stage).where(apps.c.id.in_(completed))).scalars().all()
    return {
        "activeJobs": active_jobs, "openings": openings, "applications": len(cohort),
        "hired": len(hire_dates), "scheduled": upcoming,
        "stages": [{"name": name, "count": stages[name]} for name in [*c.stage_order, "Rejected"]
                   + (["Withdrawn"] if stages["Withdrawn"] else [])],
        "trend": [{"name": name, "count": count} for name, count in sorted(trend.items())],
        "byJob": [{**job, "count": by_job[job["id"]]} for job in job_options if by_job[job["id"]]],
        "sources": [{"name": name, "count": count} for name, count in sorted(by_source.items())],
        "conversion": {"interviewed": len(interviewed), "hired": interviewed.count("Hired")},
        "jobs": job_options,
        "filters": {"job_id": str(job_id) if job_id else None,
                    "start": start.isoformat() if start else None,
                    "end": end.isoformat() if end else None, "timezone": user.timezone},
    }
