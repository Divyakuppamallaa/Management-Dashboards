"""Track manual company verification history by registration revision."""
from alembic import op
import sqlalchemy as sa

revision = "20261218_company_verification"
down_revision = "20261218_registration_unique"
branch_labels = None
depends_on = None


def schema():
    return "hireflow_crm" if op.get_context().dialect.name == "postgresql" else None


def upgrade():
    crm_schema = schema()
    company = "hireflow_crm.companies.id" if crm_schema else "companies.id"
    actor = "hireflow_auth.users.id" if crm_schema else "users.id"
    identifier = sa.Uuid(as_uuid=False).with_variant(sa.String(64), "sqlite")

    op.add_column(
        "companyRegistrations",
        sa.Column("registrationVersion", sa.Integer(), nullable=False, server_default="1"),
        schema=crm_schema,
    )
    op.create_table(
        "companyVerificationEvents",
        sa.Column("id", identifier, primary_key=True),
        sa.Column("companyId", identifier, nullable=False),
        sa.Column("actorId", identifier, nullable=True),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("registrationVersion", sa.Integer(), nullable=False),
        sa.Column("identifierType", sa.String(5), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("createdAt", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["companyId"], [company], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["actorId"], [actor], ondelete="SET NULL"),
        sa.UniqueConstraint("companyId", "sequence"),
        sa.CheckConstraint('sequence > 0 AND "registrationVersion" > 0', name=op.f("ck_hf_company_verification_events_positive_version")),
        sa.CheckConstraint("\"identifierType\" = 'GSTIN'", name=op.f("ck_hf_company_verification_events_identifier_type")),
        sa.CheckConstraint("status IN ('Pending', 'Verified', 'Failed', 'Rejected')", name=op.f("ck_hf_company_verification_events_status")),
        schema=crm_schema,
    )


def downgrade():
    op.drop_table("companyVerificationEvents", schema=schema())
    op.drop_column("companyRegistrations", "registrationVersion", schema=schema())
