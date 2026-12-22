"""Global workflow administration and durable event dispatch."""
from datetime import timedelta
from logging import getLogger
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from .auth import ADMIN, Actor, now, require
from .db import Db
from .schema import automation_actions as actions, automation_action_logs as action_logs, automation_events as events
from .schema import automation_runs as runs, automation_settings as settings_table
from .schema import automation_versions as versions, automation_workflows as workflows
from .schema import users

router = APIRouter(prefix="/api/automation", tags=["Automation"])
MODES = {"FULL", "ASSISTED", "MANUAL"}
EVENTS = {
    "crm.company.created", "crm.company.updated", "crm.lead.created", "crm.lead.stage_changed",
    "crm.deal.stage_changed", "ats.job.published", "ats.application.created",
    "ats.application.stage_changed", "ats.interview.scheduled", "ats.interview.status_changed",
}
ACTION_TYPES = {"notify", "email", "delay"}
SETTINGS_ID = "global"
logger = getLogger(__name__)


class SettingsPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool
    mode: Literal["FULL", "ASSISTED", "MANUAL"]


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["notify", "email", "delay"]
    config: dict = Field(max_length=20)


class WorkflowCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=1000)
    triggerEvent: str
    triggerConfig: dict = Field(default_factory=dict)
    actions: list[Action] = Field(default_factory=list, max_length=20)
    enabled: bool = False


class WorkflowUpdate(WorkflowCreate):
    enabled: bool | None = None


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decisionNote: str | None = Field(default=None, max_length=1000)


def _dict(row):
    return dict(row) if row else None


def _settings(db):
    row = db.execute(select(settings_table).where(settings_table.c.id == SETTINGS_ID)).mappings().one_or_none()
    if row:
        return _dict(row)
    db.execute(insert(settings_table).values(id=SETTINGS_ID, enabled=False, mode="ASSISTED"))
    return {"id": SETTINGS_ID, "enabled": False, "mode": "ASSISTED", "updatedBy": None, "updatedAt": now()}


@router.get("/settings")
def get_settings(user: Actor, db: Db):
    require(user, ADMIN)
    row = _settings(db)
    return {"enabled": row["enabled"], "mode": row["mode"], "updatedAt": row["updatedAt"]}


@router.patch("/settings")
def patch_settings(body: SettingsPatch, user: Actor, db: Db):
    require(user, ADMIN)
    _settings(db)
    db.execute(update(settings_table).where(settings_table.c.id == SETTINGS_ID).values(
        enabled=body.enabled, mode=body.mode, updatedBy=user.id, updatedAt=now()))
    return {"enabled": body.enabled, "mode": body.mode, "updatedAt": now()}


