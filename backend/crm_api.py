from typing import Annotated
from collections import Counter
from datetime import UTC, date, datetime
from decimal import Decimal

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from . import company_registration, company_verification
from . import contracts as c
from . import schema as t
from .auth import ADMIN, APPROVE, ATS_READ, CRM, Actor, require
from .crm_metrics import (
    DEAL_STAGES, FOLLOWUP_GROUPS, LEAD_SOURCES, followup_bucket, grouped_counts,
    lead_source, ordered_groups, report_date,
)
from .db import Db
from .records import Resource, checked, data, read_filters, required, resource_router, rows, store


router = APIRouter(prefix="/api", tags=["CRM"])
router.include_router(company_registration.router)
router.include_router(company_verification.router)
legacy = APIRouter(tags=["Legacy CRM"])
tables = (t.companies, t.contacts, t.leads, t.deals, t.activities, t.requirements)
list_keys = ("companies", "contacts", "leads", "deals", "activities", "requirements")
transitions = {
    "Draft": {"Pending Approval", "Cancelled"},
    "Pending Approval": {"Approved", "Draft"},
    "Approved": {"On Hold", "Draft"},
    "On Hold": {"Draft", "Cancelled"},
}


def today():
    return datetime.now(UTC).date().isoformat()


def related_company(db, values, old=None):
    company_id = values.get("companyId")
    if old and old.get("companyId") and company_id != old["companyId"]:
        raise HTTPException(409, "The company is fixed once assigned")
    if company_id:
        checked(db, t.companies, company_id, "company")
    for key, table in (("leadId", t.leads), ("contactId", t.contacts), ("dealId", t.deals)):
        if values.get(key):
            related = checked(db, table, values[key], key.removesuffix("Id"))
            if not company_id or related["companyId"] != company_id:
                raise HTTPException(422, "Choose related records from the same company")


def contact_rules(db, _user, values, old):
    related_company(db, values, old)


def lead_rules(db, _user, values, old):
    related_company(db, values, old)
    if values["stage"] == "Disqualified" and not values["disqualificationReason"]:
        raise HTTPException(422, "Enter a disqualification reason")
    if old and old["stage"] == "Converted":
        values["stage"] = "Converted"
    elif values["stage"] == "Converted":
        raise HTTPException(422, "Use the lead conversion action")


def deal_rules(db, _user, values, old):
    related_company(db, values, old)
    if values["stage"] == "Lost" and not values["lostReason"]:
        raise HTTPException(422, "Choose a lost reason")
    if values["stage"] in {"Won", "Lost"} and not values["actualCloseDate"]:
        values["actualCloseDate"] = today()


def activity_rules(db, _user, values, old):
    related_company(db, values, old)
    if values["status"] == "Done" and not values.get("completedAt"):
        values["completedAt"] = datetime.now(UTC).isoformat()
    if values["status"] != "Done":
        values["completedAt"] = None


def requirement_rules(db, _user, values, old):
    related_company(db, values, old)
    if old and old["status"] not in {"Draft", "On Hold"}:
        raise HTTPException(409, "Move the requirement to Draft before editing")
    values["status"] = old["status"] if old else "Draft"
    for field, label in (("experience", "experience"), ("salary", "salary")):
        low, high = values[f"{field}Min"], values[f"{field}Max"]
        if low is not None and high is not None and Decimal(low) > Decimal(high):
            raise HTTPException(422, f"Maximum {label} must be at least the minimum")


def can_delete_requirement(db, row):
    if row["status"] not in {"Draft", "Cancelled"}:
        raise HTTPException(409, "Only draft or cancelled requirements can be deleted")


def linked_job(row):
    return {key: row.get(key) for key in (
        "id", "name", "companyId", "requirementId", "status", "openings",
        "department", "location", "description", "owner",
    )}


