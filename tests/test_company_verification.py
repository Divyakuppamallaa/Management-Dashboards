"""Synthetic manual review tests; no external verification service is called."""
from test_platform import database, expect, login, platform

REGISTRATIONS = "/api/crm/company-registrations/"
VERIFICATIONS = "/api/crm/company-verifications/"
CIN_VERIFICATIONS = "/api/crm/cin-verifications/"
IDS = {"gstin": "27ABCDE1234F1Z5", "cin": "U72900KA2020PTC123456", "registeredName": "Example Company"}


def create_company(client, name="Verification Company", registration=None):
    return expect(client.post(REGISTRATIONS, json={
        "company": {"name": name},
        "registration": IDS if registration is None else registration,
    }), 201)


def request_review(client, path, identifier, version):
    return expect(client.post(path + "/request", json={
        "identifierType": identifier, "registrationVersion": version,
    }), 201)


def review_body(request_id, decision="Verified"):
    return {
        "requestId": request_id, "decision": decision,
        "source": "Synthetic authorized registry test",
        "reference": "TEST-ONLY-001", "registryName": "Example Company",
        "notes": "Synthetic test observation; no real registry lookup was performed.",
        "attested": True,
    }


def test_company_verification_manual_workflow_and_permissions(platform):
    _app, client, members = platform
    login(client, members["ADMIN"])
    company = create_company(client)
    path = VERIFICATIONS + company["id"]
    initial = expect(client.get(path), 200)
    assert initial["overallStatus"] == "Pending"
    assert initial["total"] == 0
    assert initial["registrationVersion"] == 1
    assert [row["identifierType"] for row in initial["identifiers"]] == ["GSTIN", "CIN"]

    request = request_review(client, path, "GSTIN", 1)
    assert request["status"] == "Pending" and request["method"] == "Manual"
    expect(client.post(path + "/request", json={"identifierType": "GSTIN", "registrationVersion": 1}), 409)
    invalid = review_body(request["id"])
    expect(client.post(path + "/review", json={**invalid, "attested": False}), 422)
    expect(client.post(path + "/review", json={**invalid, "registryName": None}), 422)
    expect(client.post(path + "/review", json={**invalid, "reference": None}), 422)
    expect(client.post(path + "/review", json={**invalid, "notes": " "}), 422)

    login(client, members["CRM_USER"])
    expect(client.get(path), 403)
    expect(client.post(path + "/request", json={"identifierType": "GSTIN", "registrationVersion": 1}), 403)
    expect(client.post(path + "/review", json=invalid), 403)
    login(client, members["SUPER_ADMIN"])
    decided = expect(client.post(path + "/review", json=invalid), 201)
    assert decided["status"] == "Verified" and decided["attested"]
    assert decided["actorName"] == members["SUPER_ADMIN"]["name"]
    assert decided["reference"] == "TEST-ONLY-001"
    expect(client.post(path + "/review", json=invalid), 409)
    assert expect(client.get(path), 200)["overallStatus"] == "Pending"

    # The combined endpoint must not create a second CIN review.
    expect(client.post(path + "/request", json={
        "identifierType": "CIN",
        "registrationVersion": 1,
    }), 422)

    retry = request_review(client, path, "GSTIN", 1)
    expect(client.post(path + "/review", json=review_body(retry["id"], "Failed")), 201)
    assert expect(client.get(path), 200)["overallStatus"] == "Failed"

    retry = request_review(client, path, "GSTIN", 1)
    expect(client.post(path + "/review", json=review_body(retry["id"], "Rejected")), 201)
    assert expect(client.get(path), 200)["overallStatus"] == "Rejected"

    retry = request_review(client, path, "GSTIN", 1)
    expect(client.post(path + "/review", json=review_body(retry["id"])), 201)

    cin_path = CIN_VERIFICATIONS + company["id"]

    def record_cin(lookup, registry_name=None, registry_status=None):
        saved = expect(client.get(cin_path), 200)
        return expect(client.post(cin_path + "/review", json={
            "cin": saved["cin"],
            "expectedVersion": saved["version"],
            "expectedCompanyName": saved["companyName"],
            "lookup": lookup,
            "registryName": registry_name,
            "registryStatus": registry_status,
            "notes": "Synthetic test only; no real MCA lookup.",
            "attested": True,
        }), 200)

    record_cin("Unavailable")
    assert expect(client.get(path), 200)["overallStatus"] == "Failed"

    record_cin("Found", "Different company", "Active")
    assert expect(client.get(path), 200)["overallStatus"] == "Pending"

    record_cin("Found", company["name"], "Active")
    assert expect(client.get(path), 200)["cinVerification"]["status"] == "Manually matched"

    final = expect(client.get(path, params={"limit": 2}), 200)
    assert final["overallStatus"] == "Verified"
    assert final["total"] == 8 and len(final["history"]) == 2
    assert final["history"][0]["sequence"] > final["history"][1]["sequence"]
    assert final["history"][0]["method"] == "Manual"
    second_page = expect(client.get(path, params={"page": 2, "limit": 2}), 200)
    assert second_page["history"][0]["sequence"] < final["history"][-1]["sequence"]


