import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import MetaData, Table, Uuid, create_engine, func, inspect, select, text, update
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError

from backend import local_setup
from backend.auth import new_user
from backend.config import Settings
from backend.db import build_engine
from backend.main import create_app
from backend.schema import APP_SCHEMAS, WORKSPACE_SETTINGS_ID, companies, jobs, metadata, reset_tokens, sessions, users


PASSWORD = "test-only HireFlow password"
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def database(tmp_path):
    testing_postgres = os.getenv("HIREFLOW_TEST_DATABASE_URL")
    if not testing_postgres:
        yield f"sqlite:///{(tmp_path / 'test.sqlite3').as_posix()}"
        return
    url = make_url(testing_postgres)
    assert url.get_backend_name() == "postgresql"
    database_name = f"hireflow_test_{uuid4().hex}"
    engine = create_engine(url, isolation_level="AUTOCOMMIT")
    with engine.connect() as db:
        db.exec_driver_sql(f'CREATE DATABASE "{database_name}"')
    try:
        yield url.set(database=database_name).render_as_string(hide_password=False)
    finally:
        with engine.connect() as db:
            db.exec_driver_sql(f'DROP DATABASE "{database_name}"')
        engine.dispose()


@pytest.fixture
def platform(database, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", database)
    config = Config(str(ROOT / "database" / "alembic.ini"))
    command.upgrade(config, "head")
    app = create_app(Settings(database_url=database, smtp_host="smtp.example.com", mail_from="hireflow@example.com"))
    members = {}
    with app.state.engine.begin() as db:
        for role in ("SUPER_ADMIN", "ADMIN", "CRM_USER", "RECRUITER", "HIRING_MANAGER"):
            row = new_user(db, role=role, name=role, email=f"{role.lower()}@example.com", password=PASSWORD)
            members[role] = row
    with TestClient(app) as client:
        yield app, client, members


def login(client, member):
    result = client.post("/api/auth/login", json={"email": member["email"], "password": PASSWORD})
    assert result.status_code == 200, result.text
    assert result.json()["role"] == member["role"]
    assert "HttpOnly" in result.headers["set-cookie"]
    assert "passwordHash" not in result.json()


def expect(response, status):
    assert response.status_code == status, response.text
    return response.json() if status != 204 else None


def test_local_initialize_respects_database_environment(tmp_path, monkeypatch):
    monkeypatch.setattr(local_setup, "ROOT", tmp_path)
    monkeypatch.setattr(local_setup, "RUNTIME", tmp_path / ".hireflow-local")
    monkeypatch.setattr(local_setup, "ENV", tmp_path / "backend" / ".env")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("DB_HOST", "configured.example.com")

    with pytest.raises(SystemExit, match="database configuration or local data already exists"):
        local_setup.initialize(tmp_path / "pg-bin", 55432)

    assert not list(tmp_path.iterdir())


def test_auth_and_access(platform, monkeypatch):
    app, client, members = platform
    assert client.get("/health").json()["status"] == "ok"
    assert client.get("/ready").status_code == 200
    expect(client.get("/api/auth/me"), 401)
    expect(client.get("/api/companies/"), 401)
    expect(client.post("/api/auth/login", json={"email": "nobody@example.com", "password": PASSWORD}), 401)
    login(client, members["CRM_USER"])
    assert expect(client.get("/api/auth/me"), 200)["id"] == members["CRM_USER"]["id"]
    expect(client.get("/api/users"), 403)
    expect(client.get("/api/ats/jobs/"), 403)
    expect(client.post("/api/companies/", json={"name": "Rejected origin"}, headers={"Origin": "https://example.org"}), 403)
    expect(client.put("/api/auth/preferences", json={"timezone": "Asia/Kolkata", "notify": False}), 200)
    expect(client.post("/api/auth/logout"), 204)
    expect(client.get("/api/auth/me"), 401)

    mailed = []
    monkeypatch.setattr("backend.auth.send_link", lambda _settings, recipient, token, **_: mailed.append((recipient, token)))
    login(client, members["SUPER_ADMIN"])
    assert {member["id"] for member in expect(client.get("/api/users"), 200)} == {
        member["id"] for member in members.values()
    }
    invited = expect(client.post("/api/users", json={"email": "new@example.com", "name": "New Hire", "role": "RECRUITER"}), 201)
    _, invitation = mailed[-1]
    expect(client.post("/api/auth/reset-password", json={"token": invitation, "password": PASSWORD}), 204)
    expect(client.post("/api/auth/reset-password", json={"token": invitation, "password": PASSWORD}), 400)
    login(client, invited)
    expect(client.post("/api/auth/forgot-password", json={"email": invited["email"]}), 202)
    expect(client.post("/api/auth/forgot-password", json={"email": "missing@example.com"}), 202)
    _, reset = mailed[-1]
    expect(client.post("/api/auth/reset-password", json={"token": reset, "password": "changed test password only"}), 204)
    expect(client.get("/api/auth/me"), 401)
    login(client, members["ADMIN"])
    expect(client.put(f"/api/users/{members['SUPER_ADMIN']['id']}", json={"role": "CRM_USER", "active": False}), 403)
    expect(client.put(f"/api/users/{invited['id']}", json={"role": "CRM_USER", "active": False}), 200)
    expect(client.post("/api/auth/login", json={"email": invited["email"], "password": "changed test password only"}), 401)
    assert app.openapi()["components"]["securitySchemes"]


def test_user_access_persists_and_revokes_inactive_sessions(platform):
    app, client, members = platform
    subject = members["RECRUITER"]
    path = f"/api/users/{subject['id']}"
    login(client, members["ADMIN"])
    with TestClient(app) as subject_client:
        login(subject_client, subject)
        changed = expect(client.put(path, json={"role": "HIRING_MANAGER", "active": False}), 200)
        refreshed = next(row for row in expect(client.get("/api/users"), 200) if row["id"] == subject["id"])
        assert changed == refreshed
        assert (refreshed["role"], refreshed["active"]) == ("HIRING_MANAGER", False)
        expect(subject_client.get("/api/ats/jobs/"), 401)
        expect(subject_client.post("/api/auth/login", json={"email": subject["email"], "password": PASSWORD}), 401)

        expect(client.put(path, json={"role": "HIRING_MANAGER", "active": True}), 200)
        expect(subject_client.get("/api/auth/me"), 401)
        login(subject_client, {**subject, "role": "HIRING_MANAGER"})
        expect(subject_client.get("/api/ats/jobs/"), 200)
        expect(subject_client.get("/api/users"), 403)


def test_user_deletion_revokes_credentials_and_preserves_recruitment(platform, monkeypatch):
    app, client, members = platform
    subject = members["RECRUITER"]
    path = f"/api/users/{subject['id']}"
    mailed = []
    monkeypatch.setattr("backend.auth.send_link", lambda _settings, _recipient, token, **_: mailed.append(token))
    login(client, members["ADMIN"])
    invitation = {"email": subject["email"].upper(), "name": "Replacement Recruiter", "role": "CRM_USER"}
    duplicate = expect(client.post("/api/users", json=invitation), 409)
    assert duplicate["detail"] == "An existing account already uses this email"
    assert not mailed
    company = expect(client.post("/api/companies/", json={"name": "Retention client"}), 201)
    with TestClient(app) as subject_client:
        login(subject_client, subject)
        job = expect(subject_client.post("/api/ats/jobs/", json={
            "name": "Retained assignment", "companyId": company["id"], "status": "Active",
        }), 201)
        candidate = expect(subject_client.post("/api/ats/candidates/", json={"name": "Retained applicant"}), 201)
        application = expect(subject_client.post("/api/ats/applications", json={
            "candidateId": candidate["id"], "jobId": job["id"],
        }), 201)
        start = datetime.now(UTC) + timedelta(days=2)
        interview = expect(subject_client.post("/api/ats/interviews/", json={
            "applicationId": application["id"], "interviewerId": subject["id"],
            "startsAt": start.isoformat(), "endsAt": (start + timedelta(minutes=30)).isoformat(),
        }), 201)
        expect(subject_client.post("/api/auth/forgot-password", json={"email": subject["email"]}), 202)

        expect(client.delete(path), 204)
        assert subject["id"] not in {row["id"] for row in expect(client.get("/api/users"), 200)}
        expect(client.delete(path), 404)
        expect(client.put(path, json={"role": "RECRUITER", "active": True}), 404)
        expect(subject_client.get("/api/auth/me"), 401)
        expect(subject_client.post("/api/auth/login", json={"email": subject["email"], "password": PASSWORD}), 401)
        expect(subject_client.post("/api/auth/reset-password", json={"token": mailed[0], "password": PASSWORD}), 400)

        reinvited = expect(client.post("/api/users", json=invitation), 201)
        assert reinvited["id"] != subject["id"] and reinvited["email"] == subject["email"]
        expect(subject_client.post("/api/auth/login", json={"email": subject["email"], "password": PASSWORD}), 401)
        replacement_password = "replacement test-only password"
        expect(subject_client.post("/api/auth/register", json={"token": mailed[1], "password": replacement_password}), 204)
        signed_in = expect(subject_client.post("/api/auth/login", json={
            "email": reinvited["email"], "password": replacement_password,
        }), 200)
        assert signed_in["id"] == reinvited["id"] and signed_in["role"] == "CRM_USER"

    job_path = f"/api/ats/jobs/{job['id']}"
    saved = expect(client.put(job_path, json={"notes": "Updated after account deletion"}), 200)
    assert saved["recruiterId"] == subject["id"]
    expect(client.post("/api/ats/jobs/", json={
        "name": "Invalid assignment", "companyId": company["id"], "recruiterId": subject["id"],
    }), 422)
    saved_interview = expect(client.put(f"/api/ats/interviews/{interview['id']}", json={"notes": "History retained"}), 200)
    assert saved_interview["interviewerId"] == subject["id"]
    history = expect(client.get(f"/api/ats/applications/{application['id']}/history"), 200)
    assert history[0]["actor"] == subject["name"]
    with app.state.engine.connect() as db:
        archived = db.execute(select(users).where(users.c.id == subject["id"])).mappings().one()
        assert archived["deletedAt"] and not archived["active"] and archived["passwordHash"] is None
        assert archived["archivedEmail"] == subject["email"]
        assert archived["email"] == f"{subject['id']}@deleted.invalid"


def test_delete_user_permissions_and_last_super_admin(platform):
    app, client, members = platform
    super_admin = members["SUPER_ADMIN"]
    with app.state.engine.begin() as db:
        another_admin = new_user(db, name="Second Admin", email="second-admin@example.com", role="ADMIN", password=PASSWORD)
        another_super = new_user(db, name="Second Super Admin", email="second-super@example.com", role="SUPER_ADMIN", password=PASSWORD)

    def user_path(member):
        return f"/api/users/{member['id']}"

    subject_path = user_path(members["RECRUITER"])
    expect(client.delete(subject_path), 401)
    for role in ("CRM_USER", "RECRUITER", "HIRING_MANAGER"):
        login(client, members[role])
        expect(client.delete(subject_path), 403)
    login(client, members["ADMIN"])
    expect(client.delete(user_path(members["ADMIN"])), 403)
    expect(client.delete(user_path(another_admin)), 403)
    expect(client.delete(user_path(super_admin)), 403)
    login(client, super_admin)
    expect(client.delete(user_path(another_admin)), 204)
    expect(client.put(user_path(another_super), json={"role": "ADMIN", "active": False}), 403)

    with TestClient(app) as second_client:
        login(second_client, another_super)
        with ThreadPoolExecutor(max_workers=2) as threads:
            first = threads.submit(client.delete, user_path(another_super))
            second = threads.submit(second_client.delete, user_path(super_admin))
            assert sorted((first.result().status_code, second.result().status_code)) == [204, 401]

        remaining, remaining_client = (super_admin, client) if first.result().status_code == 204 else (another_super, second_client)
        visible = expect(remaining_client.get("/api/users"), 200)
        assert [row["id"] for row in visible if row["role"] == "SUPER_ADMIN" and row["active"]] == [remaining["id"]]
        expect(remaining_client.delete(user_path(remaining)), 403)


def test_registration_uses_single_use_invitation(platform, monkeypatch):
    _, client, members = platform
    mailed = []

    def capture_link(_settings, recipient, token, *, registration=False):
        mailed.append((recipient, token, registration))

    monkeypatch.setattr("backend.auth.send_link", capture_link)
    login(client, members["ADMIN"])
    invited = expect(client.post("/api/users", json={
        "email": "invitee@example.com", "name": "Invitee", "role": "RECRUITER",
    }), 201)
    recipient, token, registration = mailed[-1]
    assert recipient == invited["email"]
    assert registration is True
    expect(client.post("/api/auth/logout"), 204)
    expect(client.post("/api/auth/login", json={"email": recipient, "password": PASSWORD}), 401)

    payload = {"token": token, "password": PASSWORD}
    expect(client.post("/api/auth/register", json=payload), 204)
    expect(client.post("/api/auth/register", json=payload), 400)
    login(client, invited)
    assert expect(client.get("/api/auth/me"), 200)["id"] == invited["id"]

    expect(client.post("/api/auth/forgot-password", json={"email": recipient}), 202)
    _, recovery_token, registration = mailed[-1]
    assert registration is False
    recovery = {"token": recovery_token, "password": "new test-only password"}
    expect(client.post("/api/auth/register", json=recovery), 400)
    expect(client.post("/api/auth/reset-password", json=recovery), 204)


@pytest.mark.parametrize("split_origin", [False, True])
def test_shared_invitation_and_login(platform, monkeypatch, split_origin):
    app, _, members = platform
    frontend = "https://app.hireflow.example"
    api = "https://api.hireflow.example" if split_origin else frontend
    monkeypatch.setenv("HIREFLOW_ENV", "development")
    monkeypatch.setenv("PUBLIC_URL", " HTTPS://APP.HIREFLOW.EXAMPLE:443/ ")
    monkeypatch.setenv("CORS_ORIGINS", " https://preview.hireflow.example/, https://app.hireflow.example ")
    monkeypatch.setenv("HIREFLOW_WEB_ROOT", "")
    monkeypatch.setenv("HIREFLOW_CANDIDATE_MAIL_WORKER", "false")
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("MAIL_FROM", "hireflow@example.com")
    messages = {}
    monkeypatch.setattr("backend.auth.send_message", lambda _settings, to, _subject, body, **_options: messages.update({to: body}))
    shared = create_app()
    assert shared.state.settings.origins == (frontend, "https://preview.hireflow.example")
    headers = {"Origin": frontend, "Sec-Fetch-Site": "same-site" if split_origin else "same-origin"}
    untrusted = {"Origin": "https://other.hireflow.example", "Sec-Fetch-Site": "same-site"}
    wrong_origin = {**headers, "Origin": "null"}

    def invite(admin, email):
        member = expect(admin.post("/api/users", json={"email": email, "name": "Invitee", "role": "RECRUITER"}), 201)
        link = urlsplit(messages[email].split()[1])
        assert (link.scheme, link.netloc, link.path, link.query) == ("https", "app.hireflow.example", "/register", "")
        return member, parse_qs(link.fragment)["token"][0]

    with TestClient(shared, base_url=api, headers=headers) as admin, TestClient(shared, base_url=api, headers=headers) as invitee:
        preflight = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "Content-Type"}
        cors = invitee.options("/api/auth/register", headers=preflight)
        assert cors.status_code == 200
        assert cors.headers["access-control-allow-origin"] == frontend
        assert cors.headers["access-control-allow-credentials"] == "true"
        denied = invitee.options("/api/auth/register", headers={**preflight, **untrusted})
        assert denied.status_code == 400
        assert "access-control-allow-origin" not in denied.headers

        login(admin, members["ADMIN"])
        invited, token = invite(admin, "shared-invitee@example.com")
        expired, expired_token = invite(admin, "expired-invitee@example.com")
        with app.state.engine.begin() as db:
            db.execute(update(reset_tokens).where(reset_tokens.c.userId == expired["id"])
                       .values(expiresAt=datetime.now(UTC) - timedelta(minutes=1)))
        login_body = {"email": invited["email"], "password": PASSWORD}
        expect(invitee.post("/api/auth/login", json=login_body), 401)
        for rejected_token in (expired_token, "X" * 43):
            expect(invitee.post("/api/auth/register", json={"token": rejected_token, "password": PASSWORD}), 400)
        body = {"token": token, "password": PASSWORD}
        for rejected_headers in (untrusted, wrong_origin):
            response = invitee.post("/api/auth/register", json=body, headers=rejected_headers)
            assert expect(response, 403)["detail"] == "This origin cannot change HireFlow data"
            assert "access-control-allow-origin" not in response.headers
        assert expect(admin.post("/api/auth/logout", headers=untrusted), 403)
        expect(admin.get("/api/auth/me"), 200)
        with TestClient(shared, base_url=api) as without_origin:
            expect(without_origin.post("/api/auth/register", json=body, headers={"Sec-Fetch-Site": "same-site"}), 403)

        expect(invitee.post("/api/auth/register", json=body), 204)
        expect(invitee.post("/api/auth/register", json=body), 400)
        signed_in = invitee.post("/api/auth/login", json=login_body)
        assert expect(signed_in, 200)["id"] == invited["id"]
        assert "samesite=strict" in signed_in.headers["set-cookie"].lower()
        assert signed_in.headers["access-control-allow-origin"] == frontend
        assert expect(invitee.get("/api/auth/me"), 200)["role"] == "RECRUITER"
        expect(invitee.get("/api/ats/reports"), 200)
        expect(invitee.get("/api/users"), 403)
        expect(invitee.get("/api/crm/workspace"), 403)
        expect(invitee.post("/api/auth/login", json={**login_body, "email": expired["email"]}), 401)