crm_resources = {}
for key, table, model, rules in zip(
    list_keys, tables, (c.Company, c.Contact, c.Lead, c.Deal, c.Activity, c.Requirement),
    (None, contact_rules, lead_rules, deal_rules, activity_rules, requirement_rules),
):
    response_fields = {
        "activities": {"completedAt": (datetime | None, None), "applicationId": (c.Id | None, None)},
        "leads": {"convertedAt": (str | None, None)},
        "requirements": {
            "status": (c.RequirementStatus, "Draft"), "approvedBy": (str | None, None),
            "approvedAt": (str | None, None), "approvedById": (c.Id | None, None),
        },
    }
    spec = Resource(
        table, model, CRM, CRM, rules,
        before_delete=can_delete_requirement if key == "requirements" else None,
        fields=response_fields.get(key),
    )
    crm_resources[key] = spec
    router.include_router(resource_router(f"/{key}", spec))


def visible_rows(db, user, key):
    spec = crm_resources[key]
    return rows(db, spec.table, *read_filters(spec, user))


def visible_counts(db, user, key, expression):
    spec = crm_resources[key]
    return grouped_counts(db, spec.table, expression, read_filters(spec, user))


def get_or_create(db, table, where, model, values):
    existing = db.execute(select(table).where(*where)).mappings().first()
    if existing:
        return data(existing)
    try:
        with db.begin_nested():
            return store(db, table, model.model_validate(values).model_dump(mode="json"))
    except IntegrityError:
        existing = db.execute(select(table).where(*where)).mappings().first()
        if not existing:
            raise
        return data(existing)


@router.post("/leads/{row_id}/convert")
def convert(row_id: c.Id, user: Actor, db: Db, matches: c.LeadConversion | None = None):
    require(user, CRM)
    lead = data(required(db, t.leads, row_id, lock=True))
    if lead["stage"] == "Converted":
        return lead
    if lead["stage"] != "Qualified":
        raise HTTPException(409, "Qualify the lead before converting it")
    company_id = (matches.companyId if matches else None) or lead["companyId"]
    if company_id:
        company = data(required(db, t.companies, company_id))
    elif lead["companyName"]:
        company = get_or_create(db, t.companies, [t.companies.c.nameKey == lead["companyName"].casefold()], c.Company, {
            "name": lead["companyName"], "industry": lead["industry"], "location": lead["location"],
            "owner": lead["owner"], "status": "Prospect",
        })
    else:
        raise HTTPException(422, "Enter a company name or select a company first")
    selected_contact = matches.contactId if matches else None
    if selected_contact:
        contact = data(required(db, t.contacts, selected_contact))
        if contact["companyId"] != company["id"]:
            raise HTTPException(422, "Choose a contact from the selected company")
    contact_id = selected_contact or (lead["contactId"] if not matches or company["id"] == lead["companyId"] else None)
    if not contact_id and lead["contactName"]:
        values = {
            "name": lead["contactName"], "email": lead["email"], "companyId": company["id"],
            "phone": lead["phone"], "role": lead["jobTitle"],
        }
        if lead["email"]:
            contact = get_or_create(db, t.contacts, [
                t.contacts.c.companyId == company["id"], t.contacts.c.emailKey == lead["email"].casefold(),
            ], c.Contact, values)
        else:
            contact = store(db, t.contacts, c.Contact.model_validate(values).model_dump(mode="json"))
        contact_id = contact["id"]
    if not db.execute(select(t.deals.c.id).where(t.deals.c.leadId == row_id).limit(1)).first():
        deal = c.Deal(name=lead["name"], companyId=company["id"], contactId=contact_id, leadId=row_id, owner=lead["owner"])
        store(db, t.deals, deal.model_dump(mode="json"))
    return store(db, t.leads, {
        **{key: value for key, value in lead.items() if key not in {"id", "createdAt", "updatedAt"}},
        "companyId": company["id"], "contactId": contact_id, "stage": "Converted", "convertedAt": today(),
    }, row_id)


