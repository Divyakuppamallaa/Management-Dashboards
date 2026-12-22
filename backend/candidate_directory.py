from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import Numeric, cast, func, or_, select

from . import contracts as c
from . import schema as t
from .ats_api import ats_scope
from .auth import ATS_READ, Actor, require
from .candidate_documents import staff_visible_documents
from .candidate_identity import phone_key
from .candidate_matching import CandidateMatch, candidate_match
from .db import Db
from .records import Sort, data, page, required


router = APIRouter(prefix="/api/ats/candidates", tags=["Candidate"])


class DirectoryCandidate(c.Candidate):
    model_config = ConfigDict(extra="ignore")
    id: c.Id
    createdAt: datetime
    updatedAt: datetime
    userId: c.Id | None = None
    hasResume: bool = False
    potentialDuplicates: int = 0
    match: CandidateMatch | None = None


class DirectoryPage(BaseModel):
    items: list[DirectoryCandidate]
    page: int
    pageSize: int
    total: int


class DuplicateCandidate(BaseModel):
    id: c.Id
    name: str
    reason: Literal["Phone number"] = "Phone number"


def resume_conditions(user):
    local = t.candidate_documents
    remote = t.s3_candidate_documents
    return or_(select(local.c.id).where(local.c.candidateId == t.candidates.c.id,
               staff_visible_documents(ats_scope(t.applications, user))).exists(),
               select(remote.c.id).where(remote.c.candidateId == t.candidates.c.id).exists())


def scoped_job(db, user, job_id):
    return data(required(db, t.jobs, job_id, filters=ats_scope(t.jobs, user)))


@router.get("/", response_model=DirectoryPage, operation_id="list_Candidate")
def list_candidates(
    user: Actor, db: Db, request: Request, q: Annotated[str, Query(max_length=200)] = "",
    status: Literal["", "Active", "On hold", "Inactive"] = "", sort: Sort = "newest",
    page_number: Annotated[int, Query(alias="page", ge=1, le=1_000_000)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    job_id: c.Id | None = None, include_pool: bool = False,
    skill: Annotated[str, Query(max_length=200)] = "",
    min_experience: c.Years | None = None, max_experience: c.Years | None = None,
    availability: Literal["", "Available", "Notice period", "Not available"] = "",
    category: Annotated[str, Query(max_length=300)] = "", has_resume: bool | None = None,
):
    require(user, ATS_READ)
    if min_experience is not None and max_experience is not None and min_experience > max_experience:
        raise HTTPException(422, "Maximum experience must be at least the minimum")
    candidates = t.candidates
    scope = ats_scope(candidates, user)
    conditions = list(scope)
    job = scoped_job(db, user, job_id) if job_id else None
    if job and not include_pool:
        conditions.append(candidates.c.id.in_(select(t.applications.c.candidateId).where(
            t.applications.c.jobId == job_id, *ats_scope(t.applications, user))))
    if status:
        conditions.append(func.coalesce(candidates.c.details["candidateStatus"].as_string(), "Active") == status)
    if availability:
        conditions.append(candidates.c.details["availability"].as_string() == availability)
    if category.strip():
        conditions.append(func.lower(candidates.c.details["talentCategory"].as_string()).contains(category.strip().casefold(), autoescape=True))
    if skill.strip():
        conditions.append(func.lower(candidates.c.details["skills"].as_string()).contains(skill.strip().casefold(), autoescape=True))
    experience = cast(func.nullif(candidates.c.details["experience"].as_string(), ""), Numeric(6, 2))
    if min_experience is not None:
        conditions.append(experience >= min_experience)
    if max_experience is not None:
        conditions.append(experience <= max_experience)
    resume = resume_conditions(user)
    if has_resume is not None:
        conditions.append(resume if has_resume else ~resume)
    result = page(db, candidates, conditions, q=q, status=None, sort=sort, page_number=page_number, limit=limit)
    items = result["items"]
    if not items:
        return result
    ids = [item["id"] for item in items]
    with_resume = set(db.execute(select(candidates.c.id).where(candidates.c.id.in_(ids), resume)).scalars())
    keys = {key for item in items if (key := phone_key(item.get("phone")))}
    counts = dict(db.execute(select(candidates.c.phoneKey, func.count()).where(
        candidates.c.phoneKey.in_(keys), *scope).group_by(candidates.c.phoneKey)).all()) if keys else {}
    for item in items:
        item["hasResume"] = item["id"] in with_resume
        item["potentialDuplicates"] = max(0, counts.get(phone_key(item.get("phone")), 0) - 1)
        if job:
            item["match"] = candidate_match(item, job, request.app.state.settings.candidate_match_weights)
    return result


@router.get("/{candidate_id}/match/{job_id}", response_model=CandidateMatch)
def match_candidate(candidate_id: c.Id, job_id: c.Id, user: Actor, db: Db, request: Request):
    require(user, ATS_READ)
    candidate = data(required(db, t.candidates, candidate_id, filters=ats_scope(t.candidates, user)))
    job = scoped_job(db, user, job_id)
    return candidate_match(candidate, job, request.app.state.settings.candidate_match_weights)


@router.get("/{candidate_id}/duplicates", response_model=list[DuplicateCandidate])
def candidate_duplicates(candidate_id: c.Id, user: Actor, db: Db):
    require(user, ATS_READ)
    table = t.candidates
    scope = ats_scope(table, user)
    candidate = required(db, table, candidate_id, filters=scope)
    if not candidate["phoneKey"]:
        return []
    return db.execute(select(table.c.id, table.c.name).where(table.c.phoneKey == candidate["phoneKey"],
                      table.c.id != candidate_id, *scope).order_by(table.c.name, table.c.id).limit(100)).mappings().all()
