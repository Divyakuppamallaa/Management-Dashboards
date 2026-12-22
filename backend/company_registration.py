"""Admin-only company registration with an atomic company and registration save."""
from datetime import date
from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import Field, StringConstraints, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from . import schema as t
from .auth import ADMIN, Actor, require
from .cin_api import lock_company, set_company_cin
from .contracts import Company, Id, Input
from .db import Db
from .records import data, required, store

router = APIRouter(prefix="/crm/company-registrations", tags=["Company registration"])


class Registration(Input):
    gstin: Annotated[str, Field(pattern=r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[A-Z0-9]$")] | None = None
    cin: Annotated[str, Field(pattern=r"^[LU][0-9]{5}[A-Z]{2}[0-9]{4}[A-Z]{3}[0-9]{6}$")] | None = None
    registeredName: Annotated[str, StringConstraints(max_length=200)] | None = None
    incorporatedOn: date | None = None
    registeredOffice: Annotated[str, StringConstraints(max_length=500)] | None = None

    @field_validator("gstin", "cin", mode="before")
    @classmethod
    def normalize_identifier(cls, value):
        if isinstance(value, str):
            return value.strip().upper() or None
        return value

    @field_validator("incorporatedOn")
    @classmethod
    def check_date(cls, value):
        if value and value > date.today():
            raise ValueError("Choose today or an earlier incorporation date")
        return value


class RegisteredCompany(Input):
    company: Company
    registration: Registration


def save_company(db, user, payload, company_id=None):
    values = {}
    if company_id:
        values = data(required(db, t.companies, company_id, lock=True))
        for key in ("id", "createdAt", "updatedAt"):
            values.pop(key, None)
    values.update(payload.company.model_dump(mode="json", exclude_unset=bool(company_id)))
    company = store(db, t.companies, values, company_id)
    table = t.company_registrations
    operation = pg_insert if db.dialect.name == "postgresql" else sqlite_insert
    values = payload.registration.model_dump(mode="json")
    previous = db.execute(select(table).where(
        table.c.companyId == company["id"],
    )).mappings().one_or_none()

    version = (
        1 if previous is None
        else previous["registrationVersion"] + int(previous["details"] != values)
    )

    statement = operation(table).values(
        companyId=company["id"],
        details=values,
        registrationVersion=version,
    )
    try:
        db.execute(statement.on_conflict_do_update(
            index_elements=[table.c.companyId],
            set_={"details": values, "registrationVersion": version},
        ))
    except IntegrityError as exc:
        constraint = getattr(
            getattr(exc.orig, "diag", None),
            "constraint_name",
            None,
        )
        for key, index_name in t.REGISTRATION_IDENTIFIER_INDEXES.items():
            if (
                constraint == index_name
                or str(exc.orig) ==
                f"UNIQUE constraint failed: index '{index_name}'"
            ):
                raise HTTPException(
                    409,
                    f"This {key.upper()} is already registered to another company",
                ) from exc
        raise
    locked_company, saved = lock_company(db, company["id"])
    set_company_cin(db, user, locked_company, saved, values["cin"])
    return company


@router.post("/", status_code=201)
def create_registered_company(payload: RegisteredCompany, user: Actor, db: Db):
    require(user, ADMIN)
    return save_company(db, user, payload)


@router.put("/{company_id}")
def update_registered_company(company_id: Id, payload: RegisteredCompany, user: Actor, db: Db):
    require(user, ADMIN)
    return save_company(db, user, payload, company_id)


@router.get("/{company_id}", response_model=Registration)
def get_company_registration(company_id: Id, user: Actor, db: Db):
    require(user, ADMIN)
    required(db, t.companies, company_id)
    table = t.company_registrations
    return db.scalar(select(table.c.details).where(table.c.companyId == company_id)) or {}
