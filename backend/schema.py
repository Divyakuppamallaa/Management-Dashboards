from sqlalchemy import (
    JSON, Boolean, CheckConstraint, Column, DateTime, ForeignKey, Index, Integer,
    LargeBinary, MetaData, String, Table, Text, UniqueConstraint, Uuid, false, func,
)


TABLE_LOCATIONS = {
    "candidate_options": ("hireflow_auth", "candidateOptions"),
    "saved_jobs": ("hireflow_ats", "savedJobs"),
    "users": ("hireflow_auth", "users"),
    "sessions": ("hireflow_auth", "sessions"),
    "reset_tokens": ("hireflow_auth", "resetTokens"),
    "login_attempts": ("hireflow_auth", "loginAttempts"),
    "company_cin": ("hireflow_crm", "companyCin"),
    "company_cin_events": ("hireflow_crm", "companyCinEvents"),
    "company_registrations": ("hireflow_crm", "companyRegistrations"),
    "company_verification_events": ("hireflow_crm", "companyVerificationEvents"),
    "companies": ("hireflow_crm", "companies"),
    "contacts": ("hireflow_crm", "contacts"),
    "leads": ("hireflow_crm", "leads"),
    "deals": ("hireflow_crm", "deals"),
    "requirements": ("hireflow_crm", "hiringRequirements"),
    "activities": ("hireflow_crm", "activities"),
    "settings": ("hireflow_crm", "workspaceSettings"),
    "jobs": ("hireflow_ats", "jobs"),
    "candidates": ("hireflow_ats", "candidates"),
    "applications": ("hireflow_ats", "applications"),
    "screening_plans": ("hireflow_ats", "screening_plans"),
    "screening_attempts": ("hireflow_ats", "screening_attempts"),
    "stage_events": ("hireflow_ats", "applicationStageEvents"),
    "interviews": ("hireflow_ats", "interviews"),
    "referrals": ("hireflow_ats", "referrals"),
    "notifications": ("hireflow_ats", "notifications"),
    "candidate_documents": ("hireflow_ats", "candidate_documents"),
    "s3_candidate_documents": ("hireflow_ats", "candidateDocuments"),
    "candidate_mail": ("hireflow_auth", "candidate_mail"),
    "candidate_email_changes": ("hireflow_auth", "candidate_email_changes"),
    "automation_settings": ("hireflow_automation", "settings"),
    "automation_workflows": ("hireflow_automation", "workflows"),
    "automation_versions": ("hireflow_automation", "workflowVersions"),
    "automation_events": ("hireflow_automation", "events"),
    "automation_runs": ("hireflow_automation", "runs"),
    "automation_actions": ("hireflow_automation", "actionAttempts"),
    "automation_action_logs": ("hireflow_automation", "actionAttemptLogs"),
}
APP_SCHEMAS = frozenset(schema for schema, _ in TABLE_LOCATIONS.values())
FORMER_TABLE_NAMES = {name: f"hf_{key}" for key, (_, name) in TABLE_LOCATIONS.items()}


def former_referred_table(constraint, _):
    target = constraint.elements[0].target_fullname.rsplit(".", 2)[-2]
    return FORMER_TABLE_NAMES.get(target, target)

# Match the names of the existing PostgreSQL indexes and constraints after moving the tables.
metadata = MetaData(naming_convention={
    "ix": "ix_%(former_table)s_%(column_0_name)s",
    "uq": "uq_%(former_table)s_%(column_0_name)s",
    "ck": "ck_%(former_table)s_%(constraint_name)s",
    "fk": "fk_%(former_table)s_%(column_0_name)s_%(former_referred_table)s",
    "pk": "pk_%(former_table)s",
    "former_table": lambda _, table: FORMER_TABLE_NAMES.get(table.name, table.name),
    "former_referred_table": former_referred_table,
})

record_id = Uuid(as_uuid=False).with_variant(String(64), "sqlite")
WORKSPACE_SETTINGS_ID = "e7a3f58c-406b-4b56-9f4a-21d7071e2ae8"


