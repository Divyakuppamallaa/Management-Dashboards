"""Persist optional HR workspace preferences."""
import sqlalchemy as sa
from alembic import op

revision = "20261207_hr_preferences"
down_revision = "20261207_candidate_workspace"
branch_labels = None
depends_on = None


def auth_schema():
    return "hireflow_auth" if op.get_context().dialect.name == "postgresql" else None


def upgrade():
    op.add_column("users", sa.Column("atsPreferences", sa.JSON(), nullable=False, server_default="{}"), schema=auth_schema())


def downgrade():
    op.drop_column("users", "atsPreferences", schema=auth_schema())
