import asyncio
import logging

import pytest
from sqlalchemy import func, select, update
from sqlalchemy import inspect
from alembic import command
from alembic.config import Config

from backend import automation_api as automation
from backend import ats_api
from backend import schema as t
from backend.auth import now
from backend.db import build_engine
from test_platform import expect, login
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_automation_settings_permissions_and_immutable_versions(platform):
    app, staff, members = platform
    login(staff, members["ADMIN"])
    assert expect(staff.get("/api/automation/settings"), 200)["enabled"] is False
    expect(staff.patch("/api/automation/settings", json={"enabled": True, "mode": "FULL"}), 200)
    workflow = expect(staff.post("/api/automation/workflows", json={
        "name": "Stage workflow", "triggerEvent": "ats.application.stage_changed",
        "triggerConfig": {}, "actions": [{"type": "notify", "config": {
            "recipientIds": [members["ADMIN"]["id"]], "message": "Application moved"}}],
    }), 201)
    first_version = workflow["currentVersion"]
    changed = expect(staff.put(f"/api/automation/workflows/{workflow['id']}", json={
        "name": "Stage workflow v2", "triggerEvent": "ats.application.stage_changed",
        "triggerConfig": {}, "actions": [],
    }), 200)
    assert changed["currentVersion"] == first_version + 1
    with app.state.engine.connect() as db:
        saved = db.execute(select(t.automation_versions.c.definition).where(
            t.automation_versions.c.workflowId == workflow["id"]).order_by(t.automation_versions.c.version)).scalars().all()
    assert len(saved) == 2
    assert len(saved[0]["actions"]) == 1
    assert saved[1]["actions"] == []
    login(staff, members["CRM_USER"])
    expect(staff.get("/api/automation/settings"), 403)
    expect(staff.post(f"/api/automation/workflows/{workflow['id']}/activate"), 403)


def test_conditions_and_or_and_validation():
    payload = {"stage": "Interview", "score": 85}
    assert automation.conditions_match({"logic": "AND", "conditions": [
        {"field": "stage", "operator": "eq", "value": "Interview"},
        {"field": "score", "operator": "gte", "value": 80},
    ]}, payload)
    assert automation.conditions_match({"logic": "OR", "conditions": [
        {"field": "stage", "operator": "eq", "value": "Rejected"},
        {"field": "score", "operator": "gte", "value": 80},
    ]}, payload)
    assert not automation.conditions_match({"logic": "AND", "conditions": [
        {"field": "stage", "operator": "eq", "value": "Interview"},
        {"field": "score", "operator": "gt", "value": 90},
    ]}, payload)
    assert not automation.conditions_match({"logic": "OR", "conditions": [
        {"field": "stage", "operator": "exists", "value": False},
        {"field": "missing", "operator": "eq", "value": 1},
    ]}, payload)