@router.post("/requirements/{row_id}/status")
def move_requirement(row_id: c.Id, payload: c.RequirementMove, user: Actor, db: Db):
    require(user, APPROVE if payload.status == "Approved" else CRM)
    row = data(required(db, t.requirements, row_id, lock=True))
    if payload.status not in transitions.get(row["status"], set()):
        raise HTTPException(409, "This status change is unavailable")
    if payload.status == "Approved" and row.get("dealId"):
        deal = required(db, t.deals, row["dealId"], lock=True)
        if deal["stage"] != "Won":
            raise HTTPException(409, "Mark the linked deal as Won before approval")
    update = {"status": payload.status}
    if payload.status == "Approved":
        update |= {"approvedBy": user.name, "approvedAt": today(), "approvedById": user.id}
    elif payload.status == "Draft":
        update |= {"approvedBy": None, "approvedAt": None, "approvedById": None}
    return store(db, t.requirements, {**{k: v for k, v in row.items() if k not in {"id", "createdAt", "updatedAt"}}, **update}, row_id)


@router.post("/requirements/{row_id}/job")
def draft_job(row_id: c.Id, user: Actor, db: Db):
    require(user, CRM)
    row = data(required(db, t.requirements, row_id, lock=True))
    existing = db.execute(select(t.jobs).where(t.jobs.c.requirementId == row_id)).mappings().one_or_none()
    if existing:
        return linked_job(data(existing))
    if row["status"] != "Approved":
        raise HTTPException(409, "Approve this requirement before creating a job")
    job = c.Job.model_validate({key: row[key] for key in c.Job.model_fields if key in row and key != "status"})
    result = store(db, t.jobs, {**job.model_dump(mode="json"), "requirementId": row_id})
    values = {key: value for key, value in row.items() if key not in {"id", "createdAt", "updatedAt"}}
    store(db, t.requirements, {**values, "status": "Sent to ATS"}, row_id)
    return linked_job(result)


def workspace_settings(db, user):
    return db.execute(select(t.settings.c.details).where(t.settings.c.id == t.WORKSPACE_SETTINGS_ID)).scalar_one_or_none() or {
        "owner": user.name, "monthlyTarget": "0",
    }


@router.put("/crm/settings", response_model=c.WorkspaceSettings)
def save_settings(payload: c.WorkspaceSettings, user: Actor, db: Db):
    require(user, ADMIN)
    values = payload.model_dump(mode="json")
    operation = postgres_insert if db.dialect.name == "postgresql" else sqlite_insert
    db.execute(operation(t.settings).values(id=t.WORKSPACE_SETTINGS_ID, details=values)
               .on_conflict_do_update(index_elements=[t.settings.c.id], set_={"details": values}))
    return values


def crm_jobs(db, *filters):
    linked = (t.jobs.c.requirementId.is_not(None), *filters)
    job_records = rows(db, t.jobs, *linked)
    application_counts = {}
    applications = select(t.applications.c.jobId, t.applications.c.stage, t.applications.c.details).where(
        t.applications.c.jobId.in_(select(t.jobs.c.id).where(*linked)),
    )
    for app in db.execute(applications):
        counts = application_counts.setdefault(app.jobId, Counter())
        counts["applicants"] += 1
        stage = app.details.get("furthestStage", app.stage)
        counts["interviews"] += stage in {"Interview", "Offer", "Hired"}
        counts["offers"] += stage in {"Offer", "Hired"}
        counts["hired"] += app.stage == "Hired"
    return [{**linked_job(job), "progress": {
        key: application_counts.get(job["id"], {}).get(key, 0)
        for key in ("applicants", "interviews", "offers", "hired")
    }} for job in job_records]


@router.get("/crm/workspace")
def workspace(user: Actor, db: Db):
    require(user, CRM)
    return {**{key: visible_rows(db, user, key) for key in list_keys},
            "jobs": crm_jobs(db), "settings": workspace_settings(db, user),
            **({"companyRegistrations": dict(db.execute(select(
                t.company_registrations.c.companyId, t.company_registrations.c.details
            )).all())} if user.role in ADMIN else {})}


@router.get("/crm/company-options")
def company_options(user: Actor, db: Db):
    require(user, CRM | ATS_READ)
    query = select(t.companies.c.id, t.companies.c.name)
    if user.role == "HIRING_MANAGER":
        query = query.where(t.companies.c.id.in_(select(t.jobs.c.companyId).where(t.jobs.c.managerId == user.id)))
    return db.execute(query.order_by(func.lower(t.companies.c.name), t.companies.c.id)).mappings().all()


