"""Persist candidate preferences and saved jobs."""

import sqlalchemy as sa
from alembic import op

revision = "20261207_candidate_workspace"
down_revision = "20261205_screening"
branch_labels = None
depends_on = None

ID = sa.Uuid(as_uuid=False).with_variant(sa.String(64), "sqlite")


def schemas():
    return ("hireflow_auth", "hireflow_ats") if op.get_context().dialect.name == "postgresql" else (None, None)


def upgrade():
    auth, ats = schemas()
    users = f"{auth}.users.id" if auth else "users.id"
    jobs = f"{ats}.jobs.id" if ats else "jobs.id"
    op.create_table("candidateOptions",
        sa.Column("userId", ID, primary_key=True),
        sa.Column("preferences", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["userId"], [users], name="fk_hf_candidate_options_userId_hf_users", ondelete="CASCADE"),
        schema=auth)
    op.create_table("savedJobs",
        sa.Column("userId", ID, primary_key=True),
        sa.Column("jobId", ID, primary_key=True),
        sa.ForeignKeyConstraint(["userId"], [users], name="fk_hf_saved_jobs_userId_hf_users", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["jobId"], [jobs], name="fk_hf_saved_jobs_jobId_hf_jobs", ondelete="CASCADE"),
        schema=ats)


def downgrade():
    auth, ats = schemas()
    op.drop_table("savedJobs", schema=ats)
    op.drop_table("candidateOptions", schema=auth)