@pytest.mark.parametrize(("name", "value"), [
    ("PUBLIC_URL", ""), ("PUBLIC_URL", "http://app.hireflow.example"),
    ("PUBLIC_URL", "https://localhost"), ("PUBLIC_URL", "https://app.hireflow.example/register"),
    ("CORS_ORIGINS", "*"), ("CORS_ORIGINS", "http://preview.hireflow.example"),
    ("CORS_ORIGINS", "https://user:password@preview.hireflow.example"),
])
def test_production_rejects_invalid_origins(monkeypatch, name, value):
    monkeypatch.setenv("HIREFLOW_ENV", "production")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://db.hireflow.example/hireflow")
    monkeypatch.setenv("PUBLIC_URL", "https://app.hireflow.example")
    monkeypatch.setenv("CORS_ORIGINS", "")
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError, match=name):
        Settings.from_env()


def test_session_expiry_and_cors(platform):
    app, client, members = platform
    member = members["CRM_USER"]
    login(client, member)
    with app.state.engine.begin() as db:
        db.execute(update(sessions).where(sessions.c.userId == member["id"]).values(
            expiresAt=datetime.now(UTC) - timedelta(seconds=1),
        ))
    expect(client.get("/api/auth/me"), 401)
    expect(client.get("/api/companies/"), 401)
    preflight = client.options("/api/companies/", headers={
        "Origin": "http://127.0.0.1:5174",
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "Content-Type",
    })
    assert preflight.status_code == 200
    assert preflight.headers["access-control-allow-credentials"] == "true"
    assert preflight.headers["access-control-allow-origin"] == "http://127.0.0.1:5174"


def test_login_rate_limit(platform):
    _, client, _ = platform
    payload = {"email": "rate-limit@example.com", "password": PASSWORD}
    for _ in range(10):
        expect(client.post("/api/auth/login", json=payload), 401)
    limited = client.post("/api/auth/login", json=payload)
    expect(limited, 429)
    assert limited.headers["retry-after"] == "900"


def test_readiness_follows_deployed_migration_heads(database, platform, monkeypatch):
    app, client, _ = platform
    expect(client.get("/ready"), 200)
    monkeypatch.setattr(ScriptDirectory, "get_heads", lambda _: ["future_revision"])
    with TestClient(create_app(Settings(database_url=database))) as upgraded:
        expect(upgraded.get("/health"), 200)
        expect(upgraded.get("/ready"), 503)
        with app.state.engine.begin() as db:
            db.execute(text("UPDATE hf_schema_version SET version_num = :revision"), {"revision": "future_revision"})
        expect(upgraded.get("/ready"), 200)
        expect(upgraded.get("/db-health"), 200)