def _validate_definition(body, db):
    if body.triggerEvent not in EVENTS:
        raise HTTPException(422, "Choose a supported automation event")
    config = body.triggerConfig
    if config and ("conditions" in config or "logic" in config):
        if config.keys() - {"logic", "conditions"} or config.get("logic", "AND") not in {"AND", "OR"}:
            raise HTTPException(422, "Trigger conditions require logic AND or OR")
        conditions = config.get("conditions")
        if not isinstance(conditions, list) or not conditions or len(conditions) > 20:
            raise HTTPException(422, "Add between 1 and 20 trigger conditions")
        operators = {"eq", "neq", "in", "contains", "gt", "gte", "lt", "lte", "exists"}
        for condition in conditions:
            if (not isinstance(condition, dict) or condition.keys() - {"field", "operator", "value"}
                    or not isinstance(condition.get("field"), str) or not condition["field"]
                    or condition.get("operator") not in operators
                    or (condition.get("operator") != "exists" and "value" not in condition)
                    or (condition.get("operator") == "exists" and not isinstance(condition.get("value"), bool))):
                raise HTTPException(422, "Trigger condition is invalid")
    elif not isinstance(config, dict):
        raise HTTPException(422, "Trigger conditions must be an object")
    recipients = set()
    for action in body.actions:
        config = action.config
        allowed = ({"requiresApproval", "seconds"} if action.type == "delay" else
                   {"requiresApproval", "path", "message", "recipientIds"} if action.type == "notify" else
                   {"requiresApproval", "path", "message", "recipientId", "subject"})
        if config.keys() - allowed:
            raise HTTPException(422, "Action contains unsupported settings")
        if "requiresApproval" in config and not isinstance(config["requiresApproval"], bool):
            raise HTTPException(422, "requiresApproval must be a boolean")
        if action.type == "delay":
            if not isinstance(config.get("seconds"), int) or isinstance(config.get("seconds"), bool) or not 1 <= config["seconds"] <= 30 * 24 * 3600:
                raise HTTPException(422, "Delay must be between 1 second and 30 days")
        elif action.type == "notify":
            if (not isinstance(config.get("recipientIds"), list) or not config["recipientIds"]
                    or any(not isinstance(value, str) or not value for value in config["recipientIds"])):
                raise HTTPException(422, "Notification actions require recipientIds")
            recipients.update(config["recipientIds"])
            if not isinstance(config.get("message"), str) or not config["message"].strip() or len(config["message"]) > 300:
                raise HTTPException(422, "Notification actions require a message of at most 300 characters")
            if "{" in config["message"] or "}" in config["message"]:
                raise HTTPException(422, "Message templates are not supported")
            if not isinstance(config.get("path", "/ats"), str) or not config.get("path", "/ats").startswith("/"):
                raise HTTPException(422, "Notification path must be an app-relative path")
        else:
            if not isinstance(config.get("recipientId"), str) or not config["recipientId"]:
                raise HTTPException(422, "Email actions require a recipientId")
            recipients.add(config["recipientId"])
            if not isinstance(config.get("subject"), str) or not config["subject"].strip() or len(config["subject"]) > 160:
                raise HTTPException(422, "Email actions require a subject of at most 160 characters")
            if not isinstance(config.get("message"), str) or not config["message"].strip() or len(config["message"]) > 4000:
                raise HTTPException(422, "Email actions require a message of at most 4000 characters")
            if "{" in config["message"] or "}" in config["message"]:
                raise HTTPException(422, "Message templates are not supported")
    if recipients:
        active = set(db.execute(select(users.c.id).where(users.c.id.in_(recipients),
            users.c.active.is_(True), users.c.deletedAt.is_(None))).scalars())
        if active != recipients:
            raise HTTPException(422, "Choose active recipients for every action")


def _workflow_payload(row, definition=None):
    result = {key: row[key] for key in ("id", "name", "description", "triggerEvent", "triggerConfig", "enabled", "currentVersion", "archivedAt", "createdAt", "updatedAt") if key in row}
    if "currentVersion" in result:
        result["version"] = result["currentVersion"]
        result["status"] = "active" if result["enabled"] else "paused"
    if definition is not None:
        result["definition"] = definition
    return result


@router.get("/workflows")
def list_workflows(user: Actor, db: Db, page: Annotated[int, Query(ge=1)] = 1, limit: Annotated[int, Query(ge=1, le=100)] = 25):
    require(user, ADMIN)
    query = select(workflows).where(workflows.c.archivedAt.is_(None)).order_by(workflows.c.updatedAt.desc(), workflows.c.id)
    total = db.scalar(select(func.count()).select_from(workflows).where(workflows.c.archivedAt.is_(None)))
    rows = db.execute(query.offset((page - 1) * limit).limit(limit)).mappings().all()
    return {"items": [_workflow_payload(row) for row in rows], "total": total, "page": page, "limit": limit}


def _save_new_version(db, user, workflow_id, body, *, create=False):
    _validate_definition(body, db)
    stamp = now()
    definition = {"triggerEvent": body.triggerEvent, "triggerConfig": body.triggerConfig,
                  "actions": [action.model_dump() for action in body.actions]}
    if create:
        workflow_id = str(uuid4())
        version_num = 1
        db.execute(insert(workflows).values(id=workflow_id, name=body.name, description=body.description,
            triggerEvent=body.triggerEvent, triggerConfig=body.triggerConfig, enabled=body.enabled,
            currentVersion=version_num, createdBy=user.id, createdAt=stamp, updatedAt=stamp))
    else:
        previous = db.execute(select(workflows).where(workflows.c.id == workflow_id,
            workflows.c.archivedAt.is_(None)).with_for_update()).mappings().one_or_none()
        if not previous:
            raise HTTPException(404, "Workflow not found")
        version_num = previous["currentVersion"] + 1
        db.execute(update(workflows).where(workflows.c.id == workflow_id).values(name=body.name,
            description=body.description, triggerEvent=body.triggerEvent, triggerConfig=body.triggerConfig,
            enabled=previous["enabled"] if body.enabled is None else body.enabled,
            currentVersion=version_num, updatedAt=stamp))
    version_id = str(uuid4())
    db.execute(insert(versions).values(id=version_id, workflowId=workflow_id, version=version_num,
        definition=definition, createdBy=user.id, createdAt=stamp))
    row = db.execute(select(workflows).where(workflows.c.id == workflow_id)).mappings().one()
    return _workflow_payload(row, definition)


