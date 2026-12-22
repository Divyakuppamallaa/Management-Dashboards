"""Organize the active HireFlow tables by domain and rename them."""

import sqlalchemy as sa
from alembic import op


revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


TABLES = (
    ("hf_users", "hireflow_auth", "users"),
    ("hf_sessions", "hireflow_auth", "sessions"),
    ("hf_reset_tokens", "hireflow_auth", "resetTokens"),
    ("hf_login_attempts", "hireflow_auth", "loginAttempts"),
    ("hf_companies", "hireflow_crm", "companies"),
    ("hf_contacts", "hireflow_crm", "contacts"),
    ("hf_leads", "hireflow_crm", "leads"),
    ("hf_deals", "hireflow_crm", "deals"),
    ("hf_requirements", "hireflow_crm", "hiringRequirements"),
    ("hf_activities", "hireflow_crm", "activities"),
    ("hf_settings", "hireflow_crm", "workspaceSettings"),
    ("hf_jobs", "hireflow_ats", "jobs"),
    ("hf_candidates", "hireflow_ats", "candidates"),
    ("hf_applications", "hireflow_ats", "applications"),
    ("hf_stage_events", "hireflow_ats", "applicationStageEvents"),
    ("hf_interviews", "hireflow_ats", "interviews"),
    ("hf_referrals", "hireflow_ats", "referrals"),
    ("hf_notifications", "hireflow_ats", "notifications"),
)
SCHEMAS = tuple(sorted({schema for _, schema, _ in TABLES}))


def move_table(table, source, destination):
    quote = op.get_context().dialect.identifier_preparer.quote
    op.execute(f"ALTER TABLE {quote(source)}.{quote(table)} SET SCHEMA {quote(destination)}")


def verify_sqlite_destinations(names):
    if op.get_context().as_sql:
        return
    existing = {name.casefold() for name in sa.inspect(op.get_bind()).get_table_names()}
    collisions = sorted(name for name in names if name.casefold() in existing)
    if collisions:
        raise RuntimeError(f"Cannot rename HireFlow tables because these SQLite names exist: {', '.join(collisions)}")


def upgrade():
    if op.get_context().dialect.name == "postgresql":
        op.execute("SET LOCAL lock_timeout = '5s'")
        for schema in SCHEMAS:
            op.execute(sa.schema.CreateSchema(schema))
        for old, schema, new in TABLES:
            move_table(old, "public", schema)
            op.rename_table(old, new, schema=schema)
    else:
        verify_sqlite_destinations(new for _, _, new in TABLES)
        for old, _, new in TABLES:
            op.rename_table(old, new)


def downgrade():
    if op.get_context().dialect.name == "postgresql":
        op.execute("SET LOCAL lock_timeout = '5s'")
        for old, schema, new in reversed(TABLES):
            op.rename_table(new, old, schema=schema)
            move_table(old, schema, "public")
        for schema in SCHEMAS:
            op.execute(sa.schema.DropSchema(schema))
    else:
        verify_sqlite_destinations(old for old, _, _ in TABLES)
        for old, _, new in reversed(TABLES):
            op.rename_table(new, old)
