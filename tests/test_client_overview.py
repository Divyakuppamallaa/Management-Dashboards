from decimal import Decimal
from uuid import uuid4

from test_platform import database, expect, login, platform


TODAY = "2026-06-15"


def overview(client, company, **params):
    return expect(client.get(f"/api/companies/{company['id']}/overview", params={"today": TODAY, **params}), 200)


def ids(section):
    return [row["id"] for row in section["items"]]


def add(client, collection, company, **values):
    return expect(client.post(f"/api/{collection}/", json={"companyId": company["id"], **values}), 201)


def requirement(client, company, name, **values):
    return add(client, "requirements", company, name=name, owner="Recruiting", department="Engineering",
               description="Build the product", **values)


def activity(client, company, name, status="Open", **values):
    row = add(client, "activities", company, name=name, **values)
    if status != "Open":
        row = expect(client.put(f"/api/activities/{row['id']}", json={"status": status}), 200)
    return row


def test_client_overview_with_many_records_and_isolation(platform):
    _, client, members = platform
    login(client, members["CRM_USER"])
    acme = expect(client.post("/api/companies/", json={"name": "Acme Staffing", "industry": "Software"}), 201)
    other = expect(client.post("/api/companies/", json={"name": "Other Client"}), 201)

    zed = add(client, "contacts", acme, name="Zed Buyer", email="zed@acme.example", decisionMaker="Yes")
    primary = add(client, "contacts", acme, name="Yara Primary", primary="Yes")
    add(client, "contacts", acme, name="Adam Analyst")
    other_contact = add(client, "contacts", other, name="Outsider")

    won = add(client, "deals", acme, name="Retained search", amount="1000.00", agreedAmount="900.00", stage="Won")
    open_deal = add(client, "deals", acme, name="Expansion", amount="2000.00", probability=50, contactId=primary["id"])
    add(client, "deals", acme, name="Lost bid", amount="500.00", stage="Lost", lostReason="Budget")
    add(client, "deals", acme, name="Unpriced", stage="Discovery")
    add(client, "deals", other, name="Other deal", amount="99999.00")

    first = requirement(client, acme, "Backend engineer", openings=3, dealId=open_deal["id"])
    requirement(client, acme, "Designer", openings=2)
    cancelled = requirement(client, acme, "Cancelled role", openings=5)
    expect(client.post(f"/api/requirements/{cancelled['id']}/status", json={"status": "Cancelled"}), 200)
    requirement(client, other, "Other role", openings=7)

    later = activity(client, acme, "Later call", dueDate="2026-06-20", contactId=zed["id"])
    soon = activity(client, acme, "Soon meeting", status="In Progress", dueDate="2026-06-16", dueTime="09:30")
    activity(client, acme, "Overdue task", dueDate="2026-06-01")
    activity(client, acme, "Unscheduled task")
    done = activity(client, acme, "Closed call", status="Done", dueDate="2026-06-15", dealId=open_deal["id"])
    activity(client, other, "Other follow-up", dueDate="2026-06-15")

    result = overview(client, acme)
    assert result["company"]["id"] == acme["id"] and result["company"]["industry"] == "Software"

    contacts = result["contacts"]
    assert contacts["total"] == 3 and contacts["decisionMakers"] == 1
    assert ids(contacts)[0] == primary["id"]
    assert [row["name"] for row in contacts["items"][1:]] == ["Adam Analyst", "Zed Buyer"]
    assert other_contact["id"] not in ids(contacts)

    deals = result["deals"]
    assert deals["total"] == 4 and {row["companyId"] for row in deals["items"]} == {acme["id"]}
    assert [row["stage"] in {"Won", "Lost"} for row in deals["items"]] == [False, False, True, True]
    assert next(row for row in deals["items"] if row["id"] == open_deal["id"])["contactName"] == "Yara Primary"
    summary = deals["summary"]
    assert (summary["total"], summary["open"], summary["won"], summary["lost"]) == (4, 2, 1, 1)
    assert Decimal(str(summary["openValue"])) == Decimal("2000")
    assert Decimal(str(summary["weightedValue"])) == Decimal("1000")
    assert Decimal(str(summary["wonValue"])) == Decimal("900")
    assert Decimal(str(summary["totalValue"])) == Decimal("3500")
    assert won["id"] in ids(deals)

    requirements = result["requirements"]
    assert requirements["total"] == 3
    assert requirements["summary"] | {"byStatus": None} == {
        "total": 3, "active": 2, "openings": 5, "byStatus": None, "linkedJobs": 0, "hired": 0,
    }
    assert requirements["summary"]["byStatus"] == {"Draft": 2, "Cancelled": 1}
    backend_role = next(row for row in requirements["items"] if row["id"] == first["id"])
    assert backend_role["dealName"] == "Expansion" and backend_role["job"] is None

    follow_ups = result["followUps"]
    assert follow_ups["summary"] == {"pending": 4, "unscheduled": 1, "overdue": 1}
    assert [row["name"] for row in follow_ups["items"]] == ["Overdue task", "Soon meeting", "Later call", "Unscheduled task"]
    assert result["nextFollowUp"]["id"] == soon["id"]
    assert result["recentActivities"]["total"] == 1
    recent = result["recentActivities"]["items"][0]
    assert recent["id"] == done["id"] and recent["completedAt"] and recent["dealName"] == "Expansion"
    assert next(row for row in follow_ups["items"] if row["id"] == later["id"])["contactName"] == "Zed Buyer"

    # Each section pages independently, and summaries always cover every record.
    paged = overview(client, acme, limit=2, contactsPage=2, followUpsPage=2)
    assert paged["contacts"]["pageSize"] == 2 and paged["contacts"]["page"] == 2
    assert ids(paged["contacts"]) == [zed["id"]]
    assert ids(paged["deals"]) == ids(deals)[:2]
    assert [row["name"] for row in paged["followUps"]["items"]] == ["Later call", "Unscheduled task"]
    assert paged["deals"]["summary"] == summary
    seen = [row for n in (1, 2, 3, 4) for row in ids(overview(client, acme, limit=1, contactsPage=n)["contacts"])]
    assert sorted(seen) == sorted(ids(contacts)), "pages never repeat or skip a contact"

    isolated = overview(client, other)
    assert [row["name"] for row in isolated["contacts"]["items"]] == ["Outsider"]
    assert [row["name"] for row in isolated["deals"]["items"]] == ["Other deal"]
    assert [row["name"] for row in isolated["requirements"]["items"]] == ["Other role"]
    assert isolated["requirements"]["summary"]["openings"] == 7
    assert isolated["nextFollowUp"]["name"] == "Other follow-up"
    assert isolated["recentActivities"]["total"] == 0