@router.post("/workflows", status_code=201)
def create_workflow(body: WorkflowCreate, user: Actor, db: Db):
    require(user, ADMIN)
    return _save_new_version(db, user, None, body, create=True)


@router.get("/workflows/{workflow_id}")
def get_workflow(workflow_id: str, user: Actor, db: Db):
    require(user, ADMIN)
    row = db.execute(select(workflows).where(workflows.c.id == workflow_id,
        workflows.c.archivedAt.is_(None))).mappings().one_or_none()
    if not row:
        raise HTTPException(404, "Workflow not found")
    version = db.execute(select(versions.c.definition).where(versions.c.workflowId == workflow_id,
        versions.c.version == row["currentVersion"])).scalar_one()
    return _workflow_payload(row, version)


@router.put("/workflows/{workflow_id}")
def update_workflow(workflow_id: str, body: WorkflowUpdate, user: Actor, db: Db):
    require(user, ADMIN)
    return _save_new_version(db, user, workflow_id, body)


@router.post("/workflows/{workflow_id}/activate")
def activate_workflow(workflow_id: str, user: Actor, db: Db):
    require(user, ADMIN)
    changed = db.execute(update(workflows).where(workflows.c.id == workflow_id,
        workflows.c.archivedAt.is_(None)).values(enabled=True, updatedAt=now())).rowcount
    if not changed:
        raise HTTPException(404, "Workflow not found")
    version_ids = select(versions.c.id).where(versions.c.workflowId == workflow_id)
    db.execute(update(runs).where(runs.c.workflowVersionId.in_(version_ids), runs.c.status == "paused",
        runs.c.error == "workflow paused").values(status="queued", error=None, availableAt=now(), updatedAt=now()))
    return {"id": workflow_id, "enabled": True}


@router.post("/workflows/{workflow_id}/pause")
def pause_workflow(workflow_id: str, user: Actor, db: Db):
    require(user, ADMIN)
    changed = db.execute(update(workflows).where(workflows.c.id == workflow_id,
        workflows.c.archivedAt.is_(None)).values(enabled=False, updatedAt=now())).rowcount
    if not changed:
        raise HTTPException(404, "Workflow not found")
    version_ids = select(versions.c.id).where(versions.c.workflowId == workflow_id)
    db.execute(update(runs).where(runs.c.workflowVersionId.in_(version_ids), runs.c.status == "queued")
        .values(status="paused", error="workflow paused", updatedAt=now()))
    return {"id": workflow_id, "enabled": False}


@router.delete("/workflows/{workflow_id}", status_code=204)
def archive_workflow(workflow_id: str, user: Actor, db: Db):
    require(user, ADMIN)
    changed = db.execute(update(workflows).where(workflows.c.id == workflow_id,
        workflows.c.archivedAt.is_(None)).values(enabled=False, archivedAt=now(), updatedAt=now())).rowcount
    if not changed:
        raise HTTPException(404, "Workflow not found")