def sales_data(db, user):
    require(user, CRM)
    return tuple(visible_rows(db, user, key) for key in ("leads", "deals", "activities", "requirements"))


def total_value(records, key="amount"):
    return sum((Decimal(row[key]) for row in records if row.get(key) is not None), Decimal(0))


@router.get("/reports/overview")
def overview(user: Actor, db: Db):
    leads, deals, activities, requirements = sales_data(db, user)
    won = [row for row in deals if row["stage"] == "Won"]
    lost = [row for row in deals if row["stage"] == "Lost"]
    return {
        "totalCompanies": db.scalar(select(func.count()).select_from(t.companies).where(*read_filters(crm_resources["companies"], user))),
        "totalContacts": db.scalar(select(func.count()).select_from(t.contacts).where(*read_filters(crm_resources["contacts"], user))),
        "totalLeads": len(leads), "totalDeals": len(deals),
        "totalActivities": len(activities), "totalRequirements": len(requirements),
        "wonDeals": len(won), "lostDeals": len(lost),
        "totalPipelineValue": total_value(deals),
        "wonRevenue": sum((Decimal(row["agreedAmount"] or row["amount"] or "0") for row in won), Decimal(0)),
        "conversionRate": round(100 * len(won) / (len(won) + len(lost)), 2) if won or lost else 0,
        "leadConversionRate": round(100 * sum(row["stage"] == "Converted" for row in leads) / len(leads), 2) if leads else 0,
    }


def stage_totals(db, user, key):
    counts = visible_counts(db, user, key, crm_resources[key].table.c.stage)
    return [{"stage": stage, "count": count} for stage, count in sorted(counts.items())]


@router.get("/reports/leads-by-stage")
def leads_by_stage(user: Actor, db: Db):
    return stage_totals(db, user, "leads")


@router.get("/reports/deals-by-stage")
def deals_by_stage(user: Actor, db: Db):
    return stage_totals(db, user, "deals")


@router.get("/reports/leads-by-source")
def leads_by_source(user: Actor, db: Db):
    counts = visible_counts(db, user, "leads", lead_source(t.leads))
    return ordered_groups(counts, (*LEAD_SOURCES, "Unspecified"), "source")


def activity_counts(db, user, day):
    counts = visible_counts(db, user, "activities", followup_bucket(t.activities, day))
    completed = counts.pop(None, 0)
    pending = sum(counts.values())
    return {
        "asOf": day.isoformat(),
        "totalActivities": pending + completed,
        "completedActivities": completed,
        "pendingActivities": pending,
        "overdueFollowUps": counts.get("Overdue", 0),
        "followUpGroups": ordered_groups(counts, FOLLOWUP_GROUPS, "group"),
    }


@router.get("/crm/dashboard-summary")
def dashboard_summary(user: Actor, db: Db, as_of: date | None = None):
    """All visible dashboard records, using the same bucket keys as list filters."""
    require(user, CRM)
    day = report_date(user, as_of)
    deals = visible_counts(db, user, "deals", t.deals.c.stage)
    sources = leads_by_source(user, db)
    activities = activity_counts(db, user, day)
    return {
        "asOf": day.isoformat(),
        "totalDeals": sum(deals.values()),
        "dealStages": ordered_groups(deals, DEAL_STAGES, "stage"),
        "totalLeads": sum(row["count"] for row in sources),
        "leadSources": sources,
        "totalPendingFollowUps": activities["pendingActivities"],
        "followUpGroups": activities["followUpGroups"],
    }


@router.get("/reports/pipeline")
def pipeline(user: Actor, db: Db):
    require(user, CRM)
    groups = {}
    for deal in visible_rows(db, user, "deals"):
        group = groups.setdefault(deal["stage"], {"stage": deal["stage"], "dealCount": 0, "totalValue": Decimal(0), "weightedValue": Decimal(0)})
        amount = Decimal(deal["amount"] or "0")
        group["dealCount"] += 1
        group["totalValue"] += amount
        group["weightedValue"] += amount * (deal["probability"] or 0) / 100
    return list(groups.values())


