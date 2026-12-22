"""Shared CRM dashboard bucket definitions and SQL expressions."""

from datetime import UTC, date, datetime
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import case, func, select


DEAL_STAGES = ("Discovery", "Qualified", "Proposal Sent", "Negotiation", "Won", "Lost")
LEAD_SOURCES = ("Website", "LinkedIn", "Referral", "Cold Call", "Paid Ads", "Email Campaign", "Other")
FOLLOWUP_GROUPS = ("Overdue", "Today", "Upcoming", "Unscheduled")
FollowupFilter = Literal["", "Overdue", "Today", "Upcoming", "Unscheduled"]


def report_date(user, as_of: date | None = None) -> date:
    """Use the explicitly selected calendar day, otherwise the viewer's timezone."""
    if as_of is not None:
        return as_of
    try:
        timezone = ZoneInfo(user.timezone)
    except (ZoneInfoNotFoundError, ValueError):
        timezone = UTC
    return datetime.now(timezone).date()


def lead_source(table):
    """Empty/absent sources share a bucket; custom sources stay distinct."""
    return func.coalesce(func.nullif(table.c.details["source"].as_string(), ""), "Unspecified")


def followup_bucket(table, as_of: date):
    """All non-Done activities, exclusively bucketed by dueDate (not reminder)."""
    due = func.nullif(table.c.details["dueDate"].as_string(), "")
    day = as_of.isoformat()
    return case(
        (table.c.status == "Done", None),
        (due.is_(None), "Unscheduled"),
        (due < day, "Overdue"),
        (due == day, "Today"),
        else_="Upcoming",
    )


def grouped_counts(db, table, expression, filters=()):
    """Count all matching rows, regardless of list pagination or sort order."""
    bucket = expression.label("bucket")
    query = (
        select(bucket, func.count())
        .select_from(table)
        .where(*filters)
        .group_by("bucket")
    )
    return dict(db.execute(query).all())


def ordered_groups(counts, defaults, key):
    """Include zero-count defaults and retain any custom labels."""
    labels = (*defaults, *sorted(set(counts) - set(defaults)))
    return [{key: label, "count": counts.get(label, 0)} for label in labels]
