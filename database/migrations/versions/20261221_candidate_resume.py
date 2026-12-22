"""Retain resume extraction and index potential duplicate candidate phones."""

import re

from alembic import op
import sqlalchemy as sa

revision = "20261221_candidate_resume"
down_revision = "20261218_company_verification"
branch_labels = None
depends_on = None


def schema():
    return "hireflow_ats" if op.get_context().dialect.name == "postgresql" else None


def upgrade():
    ats = schema()
    op.add_column("candidates", sa.Column("phoneKey", sa.String(15)), schema=ats)
    identifier = sa.Uuid(as_uuid=False).with_variant(sa.String(64), "sqlite")
    table = sa.Table("candidates", sa.MetaData(), sa.Column("id", identifier),
                     sa.Column("details", sa.JSON()), sa.Column("phoneKey", sa.String(15)), schema=ats)
    db = op.get_bind()
    for row in db.execute(sa.select(table.c.id, table.c.details)):
        phone = (row.details or {}).get("phone")
        if isinstance(phone, str) and re.fullmatch(r"[+()0-9 .-]+", phone):
            digits = re.sub(r"[^0-9]", "", phone)
            if digits.startswith("00"):
                digits = digits[2:]
            if 7 <= len(digits) <= 15:
                db.execute(table.update().where(table.c.id == row.id).values(phoneKey=digits))
    op.create_index("ix_hf_candidates_phoneKey", "candidates", ["phoneKey"], schema=ats)
    op.add_column("candidate_documents", sa.Column("origin", sa.String(10), nullable=False, server_default="portal"), schema=ats)
    for name in ("candidate_documents", "candidateDocuments"):
        op.add_column(name, sa.Column("parseResult", sa.JSON()), schema=ats)


def downgrade():
    ats = schema()
    for name in ("candidateDocuments", "candidate_documents"):
        op.drop_column(name, "parseResult", schema=ats)
    op.drop_column("candidate_documents", "origin", schema=ats)
    op.drop_index("ix_hf_candidates_phoneKey", table_name="candidates", schema=ats)
    op.drop_column("candidates", "phoneKey", schema=ats)