def test_crm_workflows(platform):
    _, client, members = platform
    login(client, members["CRM_USER"])
    company = expect(client.post("/api/companies/", json={"name": "Acme Talent"}), 201)
    expect(client.post("/api/companies/", json={"name": "acme talent"}), 409)
    contact = expect(client.post("/api/contacts/", json={"name": "Client Contact", "companyId": company["id"]}), 201)
    expect(client.put(f"/api/contacts/{contact['id']}", json={"role": "Talent lead"}), 200)
    lead = expect(client.post("/api/leads/", json={"name": "Expansion", "companyId": company["id"], "contactId": contact["id"], "stage": "Qualified"}), 201)
    expect(client.post(f"/api/leads/{lead['id']}/convert"), 200)
    expect(client.post(f"/api/leads/{lead['id']}/convert"), 200)
    workspace = expect(client.get("/api/crm/workspace"), 200)
    assert len(workspace["deals"]) == 1
    deal = workspace["deals"][0]
    expect(client.get(f"/api/deals/{deal['id']}"), 200)
    expect(client.put(f"/api/deals/{deal['id']}", json={"stage": "Lost"}), 422)
    expect(client.put(f"/api/deals/{deal['id']}", json={"stage": "Won", "amount": "1600.25"}), 200)
    activity = expect(client.post("/api/activities/", json={"name": "Review", "dealId": deal["id"], "companyId": company["id"]}), 201)
    activity = expect(client.put(f"/api/activities/{activity['id']}", json={"status": "Done"}), 200)
    assert activity["completedAt"]
    expect(client.delete(f"/api/companies/{company['id']}"), 409)
    req = expect(client.post("/api/requirements/", json={
        "name": "Engineer", "companyId": company["id"], "dealId": deal["id"], "owner": "Recruiting",
        "department": "Engineering", "description": "Build the product", "openings": 1,
    }), 201)
    url = f"/api/requirements/{req['id']}"
    expect(client.post(f"{url}/job"), 409)
    expect(client.post(f"{url}/status", json={"status": "Pending Approval"}), 200)
    expect(client.post(f"{url}/status", json={"status": "Approved"}), 403)
    settings = {"owner": "Sales supervisor", "monthlyTarget": "10000.00"}
    expect(client.put("/api/crm/settings", json=settings), 403)
    login(client, members["SUPER_ADMIN"])
    assert expect(client.put("/api/crm/settings", json=settings), 200)["owner"] == settings["owner"]
    expect(client.post(f"{url}/status", json={"status": "Approved"}), 200)

    def create_linked_job(_):
        return expect(client.post(f"{url}/job"), 200)

    with ThreadPoolExecutor(max_workers=2) as pool:
        job, repeated_job = pool.map(create_linked_job, range(2))
    assert repeated_job["id"] == job["id"]
    assert expect(client.post(f"{url}/job"), 200)["id"] == job["id"]
    linked_requirement = expect(client.get(url), 200)
    assert linked_requirement["status"] == "Sent to ATS"
    assert linked_requirement["approvedById"] == members["SUPER_ADMIN"]["id"]
    expect(client.put(f"/api/ats/jobs/{job['id']}", json={"notes": "Internal ATS note"}), 200)
    login(client, members["CRM_USER"])
    assert "notes" not in expect(client.post(f"{url}/job"), 200)
    assert expect(client.get("/api/companies/?q=ACME&limit=1"), 200)["total"] == 1
    for report in ("overview", "leads-by-stage", "deals-by-stage", "pipeline", "activities", "hiring"):
        expect(client.get("/api/reports/" + report), 200)
    expect(client.delete(f"/api/activities/{activity['id']}"), 204)
    expect(client.get(f"/api/activities/{activity['id']}"), 404)
    linked_job = expect(client.get("/api/crm/workspace"), 200)["jobs"][0]
    assert linked_job["progress"]["hired"] == 0
    assert "notes" not in linked_job


@pytest.mark.parametrize("operation", ["list", "detail", "edit"])
def test_requirement_operations_include_approval_metadata(platform, operation):
    app, _, members = platform
    admin = members["ADMIN"]
    with TestClient(app, raise_server_exceptions=False) as client:
        login(client, admin)
        company = expect(client.post("/api/companies/", json={"name": "Approval Client"}), 201)
        requirement = expect(client.post("/api/requirements/", json={
            "name": "Approved Engineer", "companyId": company["id"], "owner": "Recruiting",
            "department": "Engineering", "description": "Build the product",
        }), 201)
        path = f"/api/requirements/{requirement['id']}"
        expect(client.post(path + "/status", json={"status": "Pending Approval"}), 200)
        approval = expect(client.post(path + "/status", json={"status": "Approved"}), 200)

        if operation == "list":
            result = expect(client.get("/api/requirements/", params={"status": "Approved"}), 200)["items"][0]
        elif operation == "detail":
            result = expect(client.get(path), 200)
        else:
            expect(client.post(path + "/status", json={"status": "On Hold"}), 200)
            result = expect(client.put(path, json={"owner": "Hiring Operations"}), 200)
            assert result["owner"] == "Hiring Operations"
            assert result["status"] == "On Hold"
            assert expect(client.get(path), 200) == result

        assert result["id"] == requirement["id"]
        assert result["approvedById"] == admin["id"]
        assert result["approvedBy"] == admin["name"]
        assert result["approvedAt"] == approval["approvedAt"]

        if operation == "edit":
            expect(client.put(path, json={"approvedById": members["SUPER_ADMIN"]["id"]}), 422)
            expect(client.post(path + "/status", json={"status": "Draft"}), 200)
            expect(client.post(path + "/status", json={"status": "Cancelled"}), 200)
            cleared = expect(client.get(path), 200)
            assert cleared["status"] == "Cancelled"
            assert all(cleared[field] is None for field in ("approvedById", "approvedBy", "approvedAt"))


def test_ats_workflows(platform):
    _, client, members = platform
    login(client, members["SUPER_ADMIN"])
    company = expect(client.post("/api/companies/", json={"name": "Hiring Client"}), 201)
    login(client, members["RECRUITER"])
    manager = members["HIRING_MANAGER"]["id"]
    job = expect(client.post("/api/ats/jobs/", json={
        "name": "Data Engineer", "companyId": company["id"], "status": "Active", "managerId": manager,
    }), 201)
    expect(client.post("/api/ats/jobs/", json={"name": "Unassigned Job", "companyId": company["id"]}), 201)
    candidate = expect(client.post("/api/ats/candidates/", json={"name": "Test Applicant", "email": "candidate@example.com"}), 201)
    payload = {"candidateId": candidate["id"], "jobId": job["id"]}
    application = expect(client.post("/api/ats/applications", json=payload), 201)
    expect(client.post("/api/ats/applications", json=payload), 409)
    application_url = f"/api/ats/applications/{application['id']}"
    assert expect(client.get(application_url), 200)["candidateId"] == candidate["id"]
    assert expect(client.put(application_url, json={"notes": "Recruiter follow-up"}), 200)["notes"] == "Recruiter follow-up"
    expect(client.put(application_url + "/stage", json={"stage": "Interview"}), 200)
    start = datetime.now(UTC) + timedelta(days=2)
    schedule = {
        "applicationId": application["id"], "interviewerId": manager,
        "startsAt": start.isoformat(), "endsAt": (start + timedelta(minutes=30)).isoformat(),
    }
    interview = expect(client.post("/api/ats/interviews/", json=schedule), 201)
    expect(client.post("/api/ats/interviews/", json=schedule), 409)
    interview_url = f"/api/ats/interviews/{interview['id']}"
    expect(client.put(interview_url, json={"startsAt": (start + timedelta(hours=2)).isoformat(),
                                          "endsAt": (start + timedelta(hours=3)).isoformat()}), 200)
    referral = expect(client.post("/api/ats/referrals/", json={"name": "Referred Candidate", "email": "referral@example.com", "jobId": job["id"]}), 201)
    referral = expect(client.put(f"/api/ats/referrals/{referral['id']}", json={"status": "Accepted"}), 200)
    assert referral["candidateId"]
    expect(client.put(application_url + "/stage", json={"stage": "Hired"}), 200)
    assert len(expect(client.get(application_url + "/history"), 200)) == 3
    referred = [row for row in expect(client.get("/api/ats/applications"), 200)["items"] if row["candidateId"] == referral["candidateId"]][0]
    for source, expected in [("Referral", referred), ("ATS", application)]:
        filtered = expect(client.get("/api/ats/applications", params={"job_id": job["id"], "source": source}), 200)
        assert filtered["total"] == 1
        assert filtered["items"][0]["id"] == expected["id"]
    report = expect(client.get("/api/ats/reports/analytics", params={"job_id": job["id"]}), 200)
    assert report["applications"] == 2
    assert report["hired"] == 1
    expect(client.put(f"/api/ats/applications/{referred['id']}/stage", json={"stage": "Hired"}), 409)
    login(client, members["HIRING_MANAGER"])
    assert expect(client.get("/api/ats/jobs/"), 200)["total"] == 1
    assert expect(client.get("/api/ats/reports"), 200)["hired"] == 1
    expect(client.post(interview_url + "/feedback", json={"feedback": "Ready for the next round"}), 200)
    notices = expect(client.get("/api/ats/notifications?unread=true"), 200)
    assert notices["total"] >= 3
    expect(client.post(f"/api/ats/notifications/{notices['items'][0]['id']}/read"), 204)
    expect(client.post("/api/ats/notifications/read-all"), 204)
    assert expect(client.get("/api/ats/notifications?unread=true"), 200)["total"] == 0


