from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, ValidationError, create_model
from sqlalchemy import Table, delete, func, insert, select, update

from .auth import Actor, now, require
from .candidate_identity import phone_key
from .contracts import Id
from .crm_metrics import FollowupFilter, followup_bucket, lead_source, report_date
from .db import Db


@dataclass(frozen=True)
class Resource:
    table: Table
    model: type[BaseModel]
    read_roles: frozenset[str]
    write_roles: frozenset[str]
    before_save: Callable | None = None
    before_delete: Callable | None = None
    scope: Callable | None = None
    fields: dict | None = None


def read_filters(spec, user):
    """Apply the resource's exact read permission and row scope to lists/reports."""
    require(user, spec.read_roles)
    return spec.scope(spec.table, user) if spec.scope else ()


def new_id():
    return str(uuid4())


def data(row):
    record = dict(row)
    result = {
        **record.pop("details"),
        **{
            key: (value.replace(tzinfo=UTC) if isinstance(value, datetime) and value.tzinfo is None else value)
            for key, value in record.items() if key not in {"searchText", "emailKey", "nameKey", "phoneKey"}
        },
    }
    # Older activity records may have stored an empty due date. The SQL
    # follow-up bucket treats it as unscheduled; the typed list must too.
    if result.get("dueDate") == "":
        result["dueDate"] = None
    return result


def find(db, table, row_id, *, lock=False, filters=()):
    query = select(table).where(table.c.id == row_id, *filters)
    if lock:
        query = query.with_for_update()
    return db.execute(query).mappings().one_or_none()


def required(db, table, key, **options):
    found = find(db, table, key, **options)
    if found is None:
        raise HTTPException(404, "Record not found")
    return found


def checked(db, table, key, label):
    found = find(db, table, key)
    if found is None:
        raise HTTPException(422, f"Choose an existing {label}")
    return found


def serialize(model, incoming, previous=None):
    source = {key: previous[key] for key in model.model_fields if previous and key in previous}
    try:
        return model.model_validate({**source, **incoming}).model_dump(mode="json")
    except ValidationError as exc:
        raise HTTPException(422, [
            {"loc": ["body", *error["loc"]], "msg": error["msg"], "type": error["type"]}
            for error in exc.errors()
        ]) from exc


def store(db, table, values, row_id=None):
    attributes = values.copy()
    fields = {
        column.name: attributes.pop(column.name)
        for column in table.c
        if column.name in attributes
    }
    if "nameKey" in table.c:
        fields["nameKey"] = fields["name"].casefold()
    if "emailKey" in table.c:
        fields["emailKey"] = attributes["email"].casefold() if attributes.get("email") else None
    if "phoneKey" in table.c:
        fields["phoneKey"] = phone_key(attributes.get("phone"))
    fields["searchText"] = " ".join(
        value.casefold() for field, value in values.items()
        if isinstance(value, str) and (not field.endswith("Id") and field not in {"notes", "feedback"})
    )
    fields["details"] = attributes
    fields["updatedAt"] = now()
    query = update(table).where(table.c.id == row_id) if row_id else insert(table).values(id=fields.pop("id", None) or new_id())
    return data(db.execute(query.values(fields).returning(table)).mappings().one())


def rows(db, table, *filters):
    return [data(row) for row in db.execute(
        select(table).where(*filters).order_by(table.c.createdAt.desc(), table.c.id)
    ).mappings()]


def page(db, table, filters, *, q, status, sort, page_number, limit):
    conditions = list(filters)
    if q:
        conditions.append(table.c.searchText.contains(q.casefold().strip(), autoescape=True))
    state_column = table.c.get("status", table.c.get("stage"))
    if status and state_column is not None:
        conditions.append(state_column == status)
    order = {
        "newest": table.c.createdAt.desc(), "oldest": table.c.createdAt,
        "name": func.lower(table.c.name), "-name": func.lower(table.c.name).desc(),
    }[sort]
    query = select(table).where(*conditions)
    total = db.execute(select(func.count()).select_from(table).where(*conditions)).scalar_one()
    result = db.execute(query.order_by(order, table.c.id).offset((page_number - 1) * limit).limit(limit)).mappings()
    return {"items": [data(row) for row in result], "page": page_number, "pageSize": limit, "total": total}


Sort = Literal["newest", "oldest", "name", "-name"]


def resource_router(path, spec, *, include_list=True):
    table, model = spec.table, spec.model
    label = model.__name__
    response = create_model(
        f"{label}Record", __base__=model,
        id=(Id, ...), createdAt=(datetime, ...), updatedAt=(datetime, ...),
        **(spec.fields or {}),
    )
    response.model_config = {**response.model_config, "extra": "ignore"}
    response.model_rebuild(force=True)
    pagination = create_model(f"{label}Page", items=(list[response], ...), page=(int, ...), pageSize=(int, ...), total=(int, ...))
    patch = create_model(f"{label}Update", **{
        name: (field.rebuild_annotation() | None, None) for name, field in model.model_fields.items()
    }, __config__=model.model_config)
    router = APIRouter(prefix=path, tags=[label])

    def filters(user):
        return spec.scope(table, user) if spec.scope else ()

    def list_records(
        user: Actor, db: Db, q: Annotated[str, Query(max_length=200)] = "",
        status: Annotated[str, Query(max_length=40)] = "", sort: Sort = "newest",
        page_number: Annotated[int, Query(alias="page", ge=1, le=1_000_000)] = 1,
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        source: Annotated[str, Query(max_length=300)] = "",
        followup: FollowupFilter = "",
        as_of: date | None = None,
    ):
        conditions = list(read_filters(spec, user))
        if source and table.name == "leads":
            conditions.append(lead_source(table) == source)
        if followup and table.name == "activities":
            conditions.append(followup_bucket(table, report_date(user, as_of)) == followup)
        return page(db, table, conditions, q=q, status=status, sort=sort, page_number=page_number, limit=limit)

    if include_list:
        router.add_api_route("/", list_records, methods=["GET"], response_model=pagination, operation_id=f"list_{label}")

    @router.get("/{row_id}", response_model=response, operation_id=f"get_{label}")
    def get_record(row_id: Id, user: Actor, db: Db):
        return data(required(db, table, row_id, filters=read_filters(spec, user)))

    @router.post("/", response_model=response, status_code=201, operation_id=f"create_{label}")
    def create_record(payload: model, user: Actor, db: Db):
        require(user, spec.write_roles)
        values = payload.model_dump(mode="json")
        values["id"] = new_id()
        if spec.before_save:
            spec.before_save(db, user, values, None)
        return store(db, table, values)

    @router.put("/{row_id}", response_model=response, operation_id=f"update_{label}")
    def update_record(row_id: Id, payload: patch, user: Actor, db: Db):
        require(user, spec.write_roles)
        old = data(required(db, table, row_id, lock=True, filters=filters(user)))
        values = {**old, **serialize(model, payload.model_dump(mode="json", exclude_unset=True), old)}
        for key in ("id", "createdAt", "updatedAt"):
            values.pop(key)
        if spec.before_save:
            spec.before_save(db, user, values, old)
        return store(db, table, values, row_id)

    @router.delete("/{row_id}", status_code=204, operation_id=f"delete_{label}")
    def delete_record(row_id: Id, user: Actor, db: Db):
        require(user, spec.write_roles)
        record = required(db, table, row_id, lock=True, filters=filters(user))
        if spec.before_delete:
            spec.before_delete(db, data(record))
        db.execute(delete(table).where(table.c.id == row_id))
        return Response(status_code=204)

    return router