def test_company_verification_stale_registration_and_request_boundary(platform):
    _app, client, members = platform
    login(client, members["ADMIN"])
    company = create_company(client)
    path = VERIFICATIONS + company["id"]
    other = create_company(client, "Other company", {})
    other_path = VERIFICATIONS + other["id"]

    expect(client.post(other_path + "/request", json={"identifierType": "GSTIN", "registrationVersion": 1}), 409)
    request = request_review(client, path, "GSTIN", 1)
    expect(client.post(other_path + "/review", json=review_body(request["id"])), 404)
    expect(client.post(path + "/review", json=review_body(request["id"])), 201)

    # An ordinary company name edit with identical registration data
    # must not invalidate a verified registration.
    detail = REGISTRATIONS + company["id"]
    expect(client.put(detail, json={"company": {"name": "New display name"}, "registration": IDS}), 200)
    same = expect(client.get(path), 200)
    assert same["registrationVersion"] == 1 and same["identifiers"][0]["status"] == "Verified"

    pending_request = request_review(client, path, "GSTIN", 1)

    # Registration edits invalidate previous GSTIN decisions and requests.
    changed = {**IDS, "registeredName": "Updated registered name"}
    expect(client.put(detail, json={"company": {"name": "New display name"}, "registration": changed}), 200)
    view = expect(client.get(path), 200)
    assert view["registrationVersion"] == 2
    assert view["overallStatus"] == "Pending"
    assert all(item["latest"] is None for item in view["identifiers"])
    assert all(not entry["currentRegistration"] for entry in view["history"])
    expect(client.post(path + "/review", json=review_body(pending_request["id"])), 409)
    expect(client.post(path + "/request", json={"identifierType": "GSTIN", "registrationVersion": 1}), 409)

    # Restoring old details does not resurrect an old approval.
    expect(client.put(detail, json={"company": {"name": "New display name"}, "registration": IDS}), 200)
    view = expect(client.get(path), 200)
    assert view["registrationVersion"] == 3
    assert view["overallStatus"] == "Pending" and view["identifiers"][0]["latest"] is None
    request_review(client, path, "GSTIN", 3)
    assert expect(client.get(path), 200)["total"] == 4

    expect(client.delete("/api/companies/" + company["id"]), 204)
    expect(client.get(path), 404)


def test_company_verification_cin_edit_invalidation(platform):
    _app, client, members = platform
    login(client, members["ADMIN"])

    company = create_company(client)
    path = VERIFICATIONS + company["id"]
    cin_path = CIN_VERIFICATIONS + company["id"]

    request = request_review(client, path, "GSTIN", 1)
    expect(client.post(path + "/review", json=review_body(request["id"])), 201)

    for version, cin in [
        (2, "U72900KA2020PTC123457"),
        (3, IDS["cin"]),
    ]:
        current = expect(client.get(cin_path), 200)

        expect(client.put(cin_path + "/cin", json={
            "cin": cin,
            "expectedVersion": current["version"],
        }), 200)

        view = expect(client.get(path), 200)

        assert view["registrationVersion"] == version
        assert view["identifiers"][0]["status"] == "Pending"
        assert view["identifiers"][0]["latest"] is None
        assert all(not item["currentRegistration"] for item in view["history"])
        assert view["overallStatus"] == "Pending"
