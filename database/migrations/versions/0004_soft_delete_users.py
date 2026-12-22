"""Record deleted users without removing their recruitment history."""

import sqlalchemy as sa
from alembic import op


revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def prepare_users_schema():
    if op.get_context().dialect.name == "postgresql":
        op.execute("SET LOCAL lock_timeout = '5s'")
        return "hireflow_auth"
    return None


def upgrade():
    op.add_column("users", sa.Column("deletedAt", sa.DateTime(timezone=True)), schema=prepare_users_schema())


def downgrade():
    op.drop_column("users", "deletedAt", schema=prepare_users_schema())
