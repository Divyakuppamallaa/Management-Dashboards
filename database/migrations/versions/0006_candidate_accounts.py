"""Integrate verified candidate account links after the existing access migrations."""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

STAFF = "role IN ('SUPER_ADMIN', 'ADMIN', 'RECRUITER', 'HIRING_MANAGER', 'CRM_USER')"
WITH_CANDIDATE = STAFF[:-1] + ", 'CANDIDATE')"


def schemas():
    if op.get_context().dialect.name == "postgresql":
        op.execute("SET LOCAL lock_timeout = '5s'")
        return "hireflow_auth", "hireflow_ats"
    return None, None


def change_role_check(schema, condition):
    with op.batch_alter_table("users", schema=schema) as batch:
        batch.drop_constraint(op.f("ck_hf_users_role"), type_="check")
        batch.create_check_constraint(op.f("ck_hf_users_role"), condition)


def upgrade():
    auth, ats = schemas()
    change_role_check(auth, WITH_CANDIDATE)
    with op.batch_alter_table("candidates", schema=ats) as batch:
        batch.add_column(sa.Column("userId", sa.Uuid(as_uuid=False).with_variant(sa.String(64), "sqlite")))
        batch.create_foreign_key(op.f("fk_hf_candidates_userId_hf_users"), "users", ["userId"], ["id"],
                                 referent_schema=auth, ondelete="SET NULL")
        batch.create_unique_constraint(op.f("uq_hf_candidates_userId"), ["userId"])


def downgrade():
    auth, ats = schemas()
    account = sa.table("users", sa.column("role"), schema=auth)
    if not op.get_context().as_sql and op.get_bind().scalar(sa.select(sa.func.count()).where(account.c.role == "CANDIDATE")):
        raise RuntimeError("Candidate accounts exist. Restore the pre-portal backup to roll back this revision.")
    with op.batch_alter_table("candidates", schema=ats) as batch:
        batch.drop_constraint(op.f("fk_hf_candidates_userId_hf_users"), type_="foreignkey")
        batch.drop_constraint(op.f("uq_hf_candidates_userId"), type_="unique")
        batch.drop_column("userId")
    change_role_check(auth, STAFF)