@router.get("/reports/activities")
def activity_report(user: Actor, db: Db, as_of: date | None = None):
    require(user, CRM)
    return activity_counts(db, user, report_date(user, as_of))


@router.get("/reports/hiring")
def hiring_report(user: Actor, db: Db):
    require(user, CRM)
    requirements = visible_rows(db, user, "requirements")
    return {
        "totalRequirements": len(requirements), "totalOpenings": sum(row["openings"] for row in requirements),
        "requirementsByStatus": Counter(row["status"] for row in requirements), "linkedToATS": len(crm_jobs(db)),
    }


@legacy.get("/companies", deprecated=True)
def legacy_companies(user: Actor, db: Db):
    require(user, CRM)
    return company_options(user, db)


@legacy.get("/leads", deprecated=True)
def legacy_leads(user: Actor, db: Db):
    require(user, CRM)
    return rows(db, t.leads)


@legacy.post("/leads", deprecated=True, status_code=201)
def legacy_lead(payload: c.Lead, user: Actor, db: Db):
    require(user, CRM)
    values = payload.model_dump(mode="json")
    lead_rules(db, user, values, None)
    return store(db, t.leads, values)


PENDING_ACTIVITY = ("Open", "In Progress")
CLOSED_DEAL = ("Won", "Lost")


def detail(table, key):
    return table.c.details[key].as_string()


def company_section(db, table, company_id, order, page_number, limit, *filters):
    conditions = (table.c.companyId == company_id, *filters)
    total = db.execute(select(func.count()).select_from(table).where(*conditions)).scalar_one()
    result = db.execute(
        select(table).where(*conditions).order_by(*order, table.c.id).offset((page_number - 1) * limit).limit(limit)
    ).mappings()
    return {"items": [data(row) for row in result], "page": page_number, "pageSize": limit, "total": total}


def company_names(db, table, company_id, ids):
    ids = {value for value in ids if value}
    if not ids:
        return {}
    query = select(table.c.id, table.c.name).where(table.c.companyId == company_id, table.c.id.in_(ids))
    return {row.id: row.name for row in db.execute(query)}


def amount_of(value):
    return Decimal(str(value)) if value not in (None, "") else Decimal(0)


def deal_summary(db, company_id):
    query = select(t.deals.c.stage, detail(t.deals, "amount"), detail(t.deals, "agreedAmount"), detail(t.deals, "probability"))
    summary = {key: Decimal(0) for key in ("totalValue", "openValue", "weightedValue", "wonValue")}
    counts = Counter()
    for stage, amount, agreed, probability in db.execute(query.where(t.deals.c.companyId == company_id)):
        value = amount_of(amount)
        counts[stage] += 1
        summary["totalValue"] += value
        if stage == "Won":
            summary["wonValue"] += amount_of(agreed) if agreed not in (None, "") else value
        elif stage != "Lost":
            summary["openValue"] += value
            summary["weightedValue"] += value * int(probability or 0) / 100
    return {**summary, "total": counts.total(), "open": counts.total() - counts["Won"] - counts["Lost"],
            "won": counts["Won"], "lost": counts["Lost"], "byStage": dict(counts)}


