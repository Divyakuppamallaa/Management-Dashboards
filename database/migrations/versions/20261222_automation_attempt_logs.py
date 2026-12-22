"""Retain an immutable history row for every automation action attempt."""
import sqlalchemy as sa
from alembic import op

revision = "20261222_automation_attempt_logs"
down_revision = "20261221_global_automation"
branch_labels = None
depends_on = None

ID = sa.Uuid(as_uuid=False).with_variant(sa.String(64), "sqlite")


def schema_name():
    return "hireflow_automation" if op.get_context().dialect.name == "postgresql" else None


def upgrade():
    s = schema_name()
    op.create_table("actionAttemptLogs",
        sa.Column("id", ID, primary_key=True),
        sa.Column("actionId", ID, nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("result", sa.JSON()),
        sa.Column("error", sa.Text()),
        sa.Column("startedAt", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completedAt", sa.DateTime(timezone=True)),
        sa.Column("createdAt", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["actionId"], [f"{s}.actionAttempts.id" if s else "actionAttempts.id"],
            name="fk_hf_automation_action_logs_actionId_hf_automation_actions", ondelete="CASCADE"),
        sa.UniqueConstraint("actionId", "attempt", name="uq_hf_automation_action_logs_actionId"),
        schema=s)
    op.create_index("ix_hf_automation_action_logs_actionId", "actionAttemptLogs", ["actionId"], schema=s)
    op.create_index("ix_hf_automation_action_logs_status", "actionAttemptLogs", ["status"], schema=s)


def downgrade():
    s = schema_name()
    op.drop_index("ix_hf_automation_action_logs_status", table_name="actionAttemptLogs", schema=s)
    op.drop_index("ix_hf_automation_action_logs_actionId", table_name="actionAttemptLogs", schema=s)
    op.drop_table("actionAttemptLogs", schema=s)