def publish_event(db, *, event_name, event_key, entity_type, entity_id, payload, actor_id=None, occurred_at=None):
    """Persist and enqueue one source event inside the caller's domain transaction."""
    if event_name not in EVENTS:
        raise ValueError(f"Unsupported automation event: {event_name}")
    dialect_insert = pg_insert if db.dialect.name == "postgresql" else sqlite_insert
    event_id = str(uuid4())
    inserted = db.execute(dialect_insert(events).values(id=event_id, eventName=event_name,
        eventKey=event_key, occurredAt=occurred_at or now(), actorId=actor_id, entityType=entity_type,
        entityId=str(entity_id), payload=payload).on_conflict_do_nothing(
            index_elements=[events.c.eventName, events.c.eventKey]).returning(events.c.id)).scalar_one_or_none()
    if not inserted:
        existing_id = db.execute(select(events.c.id).where(events.c.eventName == event_name,
            events.c.eventKey == event_key)).scalar_one()
        existing_runs = db.execute(select(runs.c.id).where(runs.c.eventId == existing_id).order_by(runs.c.id)).scalars().all()
        return {"eventId": existing_id, "runIds": existing_runs}
    global_settings = db.execute(select(settings_table.c.enabled, settings_table.c.mode).where(
        settings_table.c.id == SETTINGS_ID)).one_or_none()
    if not global_settings or not global_settings.enabled:
        return {"eventId": inserted, "runIds": []}
    active = db.execute(select(workflows, versions.c.id.label("versionId"), versions.c.definition)
        .join(versions, and_(versions.c.workflowId == workflows.c.id,
                             versions.c.version == workflows.c.currentVersion))
        .where(workflows.c.enabled.is_(True), workflows.c.archivedAt.is_(None),
               workflows.c.triggerEvent == event_name)).mappings().all()
    for workflow in active:
        if not conditions_match(workflow["triggerConfig"], payload):
            continue
        run_id = str(uuid4())
        db.execute(insert(runs).values(id=run_id, eventId=inserted, workflowVersionId=workflow["versionId"],
            status="queued", availableAt=now(), attempts=0, createdAt=now(), updatedAt=now()))
    # Return references in the same stable order as duplicate publications.
    persisted_run_ids = db.execute(select(runs.c.id).where(runs.c.eventId == inserted)
        .order_by(runs.c.id)).scalars().all()
    return {"eventId": inserted, "runIds": persisted_run_ids}


def conditions_match(config, payload):
    """Match persisted event payload fields using the configured AND/OR group."""
    if not config:
        return True
    if "conditions" not in config:
        return all(payload.get(field) == expected for field, expected in config.items())
    matched = []
    for condition in config["conditions"]:
        field, operator, expected = condition["field"], condition["operator"], condition.get("value")
        exists, actual = field in payload, payload.get(field)
        try:
            if operator == "exists":
                result = exists is expected
            elif operator == "eq":
                result = exists and actual == expected
            elif operator == "neq":
                result = exists and actual != expected
            elif operator == "in":
                result = exists and actual in expected
            elif operator == "contains":
                result = exists and expected in actual
            elif operator == "gt":
                result = exists and actual > expected
            elif operator == "gte":
                result = exists and actual >= expected
            elif operator == "lt":
                result = exists and actual < expected
            else:
                result = exists and actual <= expected
        except TypeError:
            result = False
        matched.append(result)
    return all(matched) if config.get("logic", "AND") == "AND" else any(matched)


