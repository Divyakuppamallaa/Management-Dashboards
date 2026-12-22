"""Add durable global automation settings, definitions, events and runs."""
import sqlalchemy as sa
from alembic import op

revision = "20261221_global_automation"
down_revision = "20261221_candidate_resume"
branch_labels = None
depends_on = None

ID = sa.Uuid(as_uuid=False).with_variant(sa.String(64), "sqlite")


def schema():
    if op.get_context().dialect.name == "postgresql":
        op.execute("CREATE SCHEMA IF NOT EXISTS hireflow_automation")
        return "hireflow_automation"
    return None


def schema_name():
    return "hireflow_automation" if op.get_context().dialect.name == "postgresql" else None


def upgrade():
    s = schema()
    op.create_table("settings",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("mode", sa.String(16), nullable=False, server_default="ASSISTED"),
        sa.Column("updatedBy", ID),
        sa.Column("updatedAt", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("mode IN ('FULL', 'ASSISTED', 'MANUAL')", name="ck_hf_automation_settings_automation_mode"),
        sa.ForeignKeyConstraint(["updatedBy"], ["hireflow_auth.users.id" if s else "users.id"],
            name="fk_hf_automation_settings_updatedBy_hf_users", ondelete="SET NULL"),
        schema=s)
    op.create_index("ix_hf_automation_settings_updatedBy", "settings", ["updatedBy"], schema=s)
    op.create_table("workflows",
        sa.Column("id", ID, primary_key=True), sa.Column("name", sa.String(160), nullable=False),
        sa.Column("description", sa.String(1000)), sa.Column("triggerEvent", sa.String(120), nullable=False),
        sa.Column("triggerConfig", sa.JSON(), nullable=False), sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("currentVersion", sa.Integer(), nullable=False, server_default="1"), sa.Column("archivedAt", sa.DateTime(timezone=True)),
        sa.Column("createdBy", ID, nullable=False), sa.Column("createdAt", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updatedAt", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["createdBy"], ["hireflow_auth.users.id" if s else "users.id"],
            name="fk_hf_automation_workflows_createdBy_hf_users", ondelete="RESTRICT"), schema=s)
    op.create_index("ix_hf_automation_workflows_triggerEvent", "workflows", ["triggerEvent"], schema=s)
    op.create_index("ix_hf_automation_workflows_createdBy", "workflows", ["createdBy"], schema=s)
    op.create_table("workflowVersions",
        sa.Column("id", ID, primary_key=True), sa.Column("workflowId", ID, nullable=False),
        sa.Column("version", sa.Integer(), nullable=False), sa.Column("definition", sa.JSON(), nullable=False),
        sa.Column("createdBy", ID, nullable=False), sa.Column("createdAt", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["workflowId"], [f"{s}.workflows.id" if s else "workflows.id"],
            name="fk_hf_automation_versions_workflowId_hf_automation_workflows", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["createdBy"], ["hireflow_auth.users.id" if s else "users.id"],
            name="fk_hf_automation_versions_createdBy_hf_users", ondelete="RESTRICT"),
        sa.UniqueConstraint("workflowId", "version", name="uq_hf_automation_versions_workflowId"), schema=s)
    op.create_index("ix_hf_automation_versions_workflowId", "workflowVersions", ["workflowId"], schema=s)
    op.create_index("ix_hf_automation_versions_createdBy", "workflowVersions", ["createdBy"], schema=s)
    op.create_table("events",
        sa.Column("id", ID, primary_key=True), sa.Column("eventName", sa.String(120), nullable=False),
        sa.Column("eventKey", sa.String(200), nullable=False), sa.Column("occurredAt", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actorId", ID), sa.Column("entityType", sa.String(80), nullable=False), sa.Column("entityId", sa.String(64), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False), sa.Column("createdAt", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["actorId"], ["hireflow_auth.users.id" if s else "users.id"],
            name="fk_hf_automation_events_actorId_hf_users", ondelete="RESTRICT"),
        sa.UniqueConstraint("eventName", "eventKey", name="uq_hf_automation_events_eventName"), schema=s)
    op.create_index("ix_hf_automation_events_actorId", "events", ["actorId"], schema=s)
    op.create_table("runs",
        sa.Column("id", ID, primary_key=True), sa.Column("eventId", ID, nullable=False), sa.Column("workflowVersionId", ID, nullable=False),
        sa.Column("status", sa.String(24), nullable=False), sa.Column("availableAt", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("claimedAt", sa.DateTime(timezone=True)), sa.Column("claimToken", sa.String(64)), sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error", sa.Text()), sa.Column("createdAt", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updatedAt", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["eventId"], [f"{s}.events.id" if s else "events.id"],
            name="fk_hf_automation_runs_eventId_hf_automation_events", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workflowVersionId"], [f"{s}.workflowVersions.id" if s else "workflowVersions.id"],
            name="fk_hf_automation_runs_workflowVersionId_hf_automation_versions", ondelete="RESTRICT"),
        sa.UniqueConstraint("eventId", "workflowVersionId", name="uq_hf_automation_runs_eventId"), schema=s)
    op.create_index("ix_hf_automation_runs_eventId", "runs", ["eventId"], schema=s)
    op.create_index("ix_hf_automation_runs_workflowVersionId", "runs", ["workflowVersionId"], schema=s)
    op.create_index("ix_hf_automation_runs_status", "runs", ["status"], schema=s)
    op.create_index("ix_hf_automation_runs_availableAt", "runs", ["availableAt"], schema=s)
    op.create_table("actionAttempts",
        sa.Column("id", ID, primary_key=True), sa.Column("runId", ID, nullable=False), sa.Column("actionIndex", sa.Integer(), nullable=False),
        sa.Column("actionType", sa.String(32), nullable=False), sa.Column("status", sa.String(24), nullable=False),
        sa.Column("config", sa.JSON(), nullable=False), sa.Column("result", sa.JSON()), sa.Column("decisionNote", sa.String(1000)),
        sa.Column("decidedBy", ID), sa.Column("decidedAt", sa.DateTime(timezone=True)), sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error", sa.Text()), sa.Column("createdAt", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updatedAt", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["runId"], [f"{s}.runs.id" if s else "runs.id"],
            name="fk_hf_automation_actions_runId_hf_automation_runs", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["decidedBy"], ["hireflow_auth.users.id" if s else "users.id"],
            name="fk_hf_automation_actions_decidedBy_hf_users", ondelete="RESTRICT"),
        sa.UniqueConstraint("runId", "actionIndex", name="uq_hf_automation_actions_runId"), schema=s)
    op.create_index("ix_hf_automation_actions_status", "actionAttempts", ["status"], schema=s)
    op.create_index("ix_hf_automation_actions_runId", "actionAttempts", ["runId"], schema=s)
    op.create_index("ix_hf_automation_actions_decidedBy", "actionAttempts", ["decidedBy"], schema=s)