def test_client_overview_empty_partial_and_follow_up_rules(platform):
    _, client, members = platform
    login(client, members["ADMIN"])
    empty = expect(client.post("/api/companies/", json={"name": "Quiet Client"}), 201)
    result = overview(client, empty)
    assert result["company"]["name"] == "Quiet Client"
    for key in ("contacts", "deals", "requirements", "followUps", "recentActivities"):
        assert result[key]["items"] == [] and result[key]["total"] == 0
    assert result["nextFollowUp"] is None
    assert result["followUps"]["summary"] == {"pending": 0, "unscheduled": 0, "overdue": 0}
    assert result["deals"]["summary"]["openValue"] == 0 and result["requirements"]["summary"]["openings"] == 0

    partial = expect(client.post("/api/companies/", json={"name": "Partial Client"}), 201)
    add(client, "contacts", partial, name="Only Contact")
    activity(client, partial, "Completed follow-up", status="Done", dueDate="2026-07-01")
    activity(client, partial, "Past follow-up", dueDate="2026-06-14")
    result = overview(client, partial)
    assert result["contacts"]["total"] == 1 and result["deals"]["total"] == 0 and result["requirements"]["total"] == 0
    assert result["nextFollowUp"] is None, "completed and overdue activities are never the next upcoming follow-up"
    assert result["followUps"]["summary"]["overdue"] == 1
    upcoming = activity(client, partial, "Today follow-up", dueDate=TODAY)
    assert overview(client, partial)["nextFollowUp"]["id"] == upcoming["id"]
    expect(client.put(f"/api/activities/{upcoming['id']}", json={"status": "Done"}), 200)
    assert overview(client, partial)["nextFollowUp"] is None


def test_client_overview_access_and_validation(platform):
    _, client, members = platform
    login(client, members["CRM_USER"])
    company = expect(client.post("/api/companies/", json={"name": "Private Client"}), 201)
    url = f"/api/companies/{company['id']}/overview"
    expect(client.get(f"/api/companies/{uuid4()}/overview"), 404)
    expect(client.get("/api/companies/not-a-uuid/overview"), 422)
    expect(client.get(url, params={"limit": 101}), 422)
    expect(client.get(url, params={"dealsPage": 0}), 422)
    expect(client.get(url), 200)
    for role in ("RECRUITER", "HIRING_MANAGER"):
        login(client, members[role])
        expect(client.get(url), 403)
    expect(client.post("/api/auth/logout"), 204)
    expect(client.get(url), 401)