def process_run(engine):
    """Claim one due run and execute its durable, database-only actions."""
    stamp, claim_token = now(), str(uuid4())
    with engine.begin() as db:
        if db.dialect.name == "sqlite":
            db.exec_driver_sql("BEGIN IMMEDIATE")
        row = db.execute(select(runs).where(runs.c.status == "queued", runs.c.availableAt <= stamp)
            .order_by(runs.c.availableAt, runs.c.id).limit(1).with_for_update(skip_locked=True)).mappings().first()
        if not row:
            return False
        db.execute(update(runs).where(runs.c.id == row["id"], runs.c.status == "queued").values(
            status="running", claimToken=claim_token, claimedAt=stamp, updatedAt=stamp, attempts=row["attempts"] + 1))
        run_id, version_id = row["id"], row["workflowVersionId"]
        workflow_enabled = db.scalar(select(workflows.c.enabled).join(
            versions, versions.c.workflowId == workflows.c.id).where(versions.c.id == version_id))
        if not workflow_enabled:
            db.execute(update(runs).where(runs.c.id == run_id).values(
                status="paused", error="workflow paused", updatedAt=stamp))
            return True
        definition = db.execute(select(versions.c.definition).where(versions.c.id == version_id)).scalar_one()
        event = db.execute(select(events).where(events.c.id == row["eventId"])).mappings().one()
        global_settings = _settings(db)
        if not global_settings["enabled"]:
            db.execute(update(runs).where(runs.c.id == run_id).values(status="skipped", updatedAt=stamp))
            return True
        pending_status = None
        for index, action in enumerate(definition.get("actions", [])):
            config = action["config"]
            requiring_approval = bool(config.get("requiresApproval"))
            prior = db.execute(select(actions).where(actions.c.runId == run_id,
                actions.c.actionIndex == index).with_for_update()).mappings().one_or_none()
            automatic = bool(prior and prior["status"] in {"approved", "manual_ready"}) or global_settings["mode"] == "FULL" or (
                global_settings["mode"] == "ASSISTED" and not requiring_approval)
            if prior and prior["status"] in {"completed", "rejected", "awaiting_approval", "manual"}:
                if prior["status"] == "rejected":
                    db.execute(update(runs).where(runs.c.id == run_id).values(status="rejected", updatedAt=stamp))
                    return True
                if prior["status"] in {"awaiting_approval", "manual"}:
                    pending_status = prior["status"]
                    break
                continue
            if not automatic:
                status_value = "awaiting_approval" if global_settings["mode"] == "ASSISTED" else "manual"
                if prior:
                    db.execute(update(actions).where(actions.c.id == prior["id"]).values(status=status_value, updatedAt=stamp))
                else:
                    db.execute(insert(actions).values(id=str(uuid4()), runId=run_id, actionIndex=index,
                        actionType=action["type"], status=status_value, config=config, attempts=0,
                        createdAt=stamp, updatedAt=stamp))
                pending_status = status_value
                break
            if action["type"] == "delay":
                if prior and prior["status"] == "scheduled":
                    latest_log = db.execute(select(action_logs.c.id).where(
                        action_logs.c.actionId == prior["id"]).order_by(action_logs.c.attempt.desc()).limit(1)).scalar_one_or_none()
                    if latest_log:
                        db.execute(update(action_logs).where(action_logs.c.id == latest_log).values(
                            status="completed", result={"completedAt": stamp.isoformat()}, completedAt=stamp))
                    db.execute(update(actions).where(actions.c.id == prior["id"]).values(
                        status="completed", result={"completedAt": stamp.isoformat()}, updatedAt=stamp))
                    continue
                action_id = prior["id"] if prior else str(uuid4())
                attempt_no = (prior["attempts"] if prior else 0) + 1
                if prior:
                    db.execute(update(actions).where(actions.c.id == action_id).values(
                        status="scheduled", attempts=attempt_no, updatedAt=stamp))
                else:
                    db.execute(insert(actions).values(id=action_id, runId=run_id, actionIndex=index,
                        actionType="delay", status="scheduled", config=config, attempts=attempt_no,
                        createdAt=stamp, updatedAt=stamp))
                db.execute(insert(action_logs).values(id=str(uuid4()), actionId=action_id, attempt=attempt_no,
                    status="scheduled", result={"seconds": config["seconds"]}, startedAt=stamp))
                db.execute(update(runs).where(runs.c.id == run_id).values(status="queued",
                    availableAt=stamp + timedelta(seconds=config["seconds"]), claimToken=None, updatedAt=stamp))
                return True
            action_id = prior["id"] if prior else str(uuid4())
            if not prior:
                db.execute(insert(actions).values(id=action_id, runId=run_id, actionIndex=index,
                    actionType=action["type"], status="running", config=config, attempts=0,
                    createdAt=stamp, updatedAt=stamp))
            elif prior["status"] == "completed":
                continue
            attempt_no = (prior["attempts"] if prior else 0) + 1
            log_id = str(uuid4())
            db.execute(insert(action_logs).values(id=log_id, actionId=action_id, attempt=attempt_no,
                status="running", startedAt=stamp))
            try:
                with db.begin_nested():
                    recipients = config.get("recipientIds", []) if action["type"] == "notify" else [config.get("recipientId")]
                    valid = db.execute(select(users.c.id).where(users.c.id.in_([r for r in recipients if r]),
                        users.c.active.is_(True), users.c.deletedAt.is_(None))).scalars().all() if recipients else []
                    if not valid or (action["type"] == "email" and len(valid) != 1):
                        raise ValueError("Action recipient is not an active user")
                    if action["type"] == "notify":
                        from .ats_api import notify
                        notify(db, valid, config["message"], config.get("path", "/ats"), event["actorId"])
                        result = {"recipientCount": len(valid)}
                    else:
                        from .outbound_mail import queue_candidate_mail
                        queue_candidate_mail(db, valid[0], config["subject"], config["message"], config.get("path", "/ats"),
                                             required_delivery=bool(config.get("requiresApproval")))
                        result = {"queued": True}
                db.execute(update(actions).where(actions.c.id == action_id).values(status="completed", result=result,
                    attempts=attempt_no, error=None, updatedAt=stamp))
                db.execute(update(action_logs).where(action_logs.c.id == log_id).values(
                    status="completed", result=result, completedAt=stamp))
            except Exception as exc:
                db.execute(update(actions).where(actions.c.id == action_id).values(status="failed", error=str(exc),
                    attempts=attempt_no, updatedAt=stamp))
                db.execute(update(action_logs).where(action_logs.c.id == log_id).values(
                    status="failed", error=str(exc), completedAt=stamp))
                db.execute(update(runs).where(runs.c.id == run_id).values(status="failed", error=str(exc), updatedAt=stamp))
                return True
        db.execute(update(runs).where(runs.c.id == run_id).values(
            status=pending_status or "completed", claimToken=None, updatedAt=stamp))
    return True


