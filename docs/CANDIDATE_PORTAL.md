# Candidate Portal

HireFlow serves public Careers pages and the candidate workspace from the existing React frontend. FastAPI registers the candidate router alongside the ATS and CRM routers. PostgreSQL stores jobs, candidate identities, applications, interviews, notifications and private resumes.

## Local setup and shutdown

Install Python 3.14, Node.js 24 with npm and PostgreSQL 18. Run the launcher from the project directory in PowerShell.

```powershell
.\Start-HireFlow.ps1 -Build
```

On a fresh checkout without a configured database, use `-Initialize` to create a loopback-only PostgreSQL cluster under `.hireflow-local/postgres`. Its default database port is 55432. Set `-DatabasePort` during initialization if that port is occupied. Use `-PostgresBin` for a nonstandard PostgreSQL installation. The launcher checks port 5174, checks or migrates the database, builds the frontend, and serves both UI and API at the same origin. It takes a database backup before applying a pending loopback PostgreSQL migration. An already running HireFlow instance is reported with its URL.

Create a staff administrator in an empty database from a second PowerShell window. Use an email address you control for password recovery.

```powershell
.\.venv\Scripts\python.exe -m backend create-user --name "Local Administrator" --email "admin@example.com" --role SUPER_ADMIN
```

Stop the foreground web server with Ctrl+C. To stop the project-local database separately, run `pg_ctl stop -D .hireflow-local/postgres -m fast -w` using the PostgreSQL binary directory. Check that the directory contains this checkout’s `PG_VERSION` before stopping it. [Open Careers](http://127.0.0.1:5174/careers)

## Recruitment workflow

1. An ATS writer creates a job, fills in public details and sets its status to Active. Open the job and choose **Publish Job**. **Public preview** shows the public field set before publication. **Copy Job Link** shares the public listing.
2. Applicants browse and filter jobs by title, department, skills, location, employment type and experience. A job is eligible while published, active, within its deadline, available to the public and below capacity. Deadlines are inclusive UTC dates. Hold, closure, or switching to internal-only clears publication. Unpublishing leaves earlier applications linked.
3. A candidate supplies their name and email. The server creates a pending account, rate-limits requests, and uses the existing one-time email link and password setup. The selected job can travel through verification and sign-in. Duplicate requests have a generic response. Use **Resend link** if the verification email is missing or expired.
4. During verified password setup, the server links a matching ATS profile by its normalized email. When no matching profile exists, it creates one. It preserves any prior ATS application records and prevents claiming a profile linked to another account.
5. Candidates edit professional details, upload a resume and consent to sharing their application with the recruiting team. An application records its source, submission time, resume version and optional cover letter. The existing ATS service records the initial Applied stage, activity and staff notifications.
6. Recruiters review the application and its submitted resume in ATS, move it through the existing stages, and add interviews. Candidates see stage history, offer status and interview updates. Use **Instructions shared with the candidate** for interview instructions. ATS notes and feedback remain staff-only.

## Roles and ownership

| Role | Candidate-related access |
| --- | --- |
| Anonymous | Browse eligible published jobs and request registration or recovery links. |
| Candidate | Own profile, verified email, resume, application history, interviews and notifications. |
| Recruiter, Admin, Super Admin | Existing ATS write access, job publishing, and submitted resumes. User Management follows its existing administrator restrictions. |
| Hiring Manager | Existing assigned-job scope, including submitted resumes for assigned applications. |
| CRM User | Existing CRM access and linked hiring progress. |

Candidates cannot assign themselves staff roles or change application stages. Candidate email changes require a link sent to the replacement address and confirmation by the signed-in candidate who requested it. Account deactivation revokes sessions. Deleting a candidate account releases its email and detaches its login while retaining ATS history.

## API

Candidate routes are under `/api/candidate`.

| Area | Endpoints |
| --- | --- |
| Registration | `POST /register`, `POST /register/resend`. Verified password setup uses `/api/auth/register`. |
| Public careers | `GET /jobs`, `GET /jobs/{id}`. |
| Profile | `GET /profile`, `PUT /profile`, `POST /email`, `POST /email/confirm`. |
| Resumes | `POST /resume?filename=...` with the PDF or DOCX bytes as the request body, `GET /resume`, `GET /resume/download`, `DELETE /resume`. |
| Applications | `POST /applications`, `GET /applications`, `GET /applications/{id}`, `GET /applications/{id}/history`, `GET /applications/{id}/resume`. |
| Interviews | `GET /interviews`, with an optional `application` filter. |
| Dashboard and notifications | `GET /dashboard`, `GET /notifications`, `POST /notifications/{id}/read`, `POST /notifications/read-all`. |
| ATS publication and documents | `PUT /api/ats/jobs/{id}/publication`, `GET /api/ats/jobs/{id}/public-preview`, `GET /api/ats/applications/{id}/resume`. |

List APIs use `page` and the documented page size. The instance serves the complete OpenAPI contract at `/docs`.

## Database, resumes and mail

Revision `0006` adapts the teammate’s candidate role and account foreign key without replacing the existing user-management migrations. Revision `0007` adds publishing state, resume references, private documents, candidate email change requests and outbound mail. Profile extensions and application consent/source metadata reuse existing JSON record fields. PostgreSQL upgrades run in place. Apply `alembic upgrade head` after backing up a deployment database. Data-protecting downgrade guards stop rollback when candidate portal data would be lost. Restore a verified pre-portal backup for a full rollback.

Resume bytes and metadata are stored in PostgreSQL under a UUID. The app validates PDF or DOCX content and serves files through authorized routes. Changing or removing a current resume retains versions referenced by applications. Include PostgreSQL in encrypted backups with access restricted to authorized operators. `HIREFLOW_RESUME_MAX_BYTES` defaults to 5 MiB and supports up to 25 MiB. Set a matching request size limit at the hosting proxy.

Set `PUBLIC_URL` to the actual HTTPS origin in production. Configure `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` and `MAIL_FROM` for STARTTLS. Registration and recovery requests provide a generic response and explicit resend. Application confirmations and interview changes are queued with the recruitment write, retried up to five times, and sent only when candidate email updates are enabled. `HIREFLOW_CANDIDATE_MAIL_WORKER` defaults to `true`. Enable it on at least one API instance that can reach SMTP. In-app updates remain available when email delivery fails. Monitor application logs and the queue in `hireflow_auth.candidate_mail` for exhausted retries. SMTP acceptance and the database acknowledgment are separate operations, so an interrupted delivery may be retried.

## Verification and troubleshooting

- Run `python -m pytest -q` from the backend virtual environment. Set `HIREFLOW_TEST_DATABASE_URL` to a dedicated PostgreSQL test cluster with a role allowed to create and drop disposable databases to exercise PostgreSQL instead of SQLite.
- Run `npm.cmd run lint` and `npm.cmd run build` from `frontend`.
- To rerun the browser workflow, build the frontend, install Playwright with Chromium, and run `python -m tests.candidate_browser_smoke` with `HIREFLOW_TEST_DATABASE_URL`. Set `PLAYWRIGHT_MODULE` to the installed Playwright module path when it is outside `node_modules`, and `CHROMIUM_PATH` to use an existing Chromium executable. The test exercises real HTTP and PostgreSQL records and captures email locally.
- For a gateway error, check `/health` and `/ready` directly on the API. The single-origin Windows launcher avoids the Vite proxy. For separate development servers, start Uvicorn at the default Vite target `http://127.0.0.1:8001` or set `API_PROXY_TARGET` in `frontend/.env.local`. A local reproduction with no API listener returned HTTP 502. The dev proxy reports an unreachable API while keeping the connection error in its log.
- On a deployed host, keep UI and API on the same HTTPS origin or route `/api/*` through the UI reverse proxy. Validate the configured database, migrations, HTTPS sessions and actual SMTP delivery before opening registration. [Deployment guide](DEPLOYMENT.md)

The final verification passed 22 tests on SQLite and 22 on PostgreSQL, frontend lint, the production build, fresh Windows PostgreSQL provisioning, and the Chromium workflow with disposable PostgreSQL records. It covered the staff-role dashboards and candidate publishing, registration, resume, application, stage and interview paths. SMTP was captured locally for the browser test. Live SMTP delivery and the teammate’s laptop remain unverified. The active local installation was backed up, upgraded from `0005` to `0007`, and verified through the public Careers routes and `/ready`.

## Change inventory

The active application was used as the integration base. The available owner archive was `hireflow-monorepo-main (4).zip`. Its active project was compared with the newer working copy and with the teammate’s `hireflow-monorepo-main (2) (1).zip`. The teammate’s candidate registration, role, profile lookup and schema relationship were adapted into the current code. The owner’s newer account-deletion, re-invitation and ATS changes were retained.

| Area | Modified files | New files |
| --- | --- | --- |
| API and startup | `backend/.env.example`, `backend/ats_api.py`, `backend/auth.py`, `backend/config.py`, `backend/contracts.py`, `backend/main.py`, `backend/schema.py`, `Start-HireFlow.ps1` | `backend/candidate_api.py`, `backend/candidate_documents.py`, `backend/candidate_profiles.py`, `backend/careers.py`, `backend/local_setup.py`, `backend/outbound_mail.py` |
| Database | `database/migrations/env.py` | `database/migrations/versions/0006_candidate_accounts.py`, `database/migrations/versions/0007_candidate_recruitment.py` |
| Frontend | `frontend/vite.config.js`, `frontend/src/App.jsx`, `frontend/src/Auth.jsx`, `frontend/src/WorkspaceShell.jsx`, `frontend/src/api.js`, `frontend/src/session.js`, `frontend/src/ats/AtsRecords.jsx`, `frontend/src/ats/AtsWorkspace.jsx`, `frontend/src/ats/recordsConfig.js` | `frontend/src/candidate/Careers.jsx`, `frontend/src/candidate/CandidateWorkspace.jsx`, `frontend/src/candidate/candidate.css` |
| Tests and documentation | `tests/test_platform.py`, `.gitignore`, `README.md`, `docs/DEPLOYMENT.md` | `tests/test_candidate_portal.py`, `tests/candidate_browser_smoke.py`, `tests/candidate_browser_smoke.cjs`, `docs/CANDIDATE_PORTAL.md` |

The integration added no dependency changes or source-file removals. The local feature branch is `feature/candidate-portal-integration`. The suggested commit message is `Integrate candidate portal, public careers, job applications and ATS recruitment workflow`.
