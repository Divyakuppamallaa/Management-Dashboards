"""Reconcile S3 document storage and staff roles."""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

ROLES = (
    "SUPER_ADMIN", "ADMIN", "RECRUITER",
    "HIRING_MANAGER", "CRM_USER", "CANDIDATE",
    "INTERVIEWER", "HR_MANAGER",
)


def upgrade():
    bind = op.get_bind()
    postgres = bind.dialect.name == "postgresql"
    ats = "hireflow_ats" if postgres else None
    auth = "hireflow_auth" if postgres else None

    inspector = sa.inspect(bind)

    if postgres:
        op.execute("SET LOCAL lock_timeout = '5s'")

    if not inspector.has_table("candidateDocuments", schema=ats):
        ID = sa.Uuid(as_uuid=False).with_variant(
            sa.String(64), "sqlite"
        )
        op.create_table(
            "candidateDocuments",
            sa.Column("id", ID, nullable=False),
            sa.Column("candidateId", ID, nullable=False),
            sa.Column("filename", sa.String(255), nullable=False),
            sa.Column("objectKey", sa.String(1024), nullable=False),
            sa.Column("contentType", sa.String(150), nullable=False),
            sa.Column("fileSize", sa.Integer(), nullable=False),
            sa.Column("uploadedBy", ID, nullable=False),
            sa.Column("createdAt", sa.DateTime(timezone=True),
                      server_default=sa.func.now(), nullable=False),
            sa.PrimaryKeyConstraint(
                "id", name="pk_hf_s3_candidate_documents"
            ),
            sa.UniqueConstraint(
                "objectKey",
                name="uq_hf_s3_candidate_documents_objectKey"
            ),
            sa.ForeignKeyConstraint(
                ["candidateId"],
                [f"{ats}.candidates.id" if ats else "candidates.id"],
                name="fk_hf_s3_candidate_documents_candidateId_hf_candidates",
                ondelete="CASCADE"
            ),
            sa.ForeignKeyConstraint(
                ["uploadedBy"],
                [f"{auth}.users.id" if auth else "users.id"],
                name="fk_hf_s3_candidate_documents_uploadedBy_hf_users",
                ondelete="RESTRICT"
            ),
            schema=ats
        )
        for column in ("candidateId", "createdAt", "uploadedBy"):
            op.create_index(
                f"ix_hf_s3_candidate_documents_{column}",
                "candidateDocuments", [column], schema=ats
            )
    elif postgres:
        constraints = {
            "candidateDocuments_pkey":
                "pk_hf_s3_candidate_documents",
            "candidateDocuments_objectKey_key":
                "uq_hf_s3_candidate_documents_objectKey",
            "candidateDocuments_candidateId_fkey":
                "fk_hf_s3_candidate_documents_candidateId_hf_candidates",
            "candidateDocuments_uploadedBy_fkey":
                "fk_hf_s3_candidate_documents_uploadedBy_hf_users",
        }

        for old, new in constraints.items():
            op.execute(
                f'ALTER TABLE hireflow_ats."candidateDocuments" '
                f'RENAME CONSTRAINT "{old}" TO "{new}"'
            )

        indexes = {
            "ix_s3_documents_candidate":
                "ix_hf_s3_candidate_documents_candidateId",
            "ix_s3_documents_created":
                "ix_hf_s3_candidate_documents_createdAt",
            "ix_s3_documents_uploader":
                "ix_hf_s3_candidate_documents_uploadedBy",
        }

        for old, new in indexes.items():
            op.execute(
                f'ALTER INDEX hireflow_ats."{old}" '
                f'RENAME TO "{new}"'
            )

    role_check = "role IN (" + ", ".join(
        repr(role) for role in ROLES
    ) + ")"

    with op.batch_alter_table("users", schema=auth) as batch:
        batch.drop_constraint(
            op.f("ck_hf_users_role"), type_="check"
        )
        batch.create_check_constraint(
            op.f("ck_hf_users_role"), role_check
        )


def downgrade():
    bind = op.get_bind()

    if bind.dialect.name != "sqlite":
        raise RuntimeError(
            "Restore the pre-integration backup for rollback."
        )

    if bind.execute(sa.text(
        'SELECT COUNT(*) FROM "candidateDocuments"'
    )).scalar():
        raise RuntimeError("S3 document records exist.")

    if bind.execute(sa.text(
        "SELECT COUNT(*) FROM users "
        "WHERE role IN ('INTERVIEWER', 'HR_MANAGER')"
    )).scalar():
        raise RuntimeError("Additional staff roles are in use.")

    op.drop_table("candidateDocuments")

    old_roles = ROLES[:-2]
    role_check = "role IN (" + ", ".join(
        repr(role) for role in old_roles
    ) + ")"

    with op.batch_alter_table("users") as batch:
        batch.drop_constraint(
            op.f("ck_hf_users_role"), type_="check"
        )
        batch.create_check_constraint(
            op.f("ck_hf_users_role"), role_check
        )