def automation_worker_loop(engine, poll_seconds=5):
    import asyncio
    from sqlalchemy.exc import SQLAlchemyError
    async def loop():
        while True:
            try:
                worked = await asyncio.to_thread(process_run, engine)
            except Exception:
                logger.exception("Automation worker iteration failed")
                worked = False
            if not worked:
                await asyncio.sleep(poll_seconds)
    return loop()


def _run_detail(db, run_id):
    row = db.execute(select(runs, events.c.eventName, events.c.eventKey, events.c.entityType,
        events.c.entityId, events.c.payload, versions.c.version, workflows.c.name.label("workflowName"))
        .join(events, events.c.id == runs.c.eventId)
        .join(versions, versions.c.id == runs.c.workflowVersionId)
        .join(workflows, workflows.c.id == versions.c.workflowId)
        .where(runs.c.id == run_id)).mappings().one_or_none()
    if not row:
        raise HTTPException(404, "Automation run not found")
    detail = dict(row)
    detail["actions"] = []
    for action in db.execute(select(actions).where(actions.c.runId == run_id).order_by(actions.c.actionIndex)).mappings():
        item = dict(action)
        item["attemptLogs"] = [dict(log) for log in db.execute(select(action_logs).where(
            action_logs.c.actionId == action["id"]).order_by(action_logs.c.attempt)).mappings().all()]
        detail["actions"].append(item)
    return detail


@router.get("/runs")
def list_runs(user: Actor, db: Db, status: str | None = None,
              workflow_id: Annotated[str | None, Query(alias="workflowId")] = None,
              page: Annotated[int, Query(ge=1)] = 1, limit: Annotated[int, Query(ge=1, le=100)] = 25):
    require(user, ADMIN)
    filters = []
    if status:
        filters.append(runs.c.status == status)
    if workflow_id:
        filters.append(runs.c.workflowVersionId.in_(select(versions.c.id).where(versions.c.workflowId == workflow_id)))
    total = db.scalar(select(func.count()).select_from(runs).where(*filters))
    rows = db.execute(select(runs, events.c.eventName, workflows.c.name.label("workflowName"))
        .join(events, events.c.id == runs.c.eventId).join(versions, versions.c.id == runs.c.workflowVersionId)
        .join(workflows, workflows.c.id == versions.c.workflowId).where(*filters)
        .order_by(runs.c.createdAt.desc(), runs.c.id).offset((page - 1) * limit).limit(limit)).mappings().all()
    return {"items": [dict(row) for row in rows], "total": total, "page": page, "limit": limit}


@router.get("/runs/{run_id}")
def get_run(run_id: str, user: Actor, db: Db):
    require(user, ADMIN)
    return _run_detail(db, run_id)


def set_run_state(run_id, user, db, expected, state, *, retry=False):
    require(user, ADMIN)
    row = db.execute(select(runs).where(runs.c.id == run_id).with_for_update()).mappings().one_or_none()
    if not row:
        raise HTTPException(404, "Automation run not found")
    if row["status"] not in expected:
        raise HTTPException(409, f"Run in {row['status']} state cannot be changed to {state}")
    stamp = now()
    values = {"status": state, "updatedAt": stamp}
    if state == "queued":
        values.update(availableAt=stamp, claimedAt=None, claimToken=None)
    if retry:
        values["error"] = None
    db.execute(update(runs).where(runs.c.id == run_id).values(**values))
    return {"id": run_id, "status": state}


