from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Connection, Engine, URL
from sqlalchemy.exc import IntegrityError, OperationalError, ProgrammingError

from .schema import APP_SCHEMAS


def build_engine(url: str | URL) -> Engine:
    engine = create_engine(url, pool_pre_ping=True)
    if engine.dialect.name == "sqlite":
        engine.update_execution_options(schema_translate_map={schema: None for schema in APP_SCHEMAS})
        @event.listens_for(engine, "connect")
        def enable_foreign_keys(dbapi_connection, _):
            dbapi_connection.execute("PRAGMA foreign_keys = ON")
    return engine


def transaction(request: Request) -> Iterator[Connection]:
    engine = request.app.state.engine
    if engine is None:
        raise HTTPException(503, "Database is not configured")
    try:
        with engine.begin() as connection:
            if engine.dialect.name == "sqlite" and request.method not in {"GET", "HEAD", "OPTIONS"}:
                connection.exec_driver_sql("BEGIN IMMEDIATE")
            yield connection
    except IntegrityError as exc:
        raise HTTPException(409, "The record conflicts with existing data or still has linked records") from exc
    except (OperationalError, ProgrammingError) as exc:
        raise HTTPException(503, "Database is temporarily unavailable") from exc


Db = Annotated[Connection, Depends(transaction, scope="function")]
