"""Add public job publishing, private resumes and candidate communications."""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

ID = sa.Uuid(as_uuid=False).with_variant(sa.String(64), "sqlite")
STAMP = sa.DateTime(timezone=True)


def schemas():
    if op.get_context().dialect.name == "postgresql":
        op.execute("SET LOCAL lock_timeout = '5s'")
        return "hireflow_auth", "hireflow_ats"
    return None, None


def foreign_table(schema, table):
    return f"{schema}.{table}.id" if schema else f"{table}.id"


def upgrade():
    auth, ats = schemas()
    op.add_column("jobs", sa.Column("publishedAt", STAMP), schema=ats)
    op.create_index(op.f("ix_hf_jobs_publishedAt"), "jobs", ["publishedAt"], schema=ats)
    op.create_table("candidate_documents",
        sa.Column("id", ID, primary_key=True), sa.Column("candidateId", ID, nullable=False),
        sa.Column("fileName", sa.String(180), nullable=False), sa.Column("mimeType", sa.String(80), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False), sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("uploadedAt", STAMP, nullable=False), sa.Column("retiredAt", STAMP),
        sa.ForeignKeyConstraint(["candidateId"], [foreign_table(ats, "candidates")], ondelete="RESTRICT",
                                name=op.f("fk_hf_candidate_documents_candidateId_hf_candidates")), schema=ats,
    )
    op.create_index("uq_hf_candidate_documents_current", "candidate_documents", ["candidateId"], unique=True,
                    schema=ats, sqlite_where=sa.text('"retiredAt" IS NULL'), postgresql_where=sa.text('"retiredAt" IS NULL'))
    op.create_index(op.f("ix_hf_candidate_documents_candidateId"), "candidate_documents", ["candidateId"], schema=ats)
    with op.batch_alter_table("applications", schema=ats) as batch:
        batch.add_column(sa.Column("resumeId", ID))
        batch.create_foreign_key(op.f("fk_hf_applications_resumeId_hf_candidate_documents"), "candidate_documents",
                                 ["resumeId"], ["id"], referent_schema=ats, ondelete="RESTRICT")
        batch.create_index(op.f("ix_hf_applications_resumeId"), ["resumeId"])
    op.create_table("candidate_email_changes",
        sa.Column("userId", ID, primary_key=True), sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("email", sa.String(254), nullable=False), sa.Column("expiresAt", STAMP, nullable=False),
        sa.ForeignKeyConstraint(["userId"], [foreign_table(auth, "users")], ondelete="CASCADE",
                                name=op.f("fk_hf_candidate_email_changes_userId_hf_users")), schema=auth,
    )
    op.create_table("candidate_mail",
        sa.Column("id", ID, primary_key=True), sa.Column("userId", ID, nullable=False),
        sa.Column("subject", sa.String(160), nullable=False), sa.Column("message", sa.Text(), nullable=False),
        sa.Column("path", sa.String(200), nullable=False), sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("retryAt", STAMP, nullable=False), sa.Column("sentAt", STAMP),
        sa.ForeignKeyConstraint(["userId"], [foreign_table(auth, "users")], ondelete="RESTRICT",
                                name=op.f("fk_hf_candidate_mail_userId_hf_users")), schema=auth,
    )
    op.create_index(op.f("ix_hf_candidate_mail_userId"), "candidate_mail", ["userId"], schema=auth)
    op.create_index(op.f("ix_hf_candidate_mail_retryAt"), "candidate_mail", ["retryAt"], schema=auth)


def downgrade():
    auth, ats = schemas()
    if not op.get_context().as_sql:
        # Rolling back must not discard uploaded documents or new application records.
        for table, schema in (("candidate_documents", ats), ("candidate_mail", auth), ("candidate_email_changes", auth)):
            if op.get_bind().scalar(sa.select(sa.func.count()).select_from(sa.table(table, schema=schema))):
                raise RuntimeError("Candidate portal data exists. Restore the pre-portal backup to roll back.")
    op.drop_table("candidate_mail", schema=auth)
    op.drop_table("candidate_email_changes", schema=auth)
    with op.batch_alter_table("applications", schema=ats) as batch:
        batch.drop_index(op.f("ix_hf_applications_resumeId"))
        batch.drop_constraint(op.f("fk_hf_applications_resumeId_hf_candidate_documents"), type_="foreignkey")
        batch.drop_column("resumeId")
    op.drop_table("candidate_documents", schema=ats)
    op.drop_index(op.f("ix_hf_jobs_publishedAt"), table_name="jobs", schema=ats)
    op.drop_column("jobs", "publishedAt", schema=ats)
