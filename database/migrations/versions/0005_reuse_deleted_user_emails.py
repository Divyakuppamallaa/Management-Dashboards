"""Release sign-in addresses for deleted accounts while keeping their history."""

import sqlalchemy as sa
from alembic import op


revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def users_table():
    schema = "hireflow_auth" if op.get_context().dialect.name == "postgresql" else None
    return sa.table(
        "users", sa.column("id"), sa.column("email"), sa.column("deletedAt"), sa.column("archivedEmail"),
        schema=schema,
    )


def upgrade():
    users = users_table()
    if users.schema:
        op.execute("SET LOCAL lock_timeout = '5s'")
    op.add_column(users.name, sa.Column("archivedEmail", sa.String(254)), schema=users.schema)
    op.execute(users.update().where(users.c.deletedAt.is_not(None)).values(
        archivedEmail=users.c.email, email=sa.cast(users.c.id, sa.String()) + "@deleted.invalid",
    ))


def downgrade():
    users = users_table()
    if users.schema:
        op.execute("SET LOCAL lock_timeout = '5s'")
    # The unique constraint rejects rollback when a released address has been reused.
    op.execute(users.update().where(users.c.archivedEmail.is_not(None)).values(email=users.c.archivedEmail))
    op.drop_column(users.name, "archivedEmail", schema=users.schema)
