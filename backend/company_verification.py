"""Admin-only manual GSTIN/CIN reviews with revision-bound history.

No official registry or provider lookup is performed by this module.
"""
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field, StringConstraints, model_validator
from sqlalchemy import func, insert, select

from . import schema as t
from .auth import ADMIN, Actor, now, require
from .contracts import Id, Input
from .cin_api import detail as cin_detail
from .db import Db
from .records import data, new_id, required

router = APIRouter(prefix="/crm/company-verifications", tags=["Company verification"])

IdentifierType = Literal["GSTIN", "CIN"]
VerificationStatus = Literal["Pending", "Verified", "Failed", "Rejected"]
Decision = Literal["Verified", "Failed", "Rejected"]
Source = Annotated[str, StringConstraints(min_length=1, max_length=200)]
Reference = Annotated[str, StringConstraints(min_length=1, max_length=500)]
Notes = Annotated[str, StringConstraints(min_length=1, max_length=2000)]
RegistrationVersion = Annotated[int, Field(ge=1)]
events = t.company_verification_events


class VerificationRequest(Input):
    identifierType: Literal["GSTIN"]
    registrationVersion: RegistrationVersion


class ManualReview(Input):
    requestId: Id
    decision: Decision
    source: Source
    reference: Reference | None = None
    registryName: Source | None = None
    notes: Notes
    attested: Literal[True]

    @model_validator(mode="after")
    def check_evidence(self):
        if self.decision in ("Verified", "Rejected") and not self.reference:
            raise ValueError("Enter the evidence reference for the decision")
        if self.decision == "Verified" and not self.registryName:
            raise ValueError("Enter the registered company name from the source")
        return self


class VerificationEvent(BaseModel):
    id: Id
    companyId: Id
    actorId: Id | None
    actorName: str
    sequence: int
    registrationVersion: int
    identifierType: IdentifierType
    identifier: str
    status: VerificationStatus
    createdAt: datetime
    registration: dict
    method: Literal["Manual"]
    source: str | None = None
    reference: str | None = None
    registryName: str | None = None
    notes: str | None = None
    attested: bool = False
    requestId: Id | None = None
    currentRegistration: bool


class IdentifierVerification(BaseModel):
    identifierType: IdentifierType
    identifier: str | None
    status: VerificationStatus
    latest: VerificationEvent | None


class VerificationView(BaseModel):
    registrationVersion: int | None
    overallStatus: VerificationStatus
    identifiers: list[IdentifierVerification]
    cinVerification: dict
    history: list[VerificationEvent]
    page: int
    pageSize: int
    total: int


def registration_for(db, company_id, *, lock=False):
    # The registration save also locks the company row. Serialize mutations
    # on that same row, including starts and decisions from two reviewers.
    required(db, t.companies, company_id, lock=lock)
    table = t.company_registrations
    return db.execute(select(table).where(table.c.companyId == company_id)).mappings().one_or_none()


def current_event(db, company_id, registration, identifier_type):
    if not registration or not registration["details"].get(identifier_type.lower()):
        return None
    row = db.execute(select(events).where(
        events.c.companyId == company_id,
        events.c.identifierType == identifier_type,
        events.c.registrationVersion == registration["registrationVersion"],
    ).order_by(events.c.sequence.desc()).limit(1)).mappings().first()
    if row is None or row["details"].get("registration") != registration["details"]:
        return None
    return row


def serialize_event(row, registration):
    result = data(row)
    result["currentRegistration"] = bool(
        registration
        and row["registrationVersion"] == registration["registrationVersion"]
        and result["registration"] == registration["details"]
    )
    return result


def write_event(db, company_id, registration, identifier_type, status, actor, **review):
    sequence = (db.scalar(select(func.max(events.c.sequence)).where(
        events.c.companyId == company_id,
    )) or 0) + 1
    row = db.execute(insert(events).values(
        id=new_id(), companyId=company_id, actorId=actor.id,
        sequence=sequence, registrationVersion=registration["registrationVersion"],
        identifierType=identifier_type, status=status, createdAt=now(),
        details={
            "identifier": registration["details"][identifier_type.lower()],
            "registration": registration["details"],
            "actorName": actor.name,
            "method": "Manual",
            **review,
        },
    ).returning(events)).mappings().one()
    return serialize_event(row, registration)


