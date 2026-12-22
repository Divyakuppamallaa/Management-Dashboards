"""Admin-only CIN records and attested manual MCA reviews.

A structurally valid CIN is not proof of registration. This module makes no
automated claims about the registry: all registry observations are entered by
an identified reviewer after visiting MCA's official company master-data service.
"""
import os
import re
from collections import Counter
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import StringConstraints, field_validator, model_validator
from sqlalchemy import insert, select, update
from sqlalchemy.exc import IntegrityError

from .cin_service import demo_lookup
from .auth import ADMIN, Actor, require
from .contracts import Id, Input, Name
from .db import Db
from .records import new_id, required
from .schema import companies, company_cin as cin_table, company_cin_events as events, company_registrations

router = APIRouter(prefix="/api/crm/cin-verifications", tags=["CIN verification"])

CIN_PATTERN = re.compile(r"[LU][0-9]{5}[A-Z]{2}[0-9]{4}[A-Z]{3}[0-9]{6}", re.ASCII)
Status = Literal["Not provided", "Pending review", "Manually matched", "Name mismatch", "Review required", "Not found", "Unable to verify"]
STATUSES = ("Not provided", "Pending review", "Manually matched", "Name mismatch", "Review required", "Not found", "Unable to verify")
Notes = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
RegistryStatus = Literal["Active", "Strike Off", "Under Liquidation", "Amalgamated", "Dormant", "Other"]


class SaveCin(Input):
    cin: str | None
    expectedVersion: Id | None = None

    @field_validator("cin")
    @classmethod
    def validate_cin(cls, value):
        if value is None:
            return None
        value = value.strip().upper()
        if not CIN_PATTERN.fullmatch(value):
            raise ValueError("Enter a 21-character CIN in the standard company CIN format")
        return value


class RecordReview(Input):
    cin: str
    expectedVersion: Id
    expectedCompanyName: Name
    lookup: Literal["Found", "Not found", "Unavailable"]
    registryName: Name | None = None
    registryStatus: RegistryStatus | None = None
    notes: Notes
    attested: Literal[True]

    @field_validator("cin")
    @classmethod
    def validate_cin(cls, value):
        return SaveCin(cin=value).cin

    @model_validator(mode="after")
    def require_registry_fields(self):
        if self.lookup == "Found":
            if not self.registryName or not self.registryStatus:
                raise ValueError("Enter the registered name and status observed on MCA")
        elif self.registryName is not None or self.registryStatus is not None:
            raise ValueError("Registry details are only accepted when a record was found")
        return self


def normalize_name(name):
    return " ".join(name.split()).casefold()


def timestamp():
    return datetime.now(UTC)


def iso(value):
    if value is None:
        return None
    return (value.replace(tzinfo=UTC) if value.tzinfo is None else value).isoformat()


def view(row):
    review = row["review"]
    status = row["verificationStatus"] or "Not provided"
    if review and normalize_name(review["companyName"]) != normalize_name(row["companyName"]):
        status = "Review required"
    return {
        "companyId": row["companyId"], "companyName": row["companyName"], "companyStatus": row["companyStatus"],
        "cin": row["cin"], "version": row["version"], "status": status,
        "review": review, "updatedAt": iso(row["updatedAt"]),
        "needsRecheck": bool(review and normalize_name(review["companyName"]) != normalize_name(row["companyName"])),
    }


def joined():
    return select(
        companies.c.id.label("companyId"), companies.c.name.label("companyName"),
        companies.c.status.label("companyStatus"), cin_table.c.cin, cin_table.c.version,
        cin_table.c.status.label("verificationStatus"), cin_table.c.review, cin_table.c.updatedAt,
    ).select_from(companies.outerjoin(cin_table, companies.c.id == cin_table.c.companyId))


def detail(db, company_id):
    row = db.execute(joined().where(companies.c.id == company_id)).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "Company not found")
    history = []
    for entry in db.execute(select(events).where(events.c.companyId == company_id)
                            .order_by(events.c.createdAt.desc(), events.c.id)).mappings():
        history.append({**dict(entry), "createdAt": iso(entry["createdAt"])})
    return {**view(row), "history": history}


def lock_company(db, company_id):
    # The company row is the serialization point even when no CIN exists yet.
    company = required(db, companies, company_id, lock=True)
    saved = db.execute(select(cin_table).where(cin_table.c.companyId == company_id)).mappings().one_or_none()
    return company, saved


def check_version(saved, expected):
    if (saved["version"] if saved else None) != expected:
        raise HTTPException(409, "The CIN record changed. Refresh before making another change.")


def log_event(db, user, company, *, cin, event, status, details, at):
    db.execute(insert(events).values(
        id=new_id(), companyId=company["id"], companyName=company["name"],
        cin=cin, event=event, status=status, details=details,
        reviewerId=user.id, reviewerName=user.name, createdAt=at,
    ))