def test_lead_conversion_reuses_confirmed_company_and_contact(platform):
    _, client, members = platform
    login(client, members["CRM_USER"])
    company = expect(client.post("/api/companies/", json={"name": "Existing Client"}), 201)
    contact = expect(client.post("/api/contacts/", json={
        "name": "Existing Contact", "companyId": company["id"],
    }), 201)
    lead = expect(client.post("/api/leads/", json={
        "name": "New Requirement", "companyName": company["name"], "contactName": contact["name"], "stage": "Qualified",
    }), 201)
    converted = expect(client.post(f"/api/leads/{lead['id']}/convert", json={
        "companyId": company["id"], "contactId": contact["id"],
    }), 200)
    assert converted["companyId"] == company["id"]
    assert converted["contactId"] == contact["id"]
    workspace = expect(client.get("/api/crm/workspace"), 200)
    assert len(workspace["companies"]) == len(workspace["contacts"]) == len(workspace["deals"]) == 1


def test_persistence_and_spa(platform, database, tmp_path):
    app, client, members = platform
    login(client, members["SUPER_ADMIN"])
    expect(client.post("/api/companies/", json={"name": "Persisted client"}), 201)
    app.state.engine.dispose()
    web_root = tmp_path / "dist"
    web_root.mkdir()
    (web_root / "index.html").write_text("<!doctype html><title>HireFlow bundle</title>", encoding="utf-8")
    restarted = create_app(Settings(database_url=database, web_root=web_root, production=True,
                                    public_url="https://testserver", origins=("https://testserver",)))
    with TestClient(restarted, base_url="https://testserver") as after_restart:
        expect(after_restart.get("/ready"), 200)
        expect(after_restart.get("/api/companies/"), 401)
        login(after_restart, members["SUPER_ADMIN"])
        assert "__Host-hireflow" in after_restart.cookies
        assert expect(after_restart.get("/api/companies/"), 200)["items"][0]["name"] == "Persisted client"
        for path in ("/", "/ats/jobs", "/crm/leads", "/login", "/register", "/reset-password"):
            response = after_restart.get(path)
            assert response.status_code == 200, path
            assert "HireFlow bundle" in response.text
        assert after_restart.get("/api/missing").status_code == 404


def test_resource_crud_and_legacy_contracts(platform):
    _, client, members = platform
    login(client, members["SUPER_ADMIN"])
    identifiers = {}
    for section, build_payload in (
        ("companies", lambda: {"name": "Workflow company"}),
        ("contacts", lambda: {"name": "Workflow contact", "companyId": identifiers["companies"]}),
        ("leads", lambda: {"name": "Workflow lead", "companyId": identifiers["companies"], "contactId": identifiers["contacts"]}),
        ("deals", lambda: {"name": "Workflow deal", "companyId": identifiers["companies"], "leadId": identifiers["leads"]}),
        ("activities", lambda: {"name": "Workflow activity", "companyId": identifiers["companies"], "dealId": identifiers["deals"]}),
        ("requirements", lambda: {"name": "Workflow requirement", "companyId": identifiers["companies"], "department": "QA", "owner": "QA", "description": "A test"}),
        ("ats/candidates", lambda: {"name": "Workflow candidate", "contactId": identifiers["contacts"]}),
        ("ats/jobs", lambda: {"name": "Workflow job", "companyId": identifiers["companies"], "status": "Active"}),
    ):
        path = f"/api/{section}/"
        row = expect(client.post(path, json=build_payload()), 201)
        identifiers[section] = row["id"]
        assert expect(client.get(path + "?q=workflow&sort=name"), 200)["total"] == 1
        expect(client.get(path + row["id"]), 200)
        assert expect(client.put(path + row["id"], json={"notes": "Revised"}), 200)["notes"] == "Revised"
    assert len(expect(client.get("/companies"), 200)) == 1
    expect(client.post("/leads", json={"name": "Legacy route", "companyId": identifiers["companies"]}), 201)
    legacy_rows = expect(client.get("/leads"), 200)
    assert len(legacy_rows) == 2
    for row in legacy_rows:
        if row["name"] == "Legacy route":
            expect(client.delete(f"/api/leads/{row['id']}"), 204)
    assert expect(client.get("/api/crm/company-options"), 200)[0]["id"] == identifiers["companies"]
    expect(client.get("/api/ats/options"), 200)

    application = expect(client.post("/api/ats/applications", json={
        "jobId": identifiers["ats/jobs"], "candidateId": identifiers["ats/candidates"],
    }), 201)
    start = datetime.now(UTC) + timedelta(days=3)
    interview = expect(client.post("/api/ats/interviews/", json={
        "applicationId": application["id"], "interviewerId": members["SUPER_ADMIN"]["id"],
        "startsAt": start.isoformat(), "endsAt": (start + timedelta(hours=1)).isoformat(),
    }), 201)
    referral = expect(client.post("/api/ats/referrals/", json={
        "name": "Workflow referral", "email": "referred@example.com", "jobId": identifiers["ats/jobs"],
    }), 201)
    for section, row in (("ats/referrals", referral), ("ats/interviews", interview)):
        path = f"/api/{section}/"
        assert expect(client.get(path + "?limit=1"), 200)["total"] == 1
        expect(client.get(path + row["id"]), 200)
        expect(client.delete(path + row["id"]), 204)
    expect(client.delete(f"/api/ats/applications/{application['id']}"), 204)
    activities = expect(client.get("/api/activities/"), 200)["items"]
    for activity in activities:
        if activity["kind"] == "Recruitment":
            expect(client.delete(f"/api/activities/{activity['id']}"), 204)
    for section, row_id in reversed(identifiers.items()):
        expect(client.delete(f"/api/{section}/{row_id}"), 204)
    assert client.get("/docs").status_code == 200
    assert client.get("/redoc").status_code == 200
    assert client.get("/openapi.json").status_code == 200
    expect(client.get("/db-health"), 200)


def test_concurrent_hires_respect_openings(platform):
    _, client, members = platform
    login(client, members["SUPER_ADMIN"])
    company = expect(client.post("/api/companies/", json={"name": "Concurrency company"}), 201)
    job = expect(client.post("/api/ats/jobs/", json={
        "name": "Single opening", "companyId": company["id"], "status": "Active", "openings": 1,
    }), 201)
    applications = []
    for name in ("Applicant One", "Applicant Two"):
        candidate = expect(client.post("/api/ats/candidates/", json={"name": name}), 201)
        applications.append(expect(client.post("/api/ats/applications", json={
            "candidateId": candidate["id"], "jobId": job["id"],
        }), 201))

    def hire(application):
        return client.put(f"/api/ats/applications/{application['id']}/stage", json={"stage": "Hired"}).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(hire, applications)) == [200, 409]
    assert expect(client.get("/api/ats/reports"), 200)["hired"] == 1


def test_uuid_api_contract(platform):
    app, client, members = platform
    login(client, members["SUPER_ADMIN"])
    company = expect(client.post("/api/companies/", json={"name": "UUID example"}), 201)
    assert str(UUID(company["id"])) == company["id"]
    assert expect(client.get(f"/api/companies/{company['id'].upper()}"), 200)["id"] == company["id"]
    expect(client.get("/api/companies/42"), 422)
    expect(client.get(f"/api/companies/{uuid4()}"), 404)
    expect(client.post("/api/contacts/", json={"name": "Missing company", "companyId": "42"}), 422)
    expect(client.get("/api/ats/applications?job_id=42"), 422)
    company_schema = app.openapi()["components"]["schemas"]["CompanyRecord"]
    assert company_schema["properties"]["id"]["format"] == "uuid"