def test_automation_migration_upgrade_and_downgrade(database, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", database)
    config = Config(str(ROOT / "database" / "alembic.ini"))
    command.upgrade(config, "head")
    engine = build_engine(database)
    automation_schema = "hireflow_automation" if engine.dialect.name == "postgresql" else None
    expected = {"settings", "workflows", "workflowVersions", "events", "runs", "actionAttempts", "actionAttemptLogs"}
    assert expected <= set(inspect(engine).get_table_names(schema=automation_schema))
    inspector = inspect(engine)
    event_unique = inspector.get_unique_constraints("events", schema=automation_schema)
    assert any(item["column_names"] == ["eventName", "eventKey"] for item in event_unique)
    attempt_unique = inspector.get_unique_constraints("actionAttemptLogs", schema=automation_schema)
    assert any(item["column_names"] == ["actionId", "attempt"] for item in attempt_unique)
    run_indexes = inspector.get_indexes("runs", schema=automation_schema)
    assert {"availableAt", "status"} <= {column for index in run_indexes for column in index["column_names"]}
    command.downgrade(config, "20261207_hr_preferences")
    assert not expected.intersection(inspect(engine).get_table_names(schema=automation_schema))
    command.upgrade(config, "head")
    assert expected <= set(inspect(engine).get_table_names(schema=automation_schema))
    engine.dispose()


def test_event_idempotency_manual_approval_delay_and_run_controls(platform, monkeypatch):
    app, staff, members = platform
    # Keep the app's background worker idle so this test can exercise each transition synchronously.
    real_process = automation.process_run
    monkeypatch.setattr(automation, "process_run", lambda _engine: False)
    login(staff, members["ADMIN"])
    expect(staff.patch("/api/automation/settings", json={"enabled": True, "mode": "ASSISTED"}), 200)
    workflow = expect(staff.post("/api/automation/workflows", json={
        "name": "Delayed notice", "triggerEvent": "ats.application.created", "enabled": True,
        "actions": [
            {"type": "delay", "config": {"seconds": 2}},
            {"type": "notify", "config": {"recipientIds": [members["ADMIN"]["id"]], "message": "New application", "requiresApproval": True}},
        ],
    }), 201)
    with app.state.engine.begin() as db:
        first_event = automation.publish_event(db, event_name="ats.application.created", event_key="application:1",
            entity_type="application", entity_id="application-1", payload={"stage": "Applied"})
        duplicate_event = automation.publish_event(db, event_name="ats.application.created", event_key="application:1",
            entity_type="application", entity_id="application-1", payload={"stage": "Applied"})
        assert first_event["eventId"] == duplicate_event["eventId"]
        assert first_event["runIds"] == duplicate_event["runIds"]
        assert len(first_event["runIds"]) == 1
        assert db.scalar(select(func.count()).select_from(t.automation_events)) == 1
        assert db.scalar(select(func.count()).select_from(t.automation_runs)) == 1

    with app.state.engine.begin() as db:
        run_id = db.scalar(select(t.automation_runs.c.id))
    assert real_process(app.state.engine)
    with app.state.engine.begin() as db:
        run = db.execute(select(t.automation_runs).where(t.automation_runs.c.id == run_id)).mappings().one()
        delay = db.execute(select(t.automation_actions).where(t.automation_actions.c.runId == run_id)).mappings().one()
        assert run["status"] == "queued"
        assert delay["status"] == "scheduled"
        db.execute(update(t.automation_runs).where(t.automation_runs.c.id == run_id).values(availableAt=now()))
    assert real_process(app.state.engine)
    with app.state.engine.begin() as db:
        manual = db.execute(select(t.automation_actions).where(t.automation_actions.c.runId == run_id,
            t.automation_actions.c.actionIndex == 1)).mappings().one()
    assert manual["status"] == "awaiting_approval"
    expect(staff.post(f"/api/automation/approvals/{manual['id']}/approve", json={"decisionNote": "Approved"}), 200)
    assert real_process(app.state.engine)
    with app.state.engine.begin() as db:
        assert db.scalar(select(t.automation_runs.c.status).where(t.automation_runs.c.id == run_id)) == "completed"
        assert db.scalar(select(func.count()).select_from(t.notifications)) == 1
    expect(staff.post(f"/api/automation/runs/{run_id}/pause", json={}), 409)


def test_manual_mode_requires_explicit_action_execution(platform, monkeypatch):
    app, staff, members = platform
    real_process = automation.process_run
    monkeypatch.setattr(automation, "process_run", lambda _engine: False)
    login(staff, members["ADMIN"])
    expect(staff.patch("/api/automation/settings", json={"enabled": True, "mode": "MANUAL"}), 200)
    workflow = expect(staff.post("/api/automation/workflows", json={
        "name": "Manual workflow", "triggerEvent": "crm.company.created", "enabled": True,
        "actions": [{"type": "notify", "config": {"recipientIds": [members["ADMIN"]["id"]], "message": "Company created"}}],
    }), 201)
    with app.state.engine.begin() as db:
        automation.publish_event(db, event_name="crm.company.created", event_key="company:manual",
            entity_type="company", entity_id="company-1", payload={"name": "Example"})
        run_id = db.scalar(select(t.automation_runs.c.id).where(
            t.automation_runs.c.workflowVersionId.in_(select(t.automation_versions.c.id).where(
                t.automation_versions.c.workflowId == workflow["id"]))))
    assert real_process(app.state.engine)
    with app.state.engine.begin() as db:
        manual = db.execute(select(t.automation_actions).where(t.automation_actions.c.runId == run_id)).mappings().one()
        assert manual["status"] == "manual"
    expect(staff.post(f"/api/automation/runs/{run_id}/actions/{manual['id']}/execute", json={}), 200)
    assert real_process(app.state.engine)
    with app.state.engine.begin() as db:
        assert db.scalar(select(t.automation_runs.c.status).where(t.automation_runs.c.id == run_id)) == "completed"


def test_retry_resume_and_workflow_pause_resume(platform, monkeypatch):
    app, staff, members = platform
    real_process = automation.process_run
    monkeypatch.setattr(automation, "process_run", lambda _engine: False)
    login(staff, members["ADMIN"])
    expect(staff.patch("/api/automation/settings", json={"enabled": True, "mode": "FULL"}), 200)
    workflow = expect(staff.post("/api/automation/workflows", json={
        "name": "Retry workflow", "triggerEvent": "crm.lead.created", "enabled": True,
        "actions": [{"type": "notify", "config": {"recipientIds": [members["CRM_USER"]["id"]], "message": "Lead"}}],
    }), 201)
    with app.state.engine.begin() as db:
        db.execute(update(t.users).where(t.users.c.id == members["CRM_USER"]["id"]).values(active=False))
    with app.state.engine.begin() as db:
        automation.publish_event(db, event_name="crm.lead.created", event_key="lead:1", entity_type="lead",
            entity_id="lead-1", payload={"stage": "New"})
        run_id = db.scalar(select(t.automation_runs.c.id))
    expect(staff.post(f"/api/automation/runs/{run_id}/pause", json={}), 200)
    expect(staff.post(f"/api/automation/runs/{run_id}/resume", json={}), 200)
    expect(staff.post(f"/api/automation/workflows/{workflow['id']}/pause"), 200)
    assert not real_process(app.state.engine)
    with app.state.engine.begin() as db:
        assert db.scalar(select(t.automation_runs.c.status).where(t.automation_runs.c.id == run_id)) == "paused"
    expect(staff.post(f"/api/automation/workflows/{workflow['id']}/activate"), 200)
    assert real_process(app.state.engine)
    with app.state.engine.begin() as db:
        assert db.scalar(select(t.automation_runs.c.status).where(t.automation_runs.c.id == run_id)) == "failed"
    expect(staff.post(f"/api/automation/runs/{run_id}/retry", json={}), 200)
    assert real_process(app.state.engine)
    with app.state.engine.begin() as db:
        assert db.scalar(select(t.automation_runs.c.status).where(t.automation_runs.c.id == run_id)) == "failed"
        action = db.execute(select(t.automation_actions).where(t.automation_actions.c.runId == run_id)).mappings().one()
        assert action["attempts"] == 2
        logs = db.execute(select(t.automation_action_logs).where(
            t.automation_action_logs.c.actionId == action["id"]).order_by(t.automation_action_logs.c.attempt)).mappings().all()
        assert [log["status"] for log in logs] == ["failed", "failed"]
        assert [log["attempt"] for log in logs] == [1, 2]
    detail = expect(staff.get(f"/api/automation/runs/{run_id}"), 200)
    assert [log["attempt"] for log in detail["actions"][0]["attemptLogs"]] == [1, 2]
    expect(staff.post(f"/api/automation/runs/{run_id}/retry", json={}), 200)
    expect(staff.get(f"/api/automation/runs/{run_id}"), 200)


def test_cors_allows_patch_preflight(platform):
    app, staff, _ = platform
    response = staff.options("/api/automation/settings", headers={
        "Origin": app.state.settings.origins[0],
        "Access-Control-Request-Method": "PATCH",
        "Access-Control-Request-Headers": "content-type",
    })
    assert response.status_code == 200
    assert "PATCH" in response.headers["access-control-allow-methods"]


def test_unexpected_action_exception_is_persisted_as_failed_attempt(platform, monkeypatch):
    app, staff, members = platform
    real_process = automation.process_run
    monkeypatch.setattr(automation, "process_run", lambda _engine: False)
    login(staff, members["ADMIN"])
    expect(staff.patch("/api/automation/settings", json={"enabled": True, "mode": "FULL"}), 200)
    workflow = expect(staff.post("/api/automation/workflows", json={
        "name": "Unexpected action error", "triggerEvent": "crm.company.created", "enabled": True,
        "actions": [{"type": "notify", "config": {
            "recipientIds": [members["ADMIN"]["id"]], "message": "Company created"}}],
    }), 201)
    with app.state.engine.begin() as db:
        publication = automation.publish_event(db, event_name="crm.company.created", event_key="company:unexpected",
            entity_type="company", entity_id="company-unexpected", payload={"name": "Example"})
    run_id = publication["runIds"][0]

    def fail_notification(*_args, **_kwargs):
        raise RuntimeError("unexpected notification failure")

    monkeypatch.setattr(ats_api, "notify", fail_notification)
    assert real_process(app.state.engine)
    with app.state.engine.connect() as db:
        action = db.execute(select(t.automation_actions).where(
            t.automation_actions.c.runId == run_id)).mappings().one()
        log = db.execute(select(t.automation_action_logs).where(
            t.automation_action_logs.c.actionId == action["id"])).mappings().one()
        run_status = db.scalar(select(t.automation_runs.c.status).where(t.automation_runs.c.id == run_id))
    assert action["status"] == "failed"
    assert action["attempts"] == 1
    assert action["error"] == "unexpected notification failure"
    assert run_status == "failed"
    assert log["status"] == "failed"
    assert log["attempt"] == 1
    assert log["error"] == "unexpected notification failure"
    assert log["completedAt"] is not None


def test_worker_logs_unexpected_exception_and_continues_polling(monkeypatch, caplog):
    calls = 0

    async def fake_to_thread(_function, _engine):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("unexpected worker failure")
        raise asyncio.CancelledError

    async def no_sleep(_seconds):
        return None

    monkeypatch.setattr(asyncio, "to_thread", fake_to_thread)
    monkeypatch.setattr(asyncio, "sleep", no_sleep)
    caplog.set_level(logging.ERROR, logger=automation.logger.name)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(automation.automation_worker_loop(None, poll_seconds=0))

    assert calls == 2
    records = [record for record in caplog.records if record.getMessage() == "Automation worker iteration failed"]
    assert len(records) == 1
    assert records[0].exc_info is not None
    assert records[0].exc_info[0] is RuntimeError