@router.get("/{company_id}", response_model=VerificationView)
def get_verification(
    company_id: Id, user: Actor, db: Db,
    page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
):
    require(user, ADMIN)
    registration = registration_for(db, company_id)
    details = registration["details"] if registration else {}

    gstin = details.get("gstin")
    latest = current_event(db, company_id, registration, "GSTIN")
    gstin_status = latest["status"] if latest is not None else "Pending"

    cin_view = cin_detail(db, company_id)
    registered_cin = details.get("cin")
    cin = registered_cin or cin_view["cin"]

    cin_status = {
        "Manually matched": "Verified",
        "Unable to verify": "Failed",
        "Not found": "Failed",
    }.get(cin_view["status"], "Pending")

    # Never report a successful verification for mismatched identifiers.
    if registered_cin != cin_view["cin"]:
        cin_status = "Pending"

    identifiers = [
        {
            "identifierType": "GSTIN",
            "identifier": gstin,
            "status": gstin_status,
            "latest": serialize_event(latest, registration) if latest is not None else None,
        },
        {
            "identifierType": "CIN",
            "identifier": cin,
            "status": cin_status,
            "latest": None,
        },
    ]

    statuses = [
        item["status"]
        for item in identifiers
        if item["identifier"]
    ]

    overall = (
        "Rejected" if "Rejected" in statuses else "Failed" if "Failed" in statuses else
        "Verified" if statuses and all(status == "Verified" for status in statuses) else "Pending"
    )
    filters = (events.c.companyId == company_id,)
    total = db.scalar(select(func.count()).select_from(events).where(*filters))
    history = db.execute(select(events).where(*filters).order_by(
        events.c.sequence.desc(),
    ).offset((page - 1) * limit).limit(limit)).mappings()
    return {
        "registrationVersion": registration["registrationVersion"] if registration else None,
        "overallStatus": overall,
        "identifiers": identifiers,
        "cinVerification": cin_view,
        "history": [serialize_event(row, registration) for row in history],
        "page": page, "pageSize": limit, "total": total,
    }


@router.post("/{company_id}/request", response_model=VerificationEvent, status_code=201)
def request_verification(company_id: Id, body: VerificationRequest, user: Actor, db: Db):
    require(user, ADMIN)
    registration = registration_for(db, company_id, lock=True)
    if not registration or not registration["details"].get(body.identifierType.lower()):
        raise HTTPException(409, f"Save a {body.identifierType} before requesting verification")
    if registration["registrationVersion"] != body.registrationVersion:
        raise HTTPException(409, "Registration details have changed. Refresh before verifying.")
    latest = current_event(db, company_id, registration, body.identifierType)
    if latest is not None and latest["status"] == "Pending":
        raise HTTPException(409, "A manual review is already pending for this identifier")
    return write_event(db, company_id, registration, body.identifierType, "Pending", user)


@router.post("/{company_id}/review", response_model=VerificationEvent, status_code=201)
def review_verification(company_id: Id, body: ManualReview, user: Actor, db: Db):
    require(user, ADMIN)
    registration = registration_for(db, company_id, lock=True)
    request = db.execute(select(events).where(
        events.c.id == body.requestId,
        events.c.companyId == company_id,
    )).mappings().one_or_none()
    if request is None:
        raise HTTPException(404, "Verification request not found")
    latest = current_event(db, company_id, registration, request["identifierType"])
    if latest is None or latest["id"] != request["id"] or request["status"] != "Pending":
        raise HTTPException(409, "This request is no longer pending for the current registration. Refresh and request a new review if needed.")
    return write_event(
        db, company_id, registration, request["identifierType"], body.decision, user,
        **body.model_dump(exclude={"decision"}),
    )
