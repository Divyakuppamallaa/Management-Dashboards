"""Add independent CIN records and manual verification audit history."""
import sqlalchemy as sa
from datetime import UTC, datetime
from uuid import uuid4
from alembic import op

revision = "20261218_company_cin"
down_revision = "20261217_company_registration"
branch_labels = None
depends_on = None

ID = sa.Uuid(as_uuid=False).with_variant(sa.String(64), "sqlite")


def upgrade():
    postgres = op.get_context().dialect.name == "postgresql"
    crm = "hireflow_crm" if postgres else None
    companies = "hireflow_crm.companies.id" if postgres else "companies.id"
    users = "hireflow_auth.users.id" if postgres else "users.id"
    op.create_table(
        "companyCin",
        sa.Column("companyId", ID, nullable=False),
        sa.Column("cin", sa.String(21)),
        sa.Column("version", ID, nullable=False),
        sa.Column("status", sa.String(40), nullable=False),
        sa.Column("review", sa.JSON()),
        sa.Column("updatedAt", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("companyId", name=op.f("pk_hf_company_cin")),
        sa.UniqueConstraint("cin", name=op.f("uq_hf_company_cin_cin")),
        sa.ForeignKeyConstraint(["companyId"], [companies], name=op.f("fk_hf_company_cin_companyId_hf_companies"), ondelete="CASCADE"),
        schema=crm,
    )
    op.create_table(
        "companyCinEvents",
        sa.Column("id", ID, nullable=False),
        sa.Column("companyId", ID, nullable=False),
        sa.Column("companyName", sa.String(200), nullable=False),
        sa.Column("cin", sa.String(21)),
        sa.Column("event", sa.String(40), nullable=False),
        sa.Column("status", sa.String(40), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("reviewerId", ID),
        sa.Column("reviewerName", sa.String(200), nullable=False),
        sa.Column("createdAt", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_hf_company_cin_events")),
        sa.ForeignKeyConstraint(["companyId"], [companies], name=op.f("fk_hf_company_cin_events_companyId_hf_companies"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reviewerId"], [users], name=op.f("fk_hf_company_cin_events_reviewerId_hf_users"), ondelete="SET NULL"),
        schema=crm,
    )
    op.create_index(op.f("ix_hf_company_cin_events_companyId"), "companyCinEvents", ["companyId"], schema=crm)

    # Preserve existing registration CINs as pending reviews. Fail atomically
    # if older data contains conflicting CINs, so an owner can reconcile them.
    bind = op.get_bind()
    registration = sa.Table("companyRegistrations", sa.MetaData(), schema=crm, autoload_with=bind)
    current = sa.Table("companyCin", sa.MetaData(), schema=crm, autoload_with=bind)
    existing = [(row.companyId, row.details.get("cin")) for row in bind.execute(sa.select(registration))]
    cins = [cin for _, cin in existing if cin]
    if len(set(cins)) != len(cins):
        raise RuntimeError("Resolve duplicate CINs in company registrations before migrating.")
    for company_id, cin in existing:
        if cin:
            bind.execute(current.insert().values(companyId=company_id, cin=cin, version=str(uuid4()),
                         status="Pending review", updatedAt=datetime.now(UTC)))


def downgrade():
    crm = "hireflow_crm" if op.get_context().dialect.name == "postgresql" else None
    op.drop_table("companyCinEvents", schema=crm)
    op.drop_table("companyCin", schema=crm)
