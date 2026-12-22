"""Store HireFlow entity and relationship identifiers as PostgreSQL UUIDs."""

import sqlalchemy as sa
from alembic import op


revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


PRIMARY_IDS = (
    "activities", "applications", "candidates", "companies", "contacts", "deals",
    "interviews", "jobs", "leads", "notifications", "referrals", "requirements",
    "settings", "stage_events", "users",
)

# The foreign keys from revision 0001, including their original deletion rules.
REFERENCES = (
    ("activities", "applicationId", "applications", "SET NULL"),
    ("activities", "companyId", "companies", "RESTRICT"),
    ("activities", "contactId", "contacts", "RESTRICT"),
    ("activities", "dealId", "deals", "RESTRICT"),
    ("activities", "leadId", "leads", "RESTRICT"),
    ("applications", "candidateId", "candidates", "RESTRICT"),
    ("applications", "jobId", "jobs", "RESTRICT"),
    ("candidates", "contactId", "contacts", "RESTRICT"),
    ("contacts", "companyId", "companies", "RESTRICT"),
    ("deals", "companyId", "companies", "RESTRICT"),
    ("deals", "contactId", "contacts", "RESTRICT"),
    ("deals", "leadId", "leads", "RESTRICT"),
    ("interviews", "applicationId", "applications", "RESTRICT"),
    ("interviews", "interviewerId", "users", "RESTRICT"),
    ("jobs", "companyId", "companies", "RESTRICT"),
    ("jobs", "managerId", "users", "RESTRICT"),
    ("jobs", "recruiterId", "users", "RESTRICT"),
    ("jobs", "requirementId", "requirements", "RESTRICT"),
    ("leads", "companyId", "companies", "RESTRICT"),
    ("leads", "contactId", "contacts", "RESTRICT"),
    ("notifications", "recipientId", "users", "CASCADE"),
    ("referrals", "candidateId", "candidates", "RESTRICT"),
    ("referrals", "jobId", "jobs", "RESTRICT"),
    ("referrals", "referrerId", "users", "RESTRICT"),
    ("requirements", "companyId", "companies", "RESTRICT"),
    ("requirements", "contactId", "contacts", "RESTRICT"),
    ("requirements", "dealId", "deals", "RESTRICT"),
    ("reset_tokens", "userId", "users", "CASCADE"),
    ("sessions", "userId", "users", "CASCADE"),
    ("stage_events", "actorId", "users", "RESTRICT"),
    ("stage_events", "applicationId", "applications", "CASCADE"),
)

WORKSPACE_SETTINGS_ID = "e7a3f58c-406b-4b56-9f4a-21d7071e2ae8"


def replace_settings_id(previous, replacement):
    settings = sa.table("hf_settings", sa.column("id", sa.String(64)))
    op.execute(settings.update().where(settings.c.id == previous).values(id=replacement))


def change_postgres_id_types(target_type):
    quote = op.get_context().dialect.identifier_preparer.quote
    columns_by_table = {table: ["id"] for table in PRIMARY_IDS}
    for source, column, target, _ in REFERENCES:
        columns_by_table.setdefault(source, []).append(column)
        op.drop_constraint(op.f(f"fk_hf_{source}_{column}_hf_{target}"), f"hf_{source}", type_="foreignkey")

    for table, columns in columns_by_table.items():
        changes = ", ".join(
            f"ALTER COLUMN {quote(column)} TYPE {target_type} USING {quote(column)}::{target_type}"
            for column in columns
        )
        op.execute(f"ALTER TABLE {quote(f'hf_{table}')} {changes}")

    for source, column, target, on_delete in REFERENCES:
        op.create_foreign_key(
            op.f(f"fk_hf_{source}_{column}_hf_{target}"), f"hf_{source}", f"hf_{target}",
            [column], ["id"], ondelete=on_delete,
        )


def upgrade():
    postgres = op.get_context().dialect.name == "postgresql"
    if postgres:
        op.execute("SET LOCAL lock_timeout = '5s'")
    replace_settings_id("default", WORKSPACE_SETTINGS_ID)
    if postgres:
        change_postgres_id_types("UUID")


def downgrade():
    if op.get_context().dialect.name == "postgresql":
        op.execute("SET LOCAL lock_timeout = '5s'")
        change_postgres_id_types("VARCHAR(64)")
    replace_settings_id(WORKSPACE_SETTINGS_ID, "default")