def define_table(key, *columns):
    schema, name = TABLE_LOCATIONS[key]
    return Table(name, metadata, *columns, schema=schema, info={"former_name": f"hf_{key}"})


def reference(name, target, *, required=False, indexed=True, ondelete="RESTRICT"):
    schema, table = TABLE_LOCATIONS[target]
    return Column(name, record_id, ForeignKey(f"{schema}.{table}.id", ondelete=ondelete), nullable=not required, index=indexed)


def named():
    return Column("name", String(200), nullable=False)


def status():
    return Column("status", String(40), nullable=False, index=True)


def email_key():
    return Column("emailKey", String(254))


def resource(name, *columns):
    return define_table(
        name,
        Column("id", record_id, primary_key=True),
        Column("createdAt", DateTime(timezone=True), nullable=False, server_default=func.now(), index=True),
        Column("updatedAt", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("details", JSON, nullable=False),
        Column("searchText", Text, nullable=False),
        *columns,
    )


users = define_table(
    "users",
    Column("id", record_id, primary_key=True),
    named(),
    Column("email", String(254), nullable=False, unique=True),
    Column("passwordHash", Text),
    Column("role", String(40), nullable=False, index=True),
    Column("active", Boolean, nullable=False),
    Column("deletedAt", DateTime(timezone=True)),
    Column("archivedEmail", String(254)),
    Column("timezone", String(64), nullable=False),
    Column("notify", Boolean, nullable=False),
    Column("atsPreferences", JSON, nullable=False, server_default="{}"),
    Column("createdAt", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint("role IN ('SUPER_ADMIN', 'ADMIN', 'RECRUITER', 'HIRING_MANAGER', 'CRM_USER', 'CANDIDATE', 'INTERVIEWER', 'HR_MANAGER')", name="role"),
)

candidate_options = define_table(
    "candidate_options",
    Column("userId", record_id, ForeignKey("hireflow_auth.users.id", ondelete="CASCADE"), primary_key=True),
    Column("preferences", JSON, nullable=False),
)


sessions = define_table(
    "sessions",
    Column("digest", String(64), primary_key=True),
    reference("userId", "users", required=True, ondelete="CASCADE"),
    Column("expiresAt", DateTime(timezone=True), nullable=False, index=True),
)

reset_tokens = define_table(
    "reset_tokens",
    Column("digest", String(64), primary_key=True),
    reference("userId", "users", required=True, ondelete="CASCADE"),
    Column("expiresAt", DateTime(timezone=True), nullable=False, index=True),
)

login_attempts = define_table(
    "login_attempts",
    Column("key", String(64), primary_key=True),
    Column("count", Integer, nullable=False),
    Column("until", DateTime(timezone=True), nullable=False),
)

settings = define_table(
    "settings",
    Column("id", record_id, primary_key=True),
    Column("details", JSON, nullable=False),
)

companies = resource("companies", named(), status(), Column("nameKey", String(600), nullable=False, unique=True))
company_registrations = define_table(
    "company_registrations",
    Column("companyId", record_id, ForeignKey("hireflow_crm.companies.id", ondelete="CASCADE"), primary_key=True),
    Column("details", JSON, nullable=False),
    Column("registrationVersion", Integer, nullable=False, server_default="1"),
)
REGISTRATION_IDENTIFIER_INDEXES = {
    "gstin": "uq_hf_company_registrations_gstin",
}

for key, index_name in REGISTRATION_IDENTIFIER_INDEXES.items():
    identifier = func.upper(
        func.nullif(
            func.trim(company_registrations.c.details[key].as_string()),
            "",
        )
    )
    Index(index_name, identifier, unique=True)

company_cin = define_table(
    "company_cin",
    Column("companyId", record_id, ForeignKey("hireflow_crm.companies.id", ondelete="CASCADE"), primary_key=True),
    Column("cin", String(21), unique=True),
    Column("version", record_id, nullable=False),
    Column("status", String(40), nullable=False),
    Column("review", JSON),
    Column("updatedAt", DateTime(timezone=True), nullable=False),
)
company_cin_events = define_table(
    "company_cin_events",
    Column("id", record_id, primary_key=True),
    reference("companyId", "companies", required=True, ondelete="CASCADE"),
    Column("companyName", String(200), nullable=False),
    Column("cin", String(21)),
    Column("event", String(40), nullable=False),
    Column("status", String(40), nullable=False),
    Column("details", JSON, nullable=False),
    reference("reviewerId", "users", indexed=False, ondelete="SET NULL"),
    Column("reviewerName", String(200), nullable=False),
    Column("createdAt", DateTime(timezone=True), nullable=False),
)

company_verification_events = define_table(
    "company_verification_events",
    Column("id", record_id, primary_key=True),
    reference("companyId", "companies", required=True, indexed=False, ondelete="CASCADE"),
    reference("actorId", "users", indexed=False, ondelete="SET NULL"),
    Column("sequence", Integer, nullable=False),
    Column("registrationVersion", Integer, nullable=False),
    Column("identifierType", String(5), nullable=False),
    Column("status", String(10), nullable=False),
    Column("createdAt", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("details", JSON, nullable=False),
    UniqueConstraint("companyId", "sequence"),
    CheckConstraint("sequence > 0 AND \"registrationVersion\" > 0", name="positive_version"),
    CheckConstraint("\"identifierType\" = 'GSTIN'", name="identifier_type"),
    CheckConstraint("status IN ('Pending', 'Verified', 'Failed', 'Rejected')", name="status"),
)

contacts = resource(
    "contacts", named(), reference("companyId", "companies", required=True), email_key(),
    UniqueConstraint("companyId", "emailKey"),
)
leads = resource(
    "leads", named(), Column("stage", String(40), nullable=False, index=True),
    reference("companyId", "companies"), reference("contactId", "contacts"),
)
deals = resource(
    "deals", named(), Column("stage", String(40), nullable=False, index=True),
    reference("companyId", "companies", required=True), reference("leadId", "leads"),
    reference("contactId", "contacts"),
)
requirements = resource(
    "requirements", named(), status(), reference("companyId", "companies", required=True),
    reference("dealId", "deals"), reference("contactId", "contacts"),
    Column("openings", Integer, nullable=False), CheckConstraint("openings > 0", name="openings"),
)
jobs = resource(
    "jobs", named(), status(), reference("companyId", "companies", required=True),
    reference("requirementId", "requirements", indexed=False),
    reference("managerId", "users"), reference("recruiterId", "users"),
    Column("openings", Integer, nullable=False),
    Column("publishedAt", DateTime(timezone=True), index=True),
    UniqueConstraint("requirementId"), CheckConstraint("openings > 0", name="openings"),
)
candidates = resource(
    "candidates", named(), Column("emailKey", String(254), unique=True),
    Column("phoneKey", String(15), index=True),
    reference("contactId", "contacts", indexed=False), UniqueConstraint("contactId"),
    reference("userId", "users", indexed=False, ondelete="SET NULL"), UniqueConstraint("userId"),
)
candidate_documents = define_table(
    "candidate_documents",
    Column("id", record_id, primary_key=True), reference("candidateId", "candidates", required=True),
    Column("fileName", String(180), nullable=False), Column("mimeType", String(80), nullable=False),
    Column("size", Integer, nullable=False), Column("content", LargeBinary, nullable=False),
    Column("uploadedAt", DateTime(timezone=True), nullable=False), Column("retiredAt", DateTime(timezone=True)),
    Column("origin", String(10), nullable=False, server_default="portal"),
    Column("parseResult", JSON),
)
Index("uq_hf_candidate_documents_current", candidate_documents.c.candidateId, unique=True,
      postgresql_where=candidate_documents.c.retiredAt.is_(None), sqlite_where=candidate_documents.c.retiredAt.is_(None))
applications = resource(
    "applications", named(), Column("stage", String(40), nullable=False, index=True),
    reference("candidateId", "candidates", required=True), reference("jobId", "jobs", required=True),
    reference("resumeId", "candidate_documents"),
    UniqueConstraint("candidateId", "jobId"),
)
saved_jobs = define_table(
    "saved_jobs",
    Column("userId", record_id, ForeignKey("hireflow_auth.users.id", ondelete="CASCADE"), primary_key=True),
    Column("jobId", record_id, ForeignKey("hireflow_ats.jobs.id", ondelete="CASCADE"), primary_key=True),
)
screening_plans = define_table(
    "screening_plans",
    Column("id", record_id, primary_key=True),
    reference("jobId", "jobs", required=True, indexed=False, ondelete="CASCADE"),
    Column("content", JSON, nullable=False), UniqueConstraint("jobId"),
)
screening_attempts = define_table(
    "screening_attempts",
    Column("id", record_id, primary_key=True),
    reference("applicationId", "applications", required=True, indexed=False, ondelete="CASCADE"),
    reference("interviewerId", "users", ondelete="SET NULL"),
    Column("content", JSON, nullable=False), UniqueConstraint("applicationId"),
)
stage_events = define_table(
    "stage_events",
    Column("id", record_id, primary_key=True),
    reference("applicationId", "applications", required=True, ondelete="CASCADE"),
    reference("actorId", "users", required=True),
    Column("stage", String(40), nullable=False),
    Column("createdAt", DateTime(timezone=True), nullable=False, server_default=func.now()),
)
interviews = resource(
    "interviews", named(), status(), reference("applicationId", "applications", required=True),
    reference("interviewerId", "users", required=True),
    Column("startsAt", DateTime(timezone=True), nullable=False),
    Column("endsAt", DateTime(timezone=True), nullable=False),
    CheckConstraint('"endsAt" > "startsAt"', name="time_order"),
)
Index("ix_hf_interviews_schedule", interviews.c.interviewerId, interviews.c.startsAt)
referrals = resource(
    "referrals", named(), status(), reference("jobId", "jobs", required=True),
    reference("candidateId", "candidates"), reference("referrerId", "users", required=True),
    Column("emailKey", String(254), nullable=False),
    UniqueConstraint("jobId", "emailKey"),
)
activities = resource(
    "activities", named(), status(), reference("companyId", "companies", required=True),
    reference("leadId", "leads"), reference("contactId", "contacts"), reference("dealId", "deals"),
    reference("applicationId", "applications", ondelete="SET NULL"),
)
notifications = define_table(
    "notifications",
    Column("id", record_id, primary_key=True),
    reference("recipientId", "users", required=True, ondelete="CASCADE"),
    Column("message", String(300), nullable=False),
    Column("path", String(200), nullable=False),
    Column("read", Boolean, nullable=False),
    Column("createdAt", DateTime(timezone=True), nullable=False, server_default=func.now(), index=True),
)

candidate_email_changes = define_table(
    "candidate_email_changes",
    Column("userId", record_id, ForeignKey("hireflow_auth.users.id", ondelete="CASCADE"), primary_key=True),
    Column("digest", String(64), nullable=False), Column("email", String(254), nullable=False),
    Column("expiresAt", DateTime(timezone=True), nullable=False),
)

# Automation storage is separate from domain tables. CRM/ATS routes publish events
# through automation_api.publish_event after their event contracts are coordinated.
automation_settings = define_table(
    "automation_settings",
    Column("id", String(32), primary_key=True),
    Column("enabled", Boolean, nullable=False, server_default=false()),
    Column("mode", String(16), nullable=False, server_default="ASSISTED"),
    reference("updatedBy", "users", ondelete="SET NULL"),
    Column("updatedAt", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint("mode IN ('FULL', 'ASSISTED', 'MANUAL')", name="automation_mode"),
)
automation_workflows = define_table(
    "automation_workflows",
    Column("id", record_id, primary_key=True),
    Column("name", String(160), nullable=False),
    Column("description", String(1000)),
    Column("triggerEvent", String(120), nullable=False, index=True),
    Column("triggerConfig", JSON, nullable=False),
    Column("enabled", Boolean, nullable=False, server_default=false()),
    Column("currentVersion", Integer, nullable=False, server_default="1"),
    Column("archivedAt", DateTime(timezone=True)),
    reference("createdBy", "users", required=True),
    Column("createdAt", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updatedAt", DateTime(timezone=True), nullable=False, server_default=func.now()),
)
automation_versions = define_table(
    "automation_versions",
    Column("id", record_id, primary_key=True),
    reference("workflowId", "automation_workflows", required=True, ondelete="CASCADE"),
    Column("version", Integer, nullable=False),
    Column("definition", JSON, nullable=False),
    reference("createdBy", "users", required=True),
    Column("createdAt", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("workflowId", "version"),
)
automation_events = define_table(
    "automation_events",
    Column("id", record_id, primary_key=True),
    Column("eventName", String(120), nullable=False),
    Column("eventKey", String(200), nullable=False),
    Column("occurredAt", DateTime(timezone=True), nullable=False),
    reference("actorId", "users"),
    Column("entityType", String(80), nullable=False),
    Column("entityId", String(64), nullable=False),
    Column("payload", JSON, nullable=False),
    Column("createdAt", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("eventName", "eventKey"),
)
automation_runs = define_table(
    "automation_runs",
    Column("id", record_id, primary_key=True),
    reference("eventId", "automation_events", required=True, ondelete="CASCADE"),
    reference("workflowVersionId", "automation_versions", required=True),
    Column("status", String(24), nullable=False, index=True),
    Column("availableAt", DateTime(timezone=True), nullable=False, server_default=func.now(), index=True),
    Column("claimedAt", DateTime(timezone=True)),
    Column("claimToken", String(64)),
    Column("attempts", Integer, nullable=False, server_default="0"),
    Column("error", Text),
    Column("createdAt", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updatedAt", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("eventId", "workflowVersionId"),
)
automation_actions = define_table(
    "automation_actions",
    Column("id", record_id, primary_key=True),
    reference("runId", "automation_runs", required=True, ondelete="CASCADE"),
    Column("actionIndex", Integer, nullable=False),
    Column("actionType", String(32), nullable=False),
    Column("status", String(24), nullable=False, index=True),
    Column("config", JSON, nullable=False),
    Column("result", JSON),
    Column("decisionNote", String(1000)),
    reference("decidedBy", "users"),
    Column("decidedAt", DateTime(timezone=True)),
    Column("attempts", Integer, nullable=False, server_default="0"),
    Column("error", Text),
    Column("createdAt", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updatedAt", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("runId", "actionIndex"),
)
automation_action_logs = define_table(
    "automation_action_logs",
    Column("id", record_id, primary_key=True),
    reference("actionId", "automation_actions", required=True, ondelete="CASCADE"),
    Column("attempt", Integer, nullable=False),
    Column("status", String(24), nullable=False, index=True),
    Column("result", JSON),
    Column("error", Text),
    Column("startedAt", DateTime(timezone=True), nullable=False),
    Column("completedAt", DateTime(timezone=True)),
    Column("createdAt", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("actionId", "attempt"),
)
candidate_mail = define_table(
    "candidate_mail",
    Column("id", record_id, primary_key=True), reference("userId", "users", required=True),
    Column("subject", String(160), nullable=False), Column("message", Text, nullable=False),
    Column("path", String(200), nullable=False), Column("attempts", Integer, nullable=False),
    Column("requiredDelivery", Boolean, nullable=False, server_default=false()),
    Column("retryAt", DateTime(timezone=True), nullable=False, index=True), Column("sentAt", DateTime(timezone=True)),
)


s3_candidate_documents = define_table(
    "s3_candidate_documents",
    Column("id", record_id, primary_key=True),
    reference("candidateId", "candidates", required=True, ondelete="CASCADE"),
    Column("filename", String(255), nullable=False),
    Column("objectKey", String(1024), nullable=False, unique=True),
    Column("contentType", String(150), nullable=False),
    Column("fileSize", Integer, nullable=False),
    Column("parseResult", JSON),
    reference("uploadedBy", "users", required=True),
    Column("createdAt", DateTime(timezone=True), nullable=False,
           server_default=func.now(), index=True),
)