@router.get("")
def list_verifications(
    user: Actor, db: Db, q: Annotated[str, Query(max_length=200)] = "",
    status: Status | None = None,
    page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
):
    require(user, ADMIN)
    all_rows = [view(row) for row in db.execute(joined().order_by(companies.c.nameKey, companies.c.id)).mappings()]
    summary = Counter(row["status"] for row in all_rows)
    term = q.strip().casefold()
    matching = [row for row in all_rows if (not status or row["status"] == status)
                and term in f'{row["companyName"]} {row["cin"] or ""}'.casefold()]
    total = len(matching)
    offset = (page - 1) * limit
    return {
        "items": matching[offset:offset + limit], "total": total, "page": page, "pageSize": limit,
        "totalCompanies": len(all_rows), "summary": {key: summary.get(key, 0) for key in STATUSES},
    }


@router.get("/{company_id}")
def get_verification(company_id: Id, user: Actor, db: Db):
    require(user, ADMIN)
    return detail(db, company_id)


def set_company_cin(db, user, company, saved, cin):
    company_id = company["id"]
    previous = saved["cin"] if saved else None
    if previous == cin:
        return
    if cin is not None and db.scalar(select(cin_table.c.companyId).where(
        cin_table.c.cin == cin, cin_table.c.companyId != company_id
    )):
        raise HTTPException(409, "This CIN is already assigned to another CRM company")
    at = timestamp()
    status = "Pending review" if cin else "Not provided"
    values = {"cin": cin, "status": status, "version": new_id(), "review": None, "updatedAt": at}
    try:
        with db.begin_nested():
            if saved:
                db.execute(update(cin_table).where(cin_table.c.companyId == company_id).values(**values))
            else:
                db.execute(insert(cin_table).values(companyId=company_id, **values))
    except IntegrityError as error:
        raise HTTPException(409, "This CIN is already assigned to another CRM company") from error
    registration = db.scalar(select(company_registrations.c.details).where(
        company_registrations.c.companyId == company_id))
    if registration is not None:
        if registration.get("cin") != cin:
            db.execute(
                update(company_registrations)
                .where(company_registrations.c.companyId == company_id)
                .values(
                    details={**registration, "cin": cin},
                    registrationVersion=company_registrations.c.registrationVersion + 1,
                )
            )
    else:
        db.execute(insert(company_registrations).values(companyId=company_id, details={"cin": cin}))
    log_event(db, user, company, cin=cin,
              event="CIN saved" if cin else "CIN cleared", status=status,
              details={"previousCin": previous}, at=at)


@router.put("/{company_id}/cin")
def save_cin(company_id: Id, body: SaveCin, user: Actor, db: Db):
    require(user, ADMIN)
    company, saved = lock_company(db, company_id)
    check_version(saved, body.expectedVersion)
    set_company_cin(db, user, company, saved, body.cin)
    return detail(db, company_id)


@router.post("/{company_id}/review")
def review_cin(company_id: Id, body: RecordReview, user: Actor, db: Db):
    require(user, ADMIN)
    company, saved = lock_company(db, company_id)
    check_version(saved, body.expectedVersion)
    if not saved or not saved["cin"] or saved["cin"] != body.cin:
        raise HTTPException(409, "Save this CIN before recording its review")
    if normalize_name(company["name"]) != normalize_name(body.expectedCompanyName):
        raise HTTPException(409, "The company name changed. Refresh before recording the review.")
    if body.lookup == "Not found":
        status = "Not found"
    elif body.lookup == "Unavailable":
        status = "Unable to verify"
    elif normalize_name(company["name"]) != normalize_name(body.registryName):
        status = "Name mismatch"
    elif body.registryStatus.casefold() != "active":
        status = "Review required"
    else:
        status = "Manually matched"
    at = timestamp()
    review = {
        "method": "Manual MCA review", "lookup": body.lookup, "companyName": company["name"],
        "registryName": body.registryName, "registryStatus": body.registryStatus,
        "notes": body.notes, "reviewedAt": iso(at),
        "reviewerName": user.name, "reviewerId": user.id,
    }
    db.execute(update(cin_table).where(cin_table.c.companyId == company_id).values(
        status=status, review=review, version=new_id(), updatedAt=at,
    ))
    log_event(db, user, company, cin=body.cin, event="Manual review recorded",
              status=status, details=review, at=at)
    return detail(db, company_id)


class DemoVerification(Input):
    cin: str
    expectedVersion: Id
    expectedCompanyName: Name


@router.post("/{company_id}/demo-verify")
def demo_verify(company_id: Id, body: DemoVerification, user: Actor, db: Db):
    require(user, ADMIN)
    if os.getenv("CIN_DEMO_ENABLED", "").lower() != "true":
        raise HTTPException(403, "Demo verification is disabled")
    company, saved = lock_company(db, company_id)
    check_version(saved, body.expectedVersion)
    if not saved or not saved["cin"] or saved["cin"] != body.cin:
        raise HTTPException(409, "Save the CIN before running a demo")
    if normalize_name(company["name"]) != normalize_name(body.expectedCompanyName):
        raise HTTPException(409, "Company name changed. Refresh first.")
    result = demo_lookup(body.cin, company["name"])
    # Preserve real verification status and review. Audit only the demo event.
    log_event(db, user, company, cin=body.cin, event="DEMO lookup (synthetic)",
              status=saved["status"], details={"notes": "DEMO ONLY: " + result["result"], "demo": result}, at=timestamp())
    return {"demo": result, "detail": detail(db, company_id)}