def test_uuid_migration_preserves_existing_records(database, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", database)
    config = Config(str(ROOT / "database" / "alembic.ini"))
    command.upgrade(config, "0001")
    engine = create_engine(database)
    company_id, contact_id = str(uuid4()), str(uuid4())
    try:
        with engine.begin() as db:
            prior = MetaData()
            companies = Table("hf_companies", prior, autoload_with=db)
            contacts = Table("hf_contacts", prior, autoload_with=db)
            settings = Table("hf_settings", prior, autoload_with=db)
            db.execute(companies.insert().values(
                id=company_id, name="Existing company", nameKey="existing company",
                status="Active", searchText="existing company", details={},
            ))
            db.execute(contacts.insert().values(
                id=contact_id, companyId=company_id, name="Existing contact",
                searchText="existing contact", details={"status": "Active"},
            ))
            db.execute(settings.insert().values(
                id="default", details={"owner": "Existing owner", "monthlyTarget": "50"},
            ))
        command.upgrade(config, "0002")
        inspector = inspect(engine)
        if engine.dialect.name == "postgresql":
            for table in metadata.tables.values():
                # These tables were introduced after the UUID migration.
                if table.info["former_name"] in {
                    "hf_candidate_documents", "hf_candidate_email_changes", "hf_candidate_mail",
                    "hf_candidate_options", "hf_s3_candidate_documents", "hf_saved_jobs",
                    "hf_screening_plans", "hf_screening_attempts", "hf_company_registrations", "hf_company_cin", "hf_company_cin_events", "hf_company_registrations",
                }:
                    continue
                uuid_columns = {column["name"] for column in inspector.get_columns(table.info["former_name"])
                                if isinstance(column["type"], Uuid)}
                assert uuid_columns == {column.name for column in table.columns if isinstance(column.type, Uuid)
                                        and (table.info["former_name"], column.name) not in {("hf_candidates", "userId"), ("hf_applications", "resumeId")}}
        with engine.connect() as db:
            contact = db.execute(text('SELECT id, "companyId" FROM hf_contacts')).one()
            assert tuple(map(str, contact)) == (contact_id, company_id)
            prior_settings = Table("hf_settings", MetaData(), autoload_with=db)
            settings_id, details = db.execute(prior_settings.select()).one()
            settings_id = str(settings_id)
            assert settings_id == WORKSPACE_SETTINGS_ID
            assert details == {"owner": "Existing owner", "monthlyTarget": "50"}
        command.downgrade(config, "0001")
        with engine.connect() as db:
            assert db.execute(text("SELECT id FROM hf_settings")).scalar_one() == "default"
            assert db.execute(text('SELECT "companyId" FROM hf_contacts')).scalar_one() == company_id
    finally:
        engine.dispose()


def test_schema_organization_preserves_jobs_and_legacy_tables(database, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", database)
    config = Config(str(ROOT / "database" / "alembic.ini"))
    command.upgrade(config, "0002")
    engine = build_engine(database)
    postgres = engine.dialect.name == "postgresql"
    company_id, job_id = str(uuid4()), str(uuid4())
    try:
        with engine.begin() as db:
            prior = MetaData()
            prior_companies = Table("hf_companies", prior, autoload_with=db)
            prior_jobs = Table("hf_jobs", prior, autoload_with=db)
            db.execute(prior_companies.insert().values(
                id=company_id, name="Existing company", nameKey="existing company", status="Active",
                searchText="existing company", details={},
            ))
            db.execute(prior_jobs.insert().values(
                id=job_id, companyId=company_id, name="Existing job", status="Active",
                openings=1, searchText="existing job", details={},
            ))
            if postgres:
                db.exec_driver_sql("CREATE TABLE public.jobs (id INTEGER PRIMARY KEY, title TEXT NOT NULL)")
                db.exec_driver_sql("INSERT INTO public.jobs VALUES (7, 'Legacy job')")

        command.upgrade(config, "0003")
        command.downgrade(config, "0002")
        with engine.connect() as db:
            assert tuple(map(str, db.exec_driver_sql('SELECT id, "companyId" FROM hf_jobs').one())) == (job_id, company_id)
            if postgres:
                assert not APP_SCHEMAS.intersection(inspect(db).get_schema_names())
                assert db.exec_driver_sql("SELECT title FROM public.jobs WHERE id = 7").scalar_one() == "Legacy job"

        command.upgrade(config, "head")
        command.check(config)
        inspector = inspect(engine)
        if postgres:
            for schema in APP_SCHEMAS:
                assert set(inspector.get_table_names(schema=schema)) == {
                    table.name for table in metadata.tables.values() if table.schema == schema
                }
            assert set(inspector.get_table_names(schema="public")) == {"hf_schema_version", "jobs"}
            foreign_keys = inspector.get_foreign_keys("jobs", schema="hireflow_ats")
            company_key = next(key for key in foreign_keys if key["constrained_columns"] == ["companyId"])
            assert company_key["referred_schema"] == "hireflow_crm"
            assert company_key["referred_table"] == "companies"
            assert isinstance(inspector.get_columns("jobs", schema="hireflow_ats")[0]["type"], Uuid)
        with engine.connect() as db:
            assert db.execute(select(jobs.c.id, jobs.c.companyId)).one() == (job_id, company_id)
            if postgres:
                assert db.exec_driver_sql("SELECT title FROM public.jobs WHERE id = 7").scalar_one() == "Legacy job"

        if postgres:
            with pytest.raises(RuntimeError, match="Restore the pre-integration backup"):
                command.downgrade(config, "0002")
        else:
            command.downgrade(config, "0002")
            with engine.connect() as db:
                assert tuple(map(str, db.exec_driver_sql('SELECT id, "companyId" FROM hf_jobs').one())) == (job_id, company_id)
    finally:
        engine.dispose()


def test_initial_migration_preserves_legacy_tables(database, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", database)
    config = Config(str(ROOT / "database" / "alembic.ini"))
    engine = build_engine(database)
    try:
        with engine.begin() as db:
            db.exec_driver_sql("CREATE TABLE crm_companies (id INT PRIMARY KEY, name VARCHAR(100) NOT NULL)")
            db.exec_driver_sql("INSERT INTO crm_companies (id, name) VALUES (1, 'Existing client')")
        command.upgrade(config, "head")
        command.check(config)
        with engine.connect() as db:
            assert db.exec_driver_sql("SELECT name FROM crm_companies WHERE id = 1").scalar_one() == "Existing client"
            assert db.execute(select(func.count()).select_from(companies)).scalar_one() == 0
    finally:
        engine.dispose()


def test_soft_delete_migration_preserves_existing_accounts(database, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", database)
    config = Config(str(ROOT / "database" / "alembic.ini"))
    command.upgrade(config, "0003")
    engine = build_engine(database)
    schema = "hireflow_auth" if engine.dialect.name == "postgresql" else None
    account_id = str(uuid4())
    try:
        with engine.begin() as db:
            prior_users = Table("users", MetaData(), schema=schema, autoload_with=db)
            db.execute(prior_users.insert().values(id=account_id, name="Existing Admin", email="existing@example.com",
                                                 role="ADMIN", active=True, timezone="UTC", notify=True))
        command.upgrade(config, "head")
        command.check(config)
        with engine.connect() as db:
            assert db.execute(select(users.c.active, users.c.deletedAt).where(users.c.id == account_id)).one() == (True, None)
        if engine.dialect.name == "postgresql":
            with pytest.raises(RuntimeError, match="Restore the pre-integration backup"):
                command.downgrade(config, "0003")
        else:
            command.downgrade(config, "0003")
            assert "deletedAt" not in {column["name"] for column in inspect(engine).get_columns("users", schema=schema)}
    finally:
        engine.dispose()


def test_email_reuse_migration_backfills_previously_deleted_accounts(database, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", database)
    config = Config(str(ROOT / "database" / "alembic.ini"))
    command.upgrade(config, "0004")
    engine = build_engine(database)
    schema = "hireflow_auth" if engine.dialect.name == "postgresql" else None
    deleted_id, inactive_id = str(uuid4()), str(uuid4())
    email = "deleted@example.com"
    try:
        with engine.begin() as db:
            prior_users = Table("users", MetaData(), schema=schema, autoload_with=db)
            db.execute(prior_users.insert(), [
                {"id": deleted_id, "name": "Deleted User", "email": email, "role": "RECRUITER",
                 "active": False, "timezone": "UTC", "notify": True, "deletedAt": datetime.now(UTC)},
                {"id": inactive_id, "name": "Inactive User", "email": "inactive@example.com", "role": "RECRUITER",
                 "active": False, "timezone": "UTC", "notify": True, "deletedAt": None},
            ])
        command.upgrade(config, "head")
        command.check(config)
        with engine.begin() as db:
            addresses = select(users.c.email, users.c.archivedEmail)
            assert db.execute(addresses.where(users.c.id == deleted_id)).one() == (f"{deleted_id}@deleted.invalid", email)
            assert db.execute(addresses.where(users.c.id == inactive_id)).one() == ("inactive@example.com", None)
            assert new_user(db, name="Reinvited User", email=email, role="CRM_USER")["id"] != deleted_id
        if engine.dialect.name == "postgresql":
            with pytest.raises(RuntimeError, match="Restore the pre-integration backup"):
                command.downgrade(config, "0004")
        else:
            with pytest.raises(IntegrityError):
                command.downgrade(config, "0004")
    finally:
        engine.dispose()


def test_crm_dashboard_reconciles_filtered_lists_and_updates(platform):
    from backend import contracts as c, schema as t
    from backend.records import store

    app, client, members = platform
    login(client, members["CRM_USER"])
    day = "2026-12-17"
    summary_path = "/api/crm/dashboard-summary"
    summary = expect(client.get(summary_path, params={"as_of": day}), 200)
    assert summary["totalDeals"] == summary["totalLeads"] == summary["totalPendingFollowUps"] == 0
    for collection in ("dealStages", "leadSources", "followUpGroups"):
        assert all(row["count"] == 0 for row in summary[collection])

    company = expect(client.post("/api/companies/", json={"name": "Dashboard Company"}), 201)
    company_id = company["id"]

    # Include open and closed deals, custom/default sources and multiple owners.
    stages = ["Discovery", "Qualified", "Proposal Sent", "Negotiation", "Won", "Lost"]
    deals = {}
    for stage in stages:
        deals[stage] = expect(client.post("/api/deals/", json={
            "name": f"{stage} deal", "companyId": company_id, "stage": stage,
            "owner": "Another owner" if stage == "Won" else "Sales team",
            **({"lostReason": "Budget"} if stage == "Lost" else {}),
        }), 201)
    # More than the maximum list page size, so a first-page count cannot pass.
    with app.state.engine.begin() as db:
        for n in range(102):
            store(db, t.deals, c.Deal(name=f"Discovery bulk {n}", companyId=company_id).model_dump(mode="json"))

    leads = []
    for n, source in enumerate(["Website", "Website", "website", "Partner + event", None, "", "   ", "Unspecified"]):
        leads.append(expect(client.post("/api/leads/", json={
            "name": f"Lead {n}", "source": source,
        }), 201))

    # Due date (not the reminder) defines the bucket; Done never counts.
    # All activity kinds and both pending statuses count.
    activities = {}
    for label, due, status, kind, reminder in [
        ("late", "2026-12-16", "Open", "Call", "2026-12-18"),
        ("today", day, "In Progress", "Meeting", None),
        ("future", "2026-12-18", "Open", "Demo", "2026-12-16"),
        ("unscheduled", None, "In Progress", "Task", day),
        ("done late", "2026-12-16", "Done", "Email", None),
        ("done today", day, "Done", "Recruitment", None),
        ("done unscheduled", None, "Done", "Task", None),
    ]:
        activities[label] = expect(client.post("/api/activities/", json={
            "name": label, "companyId": company_id, "dueDate": due,
            "status": status, "kind": kind, "reminder": reminder,
        }), 201)

    # Check legacy missing JSON key and empty due-date string as well as null.
    with app.state.engine.begin() as db:
        for label, blank in [("legacy missing", None), ("legacy empty", "")]:
            values = c.Activity(name=label, companyId=company_id).model_dump(mode="json")
            if blank is None:
                values.pop("dueDate")
            else:
                values["dueDate"] = blank
            store(db, t.activities, values)

    expected_deals = {stage: 103 if stage == "Discovery" else 1 for stage in stages}
    expected_sources = {"Website": 2, "website": 1, "Partner + event": 1, "Unspecified": 4}
    expected_followups = {"Overdue": 1, "Today": 1, "Upcoming": 1, "Unscheduled": 3}

    def reconcile():
        summary = expect(client.get(summary_path, params={"as_of": day}), 200)
        workspace = expect(client.get("/api/crm/workspace"), 200)
        assert summary["asOf"] == day
        definitions = [
            ("dealStages", "deals", "stage", "status", "totalDeals", expected_deals),
            ("leadSources", "leads", "source", "source", "totalLeads", expected_sources),
            ("followUpGroups", "activities", "group", "followup", "totalPendingFollowUps", expected_followups),
        ]
        for groups, collection, label, query, total, expected in definitions:
            counts = {row[label]: row["count"] for row in summary[groups]}
            assert {k: v for k, v in counts.items() if v} == {k: v for k, v in expected.items() if v}
            assert sum(counts.values()) == summary[total] == sum(expected.values())
            for bucket, count in counts.items():
                filtered = expect(client.get(f"/api/{collection}/", params={
                    query: bucket, "as_of": day, "limit": 1,
                }), 200)
                assert filtered["total"] == count
                assert len(filtered["items"]) == min(count, 1)

                # Compare the actual drill-down IDs with independent workspace
                # definitions, including records beyond the first 100.
                def workspace_bucket(row):
                    if collection == "deals":
                        return row["stage"]
                    if collection == "leads":
                        return row.get("source") or "Unspecified"
                    if row["status"] == "Done":
                        return None
                    due = row.get("dueDate")
                    return "Unscheduled" if not due else (
                        "Overdue" if due < day else "Today" if due == day else "Upcoming"
                    )

                matching_ids = {row["id"] for row in workspace[collection] if workspace_bucket(row) == bucket}
                actual_ids = set()
                for number in range(1, max(1, (count + 99) // 100) + 1):
                    page = expect(client.get(f"/api/{collection}/", params={
                        query: bucket, "as_of": day, "limit": 100, "page": number,
                    }), 200)
                    actual_ids.update(row["id"] for row in page["items"])
                assert actual_ids == matching_ids
                assert len(actual_ids) == count
                assert expect(client.get(f"/api/{collection}/", params={
                    query: bucket, "as_of": day, "limit": 1, "page": count + 1,
                }), 200)["total"] == count
        # Dashboard uses the full workspace response; its existing definitions
        # must agree with the backend's scoped, unpaginated summary.
        assert len(workspace["deals"]) == summary["totalDeals"]
        assert len(workspace["leads"]) == summary["totalLeads"]
        assert sum(row["status"] != "Done" for row in workspace["activities"]) == summary["totalPendingFollowUps"]
        assert expect(client.get("/api/deals/", params={"limit": 100}), 200)["total"] == summary["totalDeals"]
        assert expect(client.get("/api/leads/"), 200)["total"] == summary["totalLeads"]
        reports = expect(client.get("/api/reports/activities", params={"as_of": day}), 200)
        assert reports["followUpGroups"] == summary["followUpGroups"]
        assert reports["pendingActivities"] == summary["totalPendingFollowUps"]
        assert reports["overdueFollowUps"] == expected_followups["Overdue"]
        assert reports["totalActivities"] == reports["completedActivities"] + reports["pendingActivities"]
        assert expect(client.get("/api/reports/leads-by-source"), 200) == summary["leadSources"]
        stage_report = expect(client.get("/api/reports/deals-by-stage"), 200)
        assert {row["stage"]: row["count"] for row in stage_report} == {
            k: v for k, v in expected_deals.items() if v
        }
        return summary

    first = reconcile()
    assert first["totalDeals"] == 108
    assert first["totalLeads"] == 8
    assert first["totalPendingFollowUps"] == 6
    # Changing the report date moves activities without changing the pending total.
    next_day = expect(client.get(summary_path, params={"as_of": "2026-12-18"}), 200)
    assert {row["group"]: row["count"] for row in next_day["followUpGroups"]} == {
        "Overdue": 2, "Today": 1, "Upcoming": 0, "Unscheduled": 3,
    }
    expect(client.get(summary_path, params={"as_of": "invalid"}), 422)
    expect(client.get("/api/activities/?followup=invalid"), 422)

    # Changing or deleting records immediately changes the matching buckets.
    expect(client.put(f"/api/deals/{deals['Qualified']['id']}", json={"stage": "Won"}), 200)
    expected_deals["Qualified"] -= 1
    expected_deals["Won"] += 1
    expect(client.delete(f"/api/leads/{leads[0]['id']}"), 204)
    expected_sources["Website"] -= 1
    expect(client.put(f"/api/activities/{activities['late']['id']}", json={"status": "Done"}), 200)
    expected_followups["Overdue"] -= 1
    expect(client.put(f"/api/activities/{activities['today']['id']}", json={"dueDate": None}), 200)
    expected_followups["Today"] -= 1
    expected_followups["Unscheduled"] += 1
    reconcile()


def test_crm_dashboard_viewer_permissions(platform):
    app, client, members = platform
    paths = (
        "/api/crm/dashboard-summary", "/api/crm/workspace",
        "/api/reports/deals-by-stage", "/api/reports/leads-by-source", "/api/reports/activities",
        "/api/deals/?status=Won", "/api/leads/?source=Website", "/api/activities/?followup=Today",
    )
    for path in paths:
        expect(client.get(path), 401)

    with app.state.engine.begin() as db:
        for role in ("HR_MANAGER", "INTERVIEWER", "CANDIDATE"):
            members[role] = new_user(db, role=role, name=role, email=f"{role.lower()}@example.com", password=PASSWORD)
    login(client, members["SUPER_ADMIN"])
    company = expect(client.post("/api/companies/", json={"name": "Visibility Client"}), 201)
    expect(client.post("/api/deals/", json={
        "name": "Another owner's deal", "companyId": company["id"], "owner": "Different owner", "stage": "Won",
    }), 201)
    expect(client.post("/api/leads/", json={"name": "Private lead", "source": "Website"}), 201)
    expect(client.post("/api/activities/", json={
        "name": "Private activity", "companyId": company["id"], "dueDate": "2026-12-17",
    }), 201)

    for role in ("SUPER_ADMIN", "ADMIN", "CRM_USER"):
        login(client, members[role])
        for path in paths:
            expect(client.get(path), 200)
        summary = expect(client.get(paths[0], params={"as_of": "2026-12-17"}), 200)
        assert summary["totalDeals"] == summary["totalLeads"] == summary["totalPendingFollowUps"] == 1
        assert expect(client.get(paths[5]), 200)["total"] == 1
        assert expect(client.get(paths[6]), 200)["total"] == 1
        assert expect(client.get(paths[7] + "&as_of=2026-12-17"), 200)["total"] == 1

    for role in ("RECRUITER", "HIRING_MANAGER", "HR_MANAGER", "INTERVIEWER", "CANDIDATE"):
        login(client, members[role])
        for path in paths:
            expect(client.get(path), 403)


def test_crm_followup_default_day_uses_viewer_timezone(platform, monkeypatch):
    from backend import crm_metrics

    _, client, members = platform

    class FixedDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 16, 20, tzinfo=UTC).astimezone(tz)

    monkeypatch.setattr(crm_metrics, "datetime", FixedDatetime)
    login(client, members["CRM_USER"])
    expect(client.put("/api/auth/preferences", json={"timezone": "Asia/Kolkata", "notify": True}), 200)
    company = expect(client.post("/api/companies/", json={"name": "Timezone Client"}), 201)
    expect(client.post("/api/activities/", json={
        "name": "Local day activity", "companyId": company["id"], "dueDate": "2026-12-17",
    }), 201)
    summary = expect(client.get("/api/crm/dashboard-summary"), 200)
    assert summary["asOf"] == "2026-12-17"
    assert {row["group"]: row["count"] for row in summary["followUpGroups"]}["Today"] == 1
    assert expect(client.get("/api/activities/?followup=Today"), 200)["total"] == 1
    assert expect(client.get("/api/activities/?followup=Upcoming&as_of=2026-12-16"), 200)["total"] == 1


def test_company_registration_round_trip_and_permissions(platform):
    _app, client, members = platform
    url = "/api/crm/company-registrations/"
    payload = {
        "company": {"name": "Registration demo"},
        "registration": {"gstin": "27abcde1234f1z5", "cin": "u72900ka2020ptc123456",
                         "registeredName": "Demo Limited", "incorporatedOn": "2020-01-01",
                         "registeredOffice": "Sample office"},
    }
    login(client, members["ADMIN"])
    company = expect(client.post(url, json=payload), 201)
    detail = url + company["id"]
    login(client, members["SUPER_ADMIN"])
    result = expect(client.get(detail), 200)
    assert result["gstin"] == payload["registration"]["gstin"].upper()
    assert result["cin"] == payload["registration"]["cin"].upper()
    assert expect(client.get("/api/crm/workspace"), 200)["companyRegistrations"][company["id"]] == result
    for key, bad in (("cin", "invalid"), ("gstin", "invalid"), ("incorporatedOn", "2999-12-31")):
        invalid = {"company": {"name": "Rejected rename"}, "registration": {key: bad}}
        expect(client.put(detail, json=invalid), 422)
    assert expect(client.get("/api/companies/" + company["id"]), 200)["name"] == "Registration demo"
    login(client, members["CRM_USER"])
    assert "companyRegistrations" not in expect(client.get("/api/crm/workspace"), 200)
    expect(client.get(detail), 403)
    expect(client.put(detail, json=payload), 403)
    expect(client.post(url, json=payload), 403)
    expect(client.put("/api/companies/" + company["id"], json={"industry": "IT"}), 200)
    login(client, members["ADMIN"])
    assert expect(client.get(detail), 200) == result
    payload["registration"]["cin"] = None
    expect(client.put(detail, json=payload), 200)
    assert expect(client.get(detail), 200)["cin"] is None
    expect(client.delete("/api/companies/" + company["id"]), 204)
    expect(client.get(detail), 404)
    assert company["id"] not in expect(client.get("/api/crm/workspace"), 200)["companyRegistrations"]

def test_report_job_reconciliation_and_permissions(platform):
    app, client, members = platform
    login(client, members["SUPER_ADMIN"])
    company = expect(client.post("/api/companies/", json={"name": "Report client"}), 201)
    jobs_created = [expect(client.post("/api/ats/jobs/", json={
        "name": name, "companyId": company["id"], "status": "Active", "openings": openings,
        **({"managerId": members["HIRING_MANAGER"]["id"]} if assigned else {}),
    }), 201) for name, openings, assigned in [("Job A", 3, True), ("Job B", 5, False)]]
    for index, job in enumerate(jobs_created):
        candidate = expect(client.post("/api/ats/candidates/", json={"name": f"Applicant {index}"}), 201)
        expect(client.post("/api/ats/applications", json={"candidateId": candidate["id"], "jobId": job["id"]}), 201)
    path = "/api/ats/reports/analytics"
    for job in jobs_created:
        params = {"job_id": job["id"]}
        report = expect(client.get(path, params=params), 200)
        records = expect(client.get("/api/ats/applications", params=params), 200)
        assert report["applications"] == records["total"] == 1
        assert report["activeJobs"] == 1 and report["openings"] == job["openings"]
        for key in ("stages", "byJob", "sources"):
            assert sum(row["count"] for row in report[key]) == records["total"]
        assert report["filters"]["job_id"] == job["id"]
        empty = expect(client.get(path, params={**params, "start": "2000-01-01", "end": "2000-01-02"}), 200)
        assert all(empty[key] == 0 for key in ("applications", "activeJobs", "openings", "hired", "scheduled"))
    login(client, members["HIRING_MANAGER"])
    assert expect(client.get(path), 200)["applications"] == 1
    expect(client.get(path, params={"job_id": jobs_created[1]["id"]}), 404)
    login(client, members["CRM_USER"])
    expect(client.get(path), 403)
    expect(client.get("/api/ats/reports"), 403)




def test_cin_verification_workflow_and_access(platform):
    app, client, members = platform
    base = "/api/crm/cin-verifications"
    cin = "U12345TS2020PTC012345"  # synthetic structural example; never looked up
    changed_cin = "U12345TS2020PTC012346"
    expect(client.get(base), 401)
    login(client, members["SUPER_ADMIN"])
    first = expect(client.post("/api/companies/", json={"name": "CIN Test Company Private Limited"}), 201)
    second = expect(client.post("/api/companies/", json={"name": "Another CIN Test Company"}), 201)
    path = f'{base}/{first["id"]}'
    other = f'{base}/{second["id"]}'
    assert expect(client.get(base), 200)["summary"]["Not provided"] == 2
    assert expect(client.get(path), 200)["status"] == "Not provided"
    expect(client.put(f"{path}/cin", json={"cin": "incorrect"}), 422)
    expect(client.put(f"{path}/cin", json={"cin": cin, "status": "Manually matched"}), 422)

    saved = expect(client.put(f"{path}/cin", json={"cin": cin.lower()}), 200)
    assert saved["cin"] == cin and saved["status"] == "Pending review"
    assert saved["review"] is None
    assert saved["history"][0]["reviewerId"] == members["SUPER_ADMIN"]["id"]
    assert expect(client.get(base, params={"status": "Pending review"}), 200)["total"] == 1
    expect(client.put(f"{other}/cin", json={"cin": cin}), 409)
    expect(client.put(f"{path}/cin", json={"cin": changed_cin}), 409)

    # Admin can use the same module and records. A format-valid number is
    # pending, and a claimed match needs complete attested observations.
    login(client, members["ADMIN"])
    body = {
        "cin": cin, "expectedVersion": saved["version"], "expectedCompanyName": first["name"],
        "lookup": "Found", "registryName": first["name"], "registryStatus": "Active",
        "notes": "Synthetic test observation; not a real MCA lookup.", "attested": True,
    }
    expect(client.post(f"{path}/review", json={**body, "attested": False}), 422)
    expect(client.post(f"{path}/review", json={**body, "registryName": None}), 422)
    expect(client.post(f"{path}/review", json={**body, "expectedCompanyName": "Stale name"}), 409)
    mismatch = expect(client.post(f"{path}/review", json={**body, "registryName": second["name"]}), 200)
    assert mismatch["status"] == "Name mismatch"
    expect(client.post(f"{path}/review", json=body), 409)
    inactive = expect(client.post(f"{path}/review", json={
        **body, "expectedVersion": mismatch["version"], "registryStatus": "Strike Off",
    }), 200)
    assert inactive["status"] == "Review required"
    not_found = expect(client.post(f"{path}/review", json={
        **body, "expectedVersion": inactive["version"], "lookup": "Not found",
        "registryName": None, "registryStatus": None,
    }), 200)
    assert not_found["status"] == "Not found"
    unavailable = expect(client.post(f"{path}/review", json={
        **body, "expectedVersion": not_found["version"], "lookup": "Unavailable",
        "registryName": None, "registryStatus": None,
    }), 200)
    assert unavailable["status"] == "Unable to verify"
    matched = expect(client.post(f"{path}/review", json={
        **body, "expectedVersion": unavailable["version"],
        "registryName": first["name"].lower(), "registryStatus": "Active",
    }), 200)
    assert matched["status"] == "Manually matched"
    assert matched["review"]["reviewerId"] == members["ADMIN"]["id"]
    assert matched["review"]["method"] == "Manual MCA review"
    assert len(matched["history"]) == 6
    assert expect(client.get(base, params={"q": cin, "status": "Manually matched", "limit": 1}), 200)["items"][0]["companyId"] == first["id"]
    summary = expect(client.get(base), 200)
    assert summary["summary"]["Manually matched"] == 1
    assert sum(summary["summary"].values()) == summary["totalCompanies"] == 2

    # Renaming a company invalidates its displayed match without deleting audit evidence.
    expect(client.put(f'/api/companies/{first["id"]}', json={"name": "Renamed CIN Company"}), 200)
    stale = expect(client.get(path), 200)
    assert stale["status"] == "Review required" and stale["needsRecheck"]
    assert expect(client.get(base, params={"status": "Review required"}), 200)["total"] == 1
    assert expect(client.get(base, params={"status": "Manually matched"}), 200)["total"] == 0

    changed = expect(client.put(f"{path}/cin", json={"cin": changed_cin, "expectedVersion": stale["version"]}), 200)
    assert changed["status"] == "Pending review" and changed["review"] is None
    cleared = expect(client.put(f"{path}/cin", json={"cin": None, "expectedVersion": changed["version"]}), 200)
    assert cleared["status"] == "Not provided" and cleared["cin"] is None
    assert len(cleared["history"]) == 8
    assert any(event["status"] == "Manually matched" for event in cleared["history"])
    expect(client.put(f"{other}/cin", json={"cin": changed_cin}), 200)

    with app.state.engine.begin() as db:
        for role in ("HR_MANAGER", "INTERVIEWER", "CANDIDATE"):
            members[role] = new_user(db, role=role, name=role, email=f"{role.lower()}@example.com", password=PASSWORD)
    for role in ("CRM_USER", "RECRUITER", "HIRING_MANAGER", "HR_MANAGER", "INTERVIEWER", "CANDIDATE"):
        login(client, members[role])
        expect(client.get(base), 403)
        expect(client.get(path), 403)
        expect(client.put(f"{path}/cin", json={"cin": cin, "expectedVersion": cleared["version"]}), 403)
        expect(client.post(f"{path}/review", json=body), 403)
    login(client, members["SUPER_ADMIN"])
    expect(client.get(f"{base}/{uuid4()}"), 404)
    # CIN storage remains separate from standard company CRUD and does not
    # break deletion of an otherwise-unlinked company.
    expect(client.delete(f'/api/companies/{second["id"]}'), 204)
    expect(client.get(other), 404)


def test_cin_registration_uses_same_identifier_and_invalidates_review(platform):
    _, client, members = platform
    login(client, members["ADMIN"])
    cin = "U72900KA2020PTC123456"
    changed = "U72900KA2020PTC123457"
    company = expect(client.post("/api/crm/company-registrations/", json={
        "company": {"name": "Synthetic CIN Company"},
        "registration": {"cin": cin, "gstin": "27ABCDE1234F1Z5"},
    }), 201)
    registration = "/api/crm/company-registrations/" + company["id"]
    verification = "/api/crm/cin-verifications/" + company["id"]
    pending = expect(client.get(verification), 200)
    assert pending["cin"] == cin and pending["status"] == "Pending review"
    reviewed = expect(client.post(verification + "/review", json={
        "cin": cin, "expectedVersion": pending["version"], "expectedCompanyName": company["name"],
        "lookup": "Found", "registryName": company["name"], "registryStatus": "Active",
        "notes": "Synthetic observation", "attested": True,
    }), 200)
    updated = expect(client.put(verification + "/cin", json={
        "cin": changed, "expectedVersion": reviewed["version"],
    }), 200)
    assert updated["status"] == "Pending review" and updated["review"] is None
    assert expect(client.get(registration), 200)["cin"] == changed
    assert expect(client.get(registration), 200)["gstin"] == "27ABCDE1234F1Z5"
    expect(client.post("/api/crm/company-registrations/", json={
        "company": {"name": "Duplicate CIN Company"}, "registration": {"cin": changed},
    }), 409)
    expect(client.put(registration, json={
        "company": {"name": company["name"]}, "registration": {"cin": None},
    }), 200)
    assert expect(client.get(verification), 200)["cin"] is None
    assert expect(client.get(verification), 200)["status"] == "Not provided"


def test_cin_migration_preserves_existing_registration(database, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", database)
    config = Config(str(ROOT / "database" / "alembic.ini"))
    command.upgrade(config, "20261217_company_registration")
    engine = build_engine(database)
    company_id = str(uuid4())
    cin = "U72900KA2020PTC123456"
    try:
        schema = "hireflow_crm" if engine.dialect.name == "postgresql" else None
        with engine.begin() as db:
            prior = MetaData()
            company = Table("companies", prior, schema=schema, autoload_with=db)
            registration = Table("companyRegistrations", prior, schema=schema, autoload_with=db)
            db.execute(company.insert().values(id=company_id, name="Existing CIN company",
                       nameKey="existing cin company", status="Active", searchText="existing cin company", details={}))
            db.execute(registration.insert().values(companyId=company_id, details={"cin": cin, "gstin": "27ABCDE1234F1Z5"}))
        command.upgrade(config, "head")
        command.check(config)
        with engine.connect() as db:
            current = Table("companyCin", MetaData(), schema=schema, autoload_with=db)
            row = db.execute(select(current).where(current.c.companyId == company_id)).mappings().one()
            assert row["cin"] == cin and row["status"] == "Pending review"
            assert db.scalar(select(registration.c.details).where(registration.c.companyId == company_id))["gstin"] == "27ABCDE1234F1Z5"
    finally:
        engine.dispose()


def test_company_registration_unique_identifiers(platform):
    from sqlalchemy import select, func
    from backend.schema import companies
    app, client, members = platform
    login(client, members["ADMIN"])
    url = "/api/crm/company-registrations/"
    first_ids = {"gstin": "27ABCDE1234F1Z5", "cin": "U72900KA2020PTC123456"}
    second_ids = {"gstin": "29ABCDE1234F1Z3", "cin": "L12345MH2021PLC654321"}

    def payload(name, registration):
        return {"company": {"name": name}, "registration": registration}

    first = expect(client.post(url, json=payload("First registration", first_ids)), 201)
    second = expect(client.post(url, json=payload("Second registration", second_ids)), 201)
    first_url, second_url = url + first["id"], url + second["id"]

    for key, identifier in first_ids.items():
        duplicate = " " + identifier.lower() + " "
        error = expect(client.post(url, json=payload("Duplicate " + key, {key: duplicate})), 409)
        assert key.upper() in error["detail"]
        # Failed creation must not leave an orphan company.
        with app.state.engine.connect() as db:
            assert db.scalar(select(func.count()).select_from(companies).where(
                companies.c.name == "Duplicate " + key,
            )) == 0

        error = expect(client.put(second_url, json=payload(
            "Conflicting rename", {**second_ids, key: duplicate},
        )), 409)
        assert key.upper() in error["detail"]
        assert expect(client.get("/api/companies/" + second["id"]), 200)["name"] == "Second registration"
        saved = expect(client.get(second_url), 200)
        assert all(saved[name] == value for name, value in second_ids.items())

    # Retaining the same identifiers on the original company is valid.
    expect(client.put(first_url, json=payload("First company renamed", first_ids)), 200)
    saved = expect(client.get(first_url), 200)
    assert all(saved[key] == value for key, value in first_ids.items())

    # Empty/omitted identifiers do not conflict with other companies.
    expect(client.post(url, json=payload("Optional registration A", {})), 201)
    expect(client.post(url, json=payload("Optional registration B", {"gstin": " ", "cin": None})), 201)

    # Removing an identifier releases it for reuse.
    expect(client.put(first_url, json=payload("First company renamed", {"cin": first_ids["cin"]})), 200)
    expect(client.put(second_url, json=payload("Second registration", {
        **second_ids, "gstin": first_ids["gstin"],
    })), 200)

def test_company_registration_database_uniqueness(platform):
    import pytest
    from sqlalchemy import update
    from sqlalchemy.exc import IntegrityError
    from backend.schema import company_registrations, company_cin

    app, client, members = platform
    login(client, members["ADMIN"])
    url = "/api/crm/company-registrations/"

    first = expect(client.post(url, json={
        "company": {"name": "Database test first"},
        "registration": {
            "gstin": "27ABCDE1234F1Z5",
            "cin": "U72900KA2020PTC123456",
        },
    }), 201)

    second = expect(client.post(url, json={
        "company": {"name": "Database test second"},
        "registration": {
            "cin": "L12345MH2021PLC654321",
        },
    }), 201)

    with pytest.raises(IntegrityError):
        with app.state.engine.begin() as db:
            db.execute(
                update(company_registrations)
                .where(company_registrations.c.companyId == second["id"])
                .values(details={"gstin": "27abcde1234f1z5"})
            )

    with pytest.raises(IntegrityError):
        with app.state.engine.begin() as db:
            db.execute(
                update(company_cin)
                .where(company_cin.c.companyId == second["id"])
                .values(cin="U72900KA2020PTC123456")
            )

    assert expect(client.get(url + first["id"]), 200)["gstin"] == "27ABCDE1234F1Z5"
    assert expect(client.get(url + second["id"]), 200)["gstin"] is None


def test_management_dashboard_metrics_filters_and_permissions(platform):
    app, client, members = platform
    path = "/api/ats/reports/dashboard"
    expect(client.get(path), 401)
    login(client, members["SUPER_ADMIN"])
    company = expect(client.post("/api/companies/", json={"name": "Dashboard client"}), 201)
    recruiter, manager = members["RECRUITER"]["id"], members["HIRING_MANAGER"]["id"]
    eng = expect(client.post("/api/ats/jobs/", json={
        "name": "Backend Engineer", "companyId": company["id"], "status": "Active", "openings": 2,
        "department": "Engineering", "recruiterId": recruiter, "managerId": manager,
    }), 201)
    sales = expect(client.post("/api/ats/jobs/", json={
        "name": "Account Executive", "companyId": company["id"], "status": "Active", "openings": 1,
        "department": "Sales",
    }), 201)
    expect(client.post("/api/ats/jobs/", json={"name": "Draft role", "companyId": company["id"]}), 201)
    applications = []
    for index, job in enumerate((eng, eng, eng, sales)):
        candidate = expect(client.post("/api/ats/candidates/", json={"name": f"Dashboard applicant {index}"}), 201)
        applications.append(expect(client.post("/api/ats/applications", json={
            "candidateId": candidate["id"], "jobId": job["id"]}), 201))
    stage = lambda row, value: expect(client.put(f"/api/ats/applications/{row['id']}/stage", json={"stage": value}), 200)
    stage(applications[0], "Interview")
    stage(applications[0], "Hired")
    stage(applications[1], "Interview")
    stage(applications[3], "Offer")
    starts = datetime.now(UTC) + timedelta(days=1)
    expect(client.post("/api/ats/interviews/", json={
        "applicationId": applications[1]["id"], "interviewerId": manager,
        "startsAt": starts.isoformat(), "endsAt": (starts + timedelta(hours=1)).isoformat(),
    }), 201)

    report = expect(client.get(path), 200)
    summary = report["summary"]
    assert summary["totalJobs"] == 3 and summary["activeJobs"] == 2 and summary["openings"] == 3
    assert summary["applications"] == 4 == expect(client.get("/api/ats/applications"), 200)["total"]
    assert summary["hires"] == 1 and summary["filledOpenings"] == 1
    assert summary["interviewsScheduled"] == 1 and summary["departments"] == 2
    assert summary["pendingDecisions"] == 1 and report["pending"]["offersPending"] == 1
    assert report["pending"]["awaitingScreening"] == 1
    assert sum(row["count"] for row in report["pipeline"]) == 4
    assert report["conversion"] == {"applications": 4, "interviewed": 3, "hired": 1,
                                    "applicationToInterview": 75.0, "interviewToHire": 33.3}
    assert sum(row["applications"] for row in report["trend"]) == 4
    assert sum(row["hires"] for row in report["trend"]) == 1
    assert sum(row["interviews"] for row in report["trend"]) == 1  # future interview is plotted
    departments = {row["name"]: row for row in report["byDepartment"]}
    assert departments["Engineering"]["applications"] == 3 and departments["Engineering"]["hires"] == 1
    assert departments["Unspecified"]["jobs"] == 1
    recruiters = {row["name"]: row for row in report["byRecruiter"]}
    assert recruiters["RECRUITER"]["applications"] == 3 and recruiters["Unassigned"]["applications"] == 1
    assert report["users"]["total"] == len(members) and report["users"]["active"] == len(members)
    assert report["recentActivity"] and report["upcomingInterviews"][0]["candidate"] == "Dashboard applicant 1"

    filtered = expect(client.get(path, params={"department": "Sales"}), 200)
    assert filtered["summary"]["applications"] == 1 and filtered["summary"]["hires"] == 0
    assert [row["name"] for row in filtered["byJob"]] == ["Account Executive"]
    by_recruiter = expect(client.get(path, params={"recruiter_id": recruiter}), 200)
    assert by_recruiter["summary"]["applications"] == 3 and by_recruiter["summary"]["totalJobs"] == 1
    by_stage = expect(client.get(path, params={"stage": "Hired"}), 200)
    assert by_stage["summary"]["applications"] == 1 and by_stage["summary"]["hires"] == 1
    empty = expect(client.get(path, params={"start": "2000-01-01", "end": "2000-01-31"}), 200)
    assert all(empty["summary"][key] == 0 for key in ("applications", "hires", "interviewsScheduled", "newJobs"))
    assert len(empty["trend"]) == 31 and empty["trendInterval"] == "day"
    expect(client.get(path, params={"start": "2000-02-01", "end": "2000-01-01"}), 422)
    expect(client.get(path, params={"department": "Unknown"}), 404)
    expect(client.get(path, params={"recruiter_id": str(uuid4())}), 404)
    from zoneinfo import ZoneInfo
    for zone in ("Pacific/Kiritimati", "Etc/GMT+12"):
        expect(client.put("/api/auth/preferences", json={"timezone": zone, "notify": True}), 200)
        local_today = datetime.now(ZoneInfo(zone)).date()
        today = expect(client.get(path, params={"start": local_today.isoformat(), "end": local_today.isoformat()}), 200)
        assert today["summary"]["applications"] == 4 and today["filters"]["timezone"] == zone
        other_day = (local_today - timedelta(days=1)).isoformat()
        assert expect(client.get(path, params={"start": other_day, "end": other_day}), 200)["summary"]["applications"] == 0

    login(client, members["HIRING_MANAGER"])
    scoped = expect(client.get(path), 200)
    assert scoped["summary"]["totalJobs"] == 1 and scoped["summary"]["applications"] == 3
    assert "users" not in scoped
    assert [row["name"] for row in scoped["options"]["jobs"]] == ["Backend Engineer"]
    assert scoped["options"]["departments"] == ["Engineering"]
    expect(client.get(path, params={"job_id": sales["id"]}), 404)
    expect(client.get(path, params={"department": "Sales"}), 404)

    login(client, members["RECRUITER"])
    own = expect(client.get(path), 200)
    assert "users" not in own
    assert [row["name"] for row in own["byRecruiter"]] == ["RECRUITER"]
    assert [row["id"] for row in own["options"]["recruiters"]] == [recruiter]
    expect(client.get(path, params={"recruiter_id": members["ADMIN"]["id"]}), 403)

    login(client, members["CRM_USER"])
    expect(client.get(path), 403)