@router.post("/runs/{run_id}/pause")
def pause_run(run_id: str, user: Actor, db: Db):
    return set_run_state(run_id, user, db, {"queued", "awaiting_approval", "manual"}, "paused")


@router.post("/runs/{run_id}/resume")
def resume_run(run_id: str, user: Actor, db: Db):
    return set_run_state(run_id, user, db, {"paused"}, "queued")


@router.post("/runs/{run_id}/retry")
def retry_run(run_id: str, user: Actor, db: Db):
    return set_run_state(run_id, user, db, {"failed"}, "queued", retry=True)


@router.get("/approvals")
def list_approvals(user: Actor, db: Db, status: str = "awaiting_approval",
                   page: Annotated[int, Query(ge=1)] = 1, limit: Annotated[int, Query(ge=1, le=100)] = 25):
    require(user, ADMIN)
    if status not in {"awaiting_approval", "approved", "rejected"}:
        raise HTTPException(422, "Unsupported approval status")
    query = select(actions, runs.c.id.label("runId"), workflows.c.name.label("workflowName"), events.c.eventName)
    query = query.join(runs, runs.c.id == actions.c.runId).join(events, events.c.id == runs.c.eventId)
    query = query.join(versions, versions.c.id == runs.c.workflowVersionId).join(workflows, workflows.c.id == versions.c.workflowId)
    total = db.scalar(select(func.count()).select_from(actions).where(actions.c.status == status))
    rows = db.execute(query.where(actions.c.status == status).order_by(actions.c.createdAt.desc(), actions.c.id)
        .offset((page - 1) * limit).limit(limit)).mappings().all()
    return {"items": [dict(row) for row in rows], "total": total, "page": page, "limit": limit}


def decide(approval_id, body, user, db, decision):
    require(user, ADMIN)
    row = db.execute(select(actions).where(actions.c.id == approval_id).with_for_update()).mappings().one_or_none()
    if not row or row["status"] != "awaiting_approval":
        raise HTTPException(404, "Pending approval not found")
    run = db.execute(select(runs.c.status).where(runs.c.id == row["runId"]).with_for_update()).scalar_one()
    stamp = now()
    db.execute(update(actions).where(actions.c.id == approval_id).values(status=decision,
        decisionNote=body.decisionNote, decidedBy=user.id, decidedAt=stamp, updatedAt=stamp))
    if run != "paused":
        db.execute(update(runs).where(runs.c.id == row["runId"]).values(
            status="queued", availableAt=stamp, updatedAt=stamp))
    return {"id": approval_id, "status": decision}


@router.post("/approvals/{approval_id}/approve")
def approve(approval_id: str, body: Decision, user: Actor, db: Db):
    return decide(approval_id, body, user, db, "approved")


@router.post("/approvals/{approval_id}/reject")
def reject(approval_id: str, body: Decision, user: Actor, db: Db):
    return decide(approval_id, body, user, db, "rejected")


@router.post("/runs/{run_id}/actions/{action_id}/execute")
def execute_manually(run_id: str, action_id: str, body: Decision, user: Actor, db: Db):
    """Queue one action after an authorized human explicitly requests it."""
    require(user, ADMIN)
    row = db.execute(select(actions).where(actions.c.id == action_id, actions.c.runId == run_id)
        .with_for_update()).mappings().one_or_none()
    if not row or row["status"] != "manual":
        raise HTTPException(404, "Manual action not found")
    run_status = db.scalar(select(runs.c.status).where(runs.c.id == run_id).with_for_update())
    db.execute(update(actions).where(actions.c.id == action_id).values(
        status="manual_ready", decisionNote=body.decisionNote, decidedBy=user.id,
        decidedAt=now(), updatedAt=now()))
    if run_status != "paused":
        db.execute(update(runs).where(runs.c.id == run_id).values(status="queued", availableAt=now(), updatedAt=now()))
    return {"id": action_id, "status": "paused" if run_status == "paused" else "queued"}
