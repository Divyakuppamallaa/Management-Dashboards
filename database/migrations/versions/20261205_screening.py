"""Add job screening plans and application attempts."""

import sqlalchemy as sa
from alembic import op

revision = "20261205_screening"
down_revision = "0008"
branch_labels = None
depends_on = None

ID = sa.Uuid(as_uuid=False).with_variant(sa.String(64), "sqlite")


def schemas():
    if op.get_context().dialect.name == "postgresql":
        return "hireflow_auth", "hireflow_ats"
    return None, None


def target(schema, table):
    return f"{schema}.{table}.id" if schema else f"{table}.id"


def upgrade():
    auth, ats = schemas()
    op.add_column("candidate_mail", sa.Column("requiredDelivery", sa.Boolean(), nullable=False,
                  server_default=sa.false()), schema=auth)
    op.create_table(
        "screening_plans",
        sa.Column("id", ID, primary_key=True),
        sa.Column("jobId", ID, nullable=False),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["jobId"], [target(ats, "jobs")],
                                name="fk_hf_screening_plans_jobId_hf_jobs", ondelete="CASCADE"),
        sa.UniqueConstraint("jobId", name="uq_hf_screening_plans_jobId"),
        schema=ats,
    )
    op.create_table(
        "screening_attempts",
        sa.Column("id", ID, primary_key=True),
        sa.Column("applicationId", ID, nullable=False),
        sa.Column("interviewerId", ID),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["applicationId"], [target(ats, "applications")],
                                name="fk_hf_screening_attempts_applicationId_hf_applications", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["interviewerId"], [target(auth, "users")],
                                name="fk_hf_screening_attempts_interviewerId_hf_users", ondelete="SET NULL"),
        sa.UniqueConstraint("applicationId", name="uq_hf_screening_attempts_applicationId"),
        schema=ats,
    )
    op.create_index("ix_hf_screening_attempts_interviewerId", "screening_attempts", ["interviewerId"], schema=ats)


def downgrade():
    auth, ats = schemas()
    op.drop_table("screening_attempts", schema=ats)
    op.drop_table("screening_plans", schema=ats)
    op.drop_column("candidate_mail", "requiredDelivery", schema=auth)
