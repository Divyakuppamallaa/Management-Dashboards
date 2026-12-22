"""Store company registration separately from ordinary CRM company records."""
from alembic import op
import sqlalchemy as sa

revision = "20261217_company_registration"
down_revision = "20261207_hr_preferences"
branch_labels = None
depends_on = None


def schema():
    return "hireflow_crm" if op.get_context().dialect.name == "postgresql" else None


def upgrade():
    target = "hireflow_crm.companies.id" if schema() else "companies.id"
    op.create_table(
        "companyRegistrations",
        sa.Column("companyId", sa.Uuid(as_uuid=False).with_variant(sa.String(64), "sqlite"), primary_key=True),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["companyId"], [target], ondelete="CASCADE"),
        schema=schema(),
    )


def downgrade():
    op.drop_table("companyRegistrations", schema=schema())