def downgrade():
    s = schema_name()
    op.drop_index("ix_hf_automation_actions_decidedBy", table_name="actionAttempts", schema=s)
    op.drop_index("ix_hf_automation_actions_runId", table_name="actionAttempts", schema=s)
    op.drop_index("ix_hf_automation_actions_status", table_name="actionAttempts", schema=s)
    op.drop_table("actionAttempts", schema=s)
    op.drop_index("ix_hf_automation_runs_workflowVersionId", table_name="runs", schema=s)
    op.drop_index("ix_hf_automation_runs_eventId", table_name="runs", schema=s)
    op.drop_index("ix_hf_automation_runs_availableAt", table_name="runs", schema=s)
    op.drop_index("ix_hf_automation_runs_status", table_name="runs", schema=s)
    op.drop_table("runs", schema=s)
    op.drop_table("events", schema=s)
    op.drop_index("ix_hf_automation_versions_createdBy", table_name="workflowVersions", schema=s)
    op.drop_index("ix_hf_automation_versions_workflowId", table_name="workflowVersions", schema=s)
    op.drop_table("workflowVersions", schema=s)
    op.drop_index("ix_hf_automation_workflows_createdBy", table_name="workflows", schema=s)
    op.drop_index("ix_hf_automation_workflows_triggerEvent", table_name="workflows", schema=s)
    op.drop_table("workflows", schema=s)
    op.drop_index("ix_hf_automation_settings_updatedBy", table_name="settings", schema=s)
    op.drop_table("settings", schema=s)
    if s:
        op.execute("DROP SCHEMA hireflow_automation")
