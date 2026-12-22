from datetime import date, datetime

from pydantic import BaseModel
from sqlalchemy import false, func, or_, select

from .auth import now
from .contracts import Employment, Id, WorkMode, Years
from .schema import applications, jobs


class PublicJob(BaseModel):
    id: Id
    name: str
    companyName: str | None = None
    companyLogo: str | None = None
    salaryMin: float | None = None
    salaryMax: float | None = None
    department: str | None = None
    location: str | None = None
    description: str | None = None
    skills: str | None = None
    qualification: str | None = None
    experienceMin: Years | None = None
    experienceMax: Years | None = None
    employment: Employment | None = None
    workMode: WorkMode | None = None
    deadline: date | None = None
    publishedAt: datetime | None = None


def eligible_jobs():
    deadline = jobs.c.details["deadline"].as_string()
    filled = select(func.count()).select_from(applications).where(
        applications.c.jobId == jobs.c.id, applications.c.stage == "Hired",
    ).correlate(jobs).scalar_subquery()
    return (jobs.c.status == "Active", func.coalesce(jobs.c.details["internalOnly"].as_boolean(), false()).is_(False),
            or_(deadline.is_(None), deadline >= now().date().isoformat()), filled < jobs.c.openings)


def published_jobs():
    return (*eligible_jobs(), jobs.c.publishedAt.is_not(None))