@router.get("/companies/{company_id}/overview")
def company_overview(
    company_id: c.Id, user: Actor, db: Db,
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
    contacts_page: Annotated[int, Query(alias="contactsPage", ge=1, le=1_000_000)] = 1,
    deals_page: Annotated[int, Query(alias="dealsPage", ge=1, le=1_000_000)] = 1,
    requirements_page: Annotated[int, Query(alias="requirementsPage", ge=1, le=1_000_000)] = 1,
    activities_page: Annotated[int, Query(alias="activitiesPage", ge=1, le=1_000_000)] = 1,
    follow_ups_page: Annotated[int, Query(alias="followUpsPage", ge=1, le=1_000_000)] = 1,
    reference_date: Annotated[date | None, Query(alias="today")] = None,
):
    require(user, CRM)
    company = data(required(db, t.companies, company_id))
    current = (reference_date or datetime.now(UTC).date()).isoformat()

    contacts = company_section(db, t.contacts, company_id, (
        (detail(t.contacts, "primary") == "Yes").desc().nulls_last(), func.lower(t.contacts.c.name),
    ), contacts_page, limit)
    decision_makers = db.execute(select(func.count()).select_from(t.contacts).where(
        t.contacts.c.companyId == company_id, detail(t.contacts, "decisionMaker") == "Yes",
    )).scalar_one()

    deals = company_section(db, t.deals, company_id, (
        t.deals.c.stage.in_(CLOSED_DEAL), t.deals.c.createdAt.desc(),
    ), deals_page, limit)

    requirements = company_section(db, t.requirements, company_id, (t.requirements.c.createdAt.desc(),), requirements_page, limit)
    by_status = dict(db.execute(select(t.requirements.c.status, func.count()).where(
        t.requirements.c.companyId == company_id).group_by(t.requirements.c.status)).all())
    active_openings = db.execute(select(func.coalesce(func.sum(t.requirements.c.openings), 0)).where(
        t.requirements.c.companyId == company_id, t.requirements.c.status != "Cancelled")).scalar_one()
    jobs = crm_jobs(db, t.jobs.c.companyId == company_id)
    job_for = {job["requirementId"]: job for job in jobs}
    for row in requirements["items"]:
        row["job"] = job_for.get(row["id"])

    pending = (t.activities.c.status.in_(PENDING_ACTIVITY),)
    due = detail(t.activities, "dueDate")
    follow_ups = company_section(db, t.activities, company_id, (
        due.is_(None), due, detail(t.activities, "dueTime").nulls_first(), t.activities.c.createdAt,
    ), follow_ups_page, limit, *pending)
    recent = company_section(db, t.activities, company_id, (
        detail(t.activities, "completedAt").desc().nulls_last(), t.activities.c.updatedAt.desc(),
    ), activities_page, limit, t.activities.c.status == "Done")
    next_follow_up = db.execute(select(t.activities).where(
        t.activities.c.companyId == company_id, *pending, due.is_not(None), due >= current,
    ).order_by(due, detail(t.activities, "dueTime").nulls_first(), t.activities.c.createdAt, t.activities.c.id).limit(1)).mappings().first()
    next_follow_up = data(next_follow_up) if next_follow_up else None
    due_dates = db.execute(select(due).where(t.activities.c.companyId == company_id, *pending)).scalars().all()

    activity_rows = [*follow_ups["items"], *recent["items"], *([next_follow_up] if next_follow_up else [])]
    linked = [*activity_rows, *deals["items"], *requirements["items"]]
    contact_names = company_names(db, t.contacts, company_id, (row.get("contactId") for row in linked))
    deal_names = company_names(db, t.deals, company_id, (row.get("dealId") for row in [*activity_rows, *requirements["items"]]))
    for row in linked:
        row["contactName"] = contact_names.get(row.get("contactId"))
        if "dealId" in row:
            row["dealName"] = deal_names.get(row.get("dealId"))

    return {
        "company": company,
        "contacts": {**contacts, "decisionMakers": decision_makers},
        "deals": {**deals, "summary": deal_summary(db, company_id)},
        "requirements": {**requirements, "summary": {
            "total": sum(by_status.values()), "active": sum(by_status.values()) - by_status.get("Cancelled", 0),
            "openings": active_openings, "byStatus": by_status, "linkedJobs": len(jobs),
            "hired": sum(job["progress"]["hired"] for job in jobs),
        }},
        "followUps": {**follow_ups, "summary": {
            "pending": len(due_dates), "unscheduled": sum(value is None for value in due_dates),
            "overdue": sum(value is not None and value < current for value in due_dates),
        }},
        "recentActivities": recent,
        "nextFollowUp": next_follow_up,
        "today": current,
    }


