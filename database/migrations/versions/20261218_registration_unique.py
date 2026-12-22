"""Enforce unique optional GSTIN values across company records."""
from alembic import op
import sqlalchemy as sa

revision = "20261218_registration_unique"
down_revision = "20261218_company_cin"
branch_labels = None
depends_on = None

INDEXES = {
    "gstin": "uq_hf_company_registrations_gstin",
}


def schema():
    return "hireflow_crm" if op.get_context().dialect.name == "postgresql" else None


def upgrade():
    # Expression indexes preserve the JSON response/storage contract, permit
    # multiple missing identifiers, and also protect against concurrent requests.
    # Existing duplicate values cause this migration to fail; never delete or
    # reassign a company's registration automatically.
    for field, name in INDEXES.items():
        value = (
            f"details ->> '{field}'" if schema()
            else f"json_extract(details, '$.{field}')"
        )
        normalized = sa.text(f"upper(nullif(trim({value}), ''))")
        op.create_index(
            name, "companyRegistrations", [normalized], unique=True, schema=schema(),
        )


def downgrade():
    for name in INDEXES.values():
        op.drop_index(name, table_name="companyRegistrations", schema=schema())
