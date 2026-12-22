from alembic import context
from sqlalchemy import MetaData
from sqlalchemy.engine import make_url
from sqlalchemy.schema import BLANK_SCHEMA

from backend.config import Settings
from backend.db import build_engine
from backend.schema import APP_SCHEMAS, metadata


settings = Settings.from_env()
if not settings.database_url:
    raise RuntimeError("Configure DATABASE_URL before running migrations")

postgres = make_url(settings.database_url).get_backend_name() == "postgresql"
target_metadata = metadata
if not postgres:
    target_metadata = MetaData(naming_convention=metadata.naming_convention)
    for table in metadata.sorted_tables:
        table.to_metadata(target_metadata, schema=None, referred_schema_fn=lambda *_: BLANK_SCHEMA)


def include_name(name, kind, parents):
    if kind == "schema":
        return name in APP_SCHEMAS if postgres else name is None
    if kind == "table":
        return parents["schema_name"] in APP_SCHEMAS if postgres else name in target_metadata.tables
    return True


options = {
    "target_metadata": target_metadata,
    "version_table": "hf_schema_version",
    "include_schemas": postgres,
    "include_name": include_name,
}

if context.is_offline_mode():
    context.configure(url=settings.database_url, literal_binds=True, **options)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = build_engine(settings.database_url)
    try:
        with engine.connect() as connection:
            if postgres:
                context.configure(connection=connection, **options)
                with context.begin_transaction():
                    context.run_migrations()
            else:
                # SQLite must copy tables to alter checks. Preserve references during the copy,
                # then validate them before committing the DDL and re-enabling enforcement.
                connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
                connection.commit()
                with connection.begin():
                    connection.exec_driver_sql("BEGIN IMMEDIATE")
                    context.configure(connection=connection, **options)
                    context.run_migrations()
                    if connection.exec_driver_sql("PRAGMA foreign_key_check").first():
                        raise RuntimeError("SQLite migration left an invalid foreign key")
    finally:
        engine.dispose()
